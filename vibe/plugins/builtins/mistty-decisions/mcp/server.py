"""The `decision_log` tool, as a stdio MCP server. Stdlib only.

Vibe starts one server per session, a child included, and gives it nothing
about the session but PLUGIN_DATA, which is `.../plugins/data/<session_id>/
<plugin>`. The session id is read off that path: a convention of Vibe 3.1.4,
not a contract. The model sees the tool as `mcp_decisions.decision_log`.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
from typing import Any

# Vibe digests the installed folder; a __pycache__ written into it breaks the pin.
sys.dont_write_bytecode = True

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

from decision_store import NOT_SAVED, DecisionError, write

DESCRIPTION = (
    (Path(__file__).resolve().parent / "decision_log.md")
    .read_text(encoding="utf-8")
    .strip()
)

TOOL = {
    "name": "decision_log",
    "description": DESCRIPTION,
    "inputSchema": {
        "type": "object",
        "properties": {
            "kind": {"type": "string", "enum": ["irreversible", "direction"]},
            "summary": {"type": "string", "description": "One line."},
            "evidence": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Up to 3: file:line, issue, commit or URL.",
            },
            "rejected": {"type": "string", "description": "The option not taken."},
            "undo": {"type": "string", "description": "How to undo it."},
        },
        "required": ["kind", "summary"],
    },
}


def session_id() -> str | None:
    data = os.environ.get("PLUGIN_DATA")
    if not data:
        return None
    name = Path(data).parent.name
    return name or None


def call(params: dict[str, Any]) -> dict[str, Any]:
    if params.get("name") != TOOL["name"]:
        return error_result(f"Unknown tool {params.get('name')!r}.")
    session = session_id()
    if session is None:
        return error_result(f"{NOT_SAVED}the call has no session id.")
    try:
        result = write(session, params.get("arguments"))
    except DecisionError as error:
        return error_result(str(error))
    except OSError as error:
        return error_result(f"{NOT_SAVED}{error}")
    return {
        "content": [{"type": "text", "text": json.dumps(result)}],
        "structuredContent": result,
    }


def error_result(text: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "isError": True}


def handle(request: dict[str, Any]) -> dict[str, Any] | None:
    method, request_id = request.get("method"), request.get("id")
    if request_id is None:
        return None
    params = request.get("params") or {}
    match method:
        case "initialize":
            result: dict[str, Any] = {
                "protocolVersion": params.get("protocolVersion", "2025-06-18"),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "mistty-decisions", "version": "0.1.0"},
            }
        case "tools/list":
            result = {"tools": [TOOL]}
        case "tools/call":
            result = call(params)
        case "ping":
            result = {}
        case _:
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": -32601, "message": f"Unknown method {method}"},
            }
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def main() -> None:
    for line in sys.stdin:
        try:
            request = json.loads(line)
        except ValueError:
            continue
        if not isinstance(request, dict):
            continue
        reply = handle(request)
        if reply is not None:
            sys.stdout.write(json.dumps(reply) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
