"""The symbols tool, as a stdio MCP server. Stdlib plus the plugin's lib.

Vibe starts one server per session; the model sees the tool as
`mistty_symbols.symbols`, the 2.x symbol actions over one contract: search,
outline, definition, references, callers and callees. The 2.x tool read the
session's own workspace; this server runs in the plugin root, so the directory
to work on arrives as `workdir` on every call (the workflow tools' ruling), and
path arguments resolve from it.

Search and outline answer from the AST index alone. The four language-server
actions go through the `vibe-lsp` daemon; a missing binary or language server
answers a fixed sentence, never a hang.

The first call answers fast on a large checkout (MTY-1221): search and
outline index only the files their `path` names, the full index builds on a
background thread and is reused once built, and a navigation call that
cannot succeed (the host binary is missing) answers before any indexing
starts.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import threading
from typing import Any

# Vibe digests the installed folder; a __pycache__ written into it breaks the pin.
sys.dont_write_bytecode = True

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_shared"))

from code_nav import CodeNavSettings, CodeNavSupervisor, host_binary  # noqa: E402
from indexer import PythonIndex  # noqa: E402
from symbols import (  # noqa: E402
    DEFAULT_MAX_OUTPUT_BYTES,
    DEFAULT_SENSITIVE_PATTERNS,
    SymbolsArgs,
    SymbolsError,
    SymbolsResult,
    answer_navigation,
    not_built_result,
    resolve_tool_path,
    run_symbols,
    settled_wording,
)

DESCRIPTION = (
    (Path(__file__).resolve().parent / "symbols.md").read_text(encoding="utf-8").strip()
)

TOOLS = [
    {
        "name": "symbols",
        "description": DESCRIPTION,
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "search",
                        "outline",
                        "definition",
                        "references",
                        "callers",
                        "callees",
                    ],
                    "description": (
                        "search: find symbols by name; outline: list the symbols"
                        " of the file, or of each file under the directory, at"
                        " path; definition: where the name used on a line of a"
                        " Python or Rust file is defined, through a language"
                        " server; references, callers, callees: every use of a"
                        " Python or Rust symbol, what calls it, and what it"
                        " calls, through a language server. A Python class's"
                        " callers are its constructions, and its callees are the"
                        " calls in its own __init__. On Python, callees also"
                        " lists the calls the server could not resolve."
                    ),
                },
                "name": {
                    "type": "string",
                    "description": (
                        "Symbol name or qualname (Greeter.greet). Required by"
                        " every action but outline."
                    ),
                },
                "path": {
                    "type": "string",
                    "description": (
                        "outline: the file or directory. search, references,"
                        " callers, callees: limits where the symbol is looked"
                        " for. definition: the file that uses the name."
                        " Relative paths start at workdir."
                    ),
                },
                "line": {
                    "type": "integer",
                    "description": (
                        "definition: the 1-based line in path that uses the name."
                        " references, callers, callees: the 1-based line of the"
                        " symbol, when the name is ambiguous."
                    ),
                },
                "workdir": {
                    "type": "string",
                    "description": (
                        "The directory the tool works in; the server's own cwd"
                        " is the plugin root, so this is explicit."
                    ),
                },
                "exact": {
                    "type": "boolean",
                    "description": (
                        "search only: exact name instead of case-insensitive substring."
                    ),
                },
                "max_entries": {
                    "type": "integer",
                    "description": "Row cap; the default is 50.",
                },
            },
            "required": ["action", "workdir"],
        },
    }
]

_NAV_ACTIONS = {"definition", "references", "callers", "callees"}


def _settings() -> CodeNavSettings:
    """Server commands from env overrides; the defaults come from PATH."""
    return CodeNavSettings(
        python_server_command=tuple(
            (os.environ.get("MISTTY_SYMBOLS_PYTHON_SERVER") or "").split()
        ),
        rust_server_command=tuple(
            (os.environ.get("MISTTY_SYMBOLS_RUST_SERVER") or "").split()
        ),
    )


class _Indexes:
    """One index per workdir plus the background thread building it in full.

    The first call for a workdir starts the full build; answers read the
    scoped files they name and never wait for it unless they need the whole
    tree (a scope that is the workdir root). ``built`` is set when the build
    settles, however it ends, so no call ever waits on a dead thread.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._by_root: dict[Path, tuple[PythonIndex, threading.Event]] = {}

    def get(self, workdir: Path) -> tuple[PythonIndex, threading.Event]:
        root = workdir.resolve()
        with self._lock:
            entry = self._by_root.get(root)
            if entry is None:
                index = PythonIndex(root)
                built = threading.Event()
                self._by_root[root] = (index, built)
                threading.Thread(
                    target=self._build,
                    args=(index, built),
                    name=f"symbols-index-{root.name}",
                    daemon=True,
                ).start()
                return index, built
            return entry

    @staticmethod
    def _build(index: PythonIndex, built: threading.Event) -> None:
        try:
            index.refresh_background()
        finally:
            built.set()


