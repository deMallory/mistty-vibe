"""The session list, search and read tools, as a stdio MCP server. Stdlib only.

Vibe starts one server per session. The model sees the tools as
`mcp_sessions.sessions_list`, `mcp_sessions.sessions_search` and
`mcp_sessions.sessions_read`. The MCP env carries PLUGIN_DATA but never
VIBE_HOME, so the store home comes through the _shared/store_root.py order.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any

# Vibe digests the installed folder; a __pycache__ written into it breaks the pin.
sys.dont_write_bytecode = True

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import session_store

DESCRIPTION = (
    (Path(__file__).resolve().parent / "sessions.md")
    .read_text(encoding="utf-8")
    .strip()
)

TOOLS = [
    {
        "name": "sessions_list",
        "description": "List recent sessions in this Vibe home, newest activity first.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {
                    "type": "integer",
                    "description": "Rows to return; the default is 20.",
                }
            },
        },
    },
    {
        "name": "sessions_search",
        "description": "Find sessions whose title or transcript holds the query, case-insensitive.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "A word or phrase to find."},
                "limit": {
                    "type": "integer",
                    "description": "Sessions to return; the default is 10.",
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "sessions_read",
        "description": "Read one session's transcript, oldest first, by its session id.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "session_id": {
                    "type": "string",
                    "description": "A session id from list or search.",
                },
                "limit": {
                    "type": "integer",
                    "description": "Newest entries to keep; the default is 200.",
                },
            },
            "required": ["session_id"],
        },
    },
]


def call(params: dict[str, Any]) -> dict[str, Any]:
    name = params.get("name")
    arguments = (
        params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
    )
    limit = arguments.get("limit")
    try:
        if name == "sessions_list":
            result: object = session_store.list_sessions(
                limit if isinstance(limit, int) else 20
            )
            structured: object = {"sessions": result}
        elif name == "sessions_search":
            result = session_store.search_sessions(
                str(arguments.get("query") or ""),
                limit if isinstance(limit, int) else 10,
            )
            structured = {"hits": result}
        elif name == "sessions_read":
            result = session_store.read_session(
                str(arguments.get("session_id") or ""),
                limit if isinstance(limit, int) else 200,
            )
            if result is None:
                return error_result(
                    f"No readable session {arguments.get('session_id')!r}."
                )
            structured = result
        else:
            return error_result(f"Unknown tool {name!r}.")
    except OSError as error:
        return error_result(f"The session store cannot be read: {error}.")
    return {
        "content": [{"type": "text", "text": json.dumps(result)}],
        "structuredContent": structured,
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
                "serverInfo": {"name": "mistty-sessions", "version": "0.1.0"},
            }
        case "tools/list":
            result = {"tools": TOOLS}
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