_INDEXES = _Indexes()
_SUPERVISOR: CodeNavSupervisor | None = None


def _supervisor() -> CodeNavSupervisor:
    global _SUPERVISOR
    if _SUPERVISOR is None:
        _SUPERVISOR = CodeNavSupervisor()
        _SUPERVISOR.configure(_settings)
    return _SUPERVISOR


def call(params: dict[str, Any]) -> dict[str, Any]:
    name = params.get("name")
    arguments = (
        params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
    )
    if name != "symbols":
        return error_result(
            f"Unknown tool {name!r}.", {"error": f"unknown tool {name}"}
        )
    try:
        return _symbols(arguments)
    except SymbolsError as error:
        return error_result(str(error), {"error": str(error)})
    except Exception as error:  # a broken request must not kill the transport
        return error_result(f"The tool failed: {error}", {"error": str(error)})


def _symbols(arguments: dict[str, Any]) -> dict[str, Any]:
    workdir = Path(arguments.get("workdir") or "")
    if not workdir.is_absolute() or not workdir.is_dir():
        return error_result(
            "symbols needs an existing absolute directory in `workdir`.",
            {"error": "missing workdir"},
        )
    args = SymbolsArgs.from_arguments(arguments)
    if args.action in _NAV_ACTIONS:
        if host_binary() is None:
            # A call that cannot succeed answers before any indexing starts:
            # no index is built, no scope walked, on the largest checkout.
            return _tool_result(not_built_result(args))
        index, _built = _INDEXES.get(workdir)
        result = answer_navigation(
            index,
            args,
            port=_supervisor(),
            sensitive_patterns=list(DEFAULT_SENSITIVE_PATTERNS),
            max_output_bytes=DEFAULT_MAX_OUTPUT_BYTES,
        )
    else:
        result = _answer_from_index(workdir, args)
    return _tool_result(result)


def _answer_from_index(workdir: Path, args: SymbolsArgs) -> SymbolsResult:
    """A search or outline answered from the files its scope names.

    A scope smaller than the workdir is indexed on demand; a whole-workdir
    scope waits for the background build, which the first call already
    started. Once built, the full index answers every later scope.
    """
    index, built = _INDEXES.get(workdir)
    scope = resolve_tool_path(args.path, workdir)
    if scope.resolve() == index.root:
        built.wait()
    elif not built.is_set():
        with index.lock:
            index.ensure_scope(scope)
    with index.lock:
        return run_symbols(
            index,
            args,
            sensitive_patterns=list(DEFAULT_SENSITIVE_PATTERNS),
            max_output_bytes=DEFAULT_MAX_OUTPUT_BYTES,
        )


def _tool_result(result: SymbolsResult) -> dict[str, Any]:
    structured: dict[str, Any] = result.to_json()
    structured["settled"] = dict(
        zip(
            ("verb", "message"),
            settled_wording(
                result.action, result.status, result.row_count, result.was_truncated
            ),
            strict=True,
        )
    )
    if result.status != "ok":
        structured["error"] = result.status
    return {
        "content": [{"type": "text", "text": result.text}],
        "isError": result.status not in {"ok", "ambiguous", "not_found"},
        "structuredContent": structured,
    }


def error_result(text: str, structured: dict[str, Any]) -> dict[str, Any]:
    return {
        "content": [{"type": "text", "text": text}],
        "isError": True,
        "structuredContent": structured,
    }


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
                "serverInfo": {"name": "mistty-symbols", "version": "0.1.0"},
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
