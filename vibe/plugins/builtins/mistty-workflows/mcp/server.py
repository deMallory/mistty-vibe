"""The workflow tools, as a stdio MCP server. Stdlib plus the vendored starlark.

Vibe starts one server per session; the model sees the tool as
`mcp_workflows.workflows_validate`. The MCP env carries PLUGIN_DATA but never
VIBE_HOME, so the store home comes through the _shared/store_root.py order.
The server process runs in the plugin root: Vibe always spawns a stdio server
with an explicit cwd, so a script or catalog path must arrive as a tool
argument, never through the process cwd.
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
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_shared"))

from catalog import (
    WorkflowCatalogError,
    list_workflows,
    resolve_workflow_script,
    save_workflow_script,
)
from child_subprocess import SubprocessChildPort, clamp_policy, inside_child
from errors import WorkflowStateError
from journal import Journal
from models import RunStatus
import script
from service import WorkflowControlService
from signals import WorkflowScriptError
from store import WorkflowStore
from store_root import store_root

START_TOOL = {
    "name": "workflows_start",
    "description": (
        "Start a Starlark workflow script: its agent() and parallel() calls"
        " start mistty3 child sessions on a background drive, and the call"
        " returns while the run is live; poll workflows_report for the"
        " outcome, and workflows_control to pause, stop or resume it."
        " Refused inside a workflow child."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "source": {
                "type": "string",
                "description": "The full Starlark workflow script text.",
            },
            "name": {
                "type": "string",
                "description": (
                    "A catalog name to run instead of `source`: <name>.star"
                    " from the nearest .vibe/workflows up to the git root of"
                    " workdir, then the user directory, then the builtins."
                ),
            },
            "workdir": {
                "type": "string",
                "description": (
                    "The directory the children work in; the server's own cwd"
                    " is the plugin root, so this is explicit."
                ),
            },
            "args": {
                "type": "object",
                "description": "Values the script reads through the args binding.",
            },
            "agent_budget": {
                "type": "integer",
                "description": "Child admits allowed for the run; default 128.",
            },
            "approval_policy": {
                "type": "string",
                "description": (
                    "The children's approval policy, at most accept-edits;"
                    " auto-approve and smart-approve are refused."
                ),
            },
        },
        "required": ["workdir"],
    },
}

LIST_TOOL = {
    "name": "workflows_list",
    "description": (
        "List the workflow scripts the catalog can start by name: the"
        " nearest .vibe/workflows up to the git root of workdir, then the"
        " user directory, then the builtins; a project script shadows the"
        " same-name user or builtin one."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "workdir": {
                "type": "string",
                "description": (
                    "The directory whose project scripts are listed;"
                    " without it only the user and builtin scopes appear."
                ),
            }
        },
        "required": [],
    },
}

SAVE_TOOL = {
    "name": "workflows_save",
    "description": (
        "Save a Starlark workflow script into the catalog as <name>.star so"
        " workflows_start can run it by name, and workflows_list shows it."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "source": {
                "type": "string",
                "description": "The full Starlark workflow script text.",
            },
            "scope": {
                "type": "string",
                "enum": ["project", "user"],
                "description": (
                    "project writes <workdir>/.vibe/workflows; user writes"
                    " the user catalog directory shared by every project."
                ),
            },
            "workdir": {
                "type": "string",
                "description": "The project directory; required for scope project.",
            },
            "overwrite": {
                "type": "boolean",
                "description": (
                    "Replace an existing <name>.star; without it an existing"
                    " script is refused."
                ),
            },
        },
        "required": ["source", "scope"],
    },
}

CONTROL_TOOL = {
    "name": "workflows_control",
    "description": (
        "Pause, stop or resume a workflow run. Pause lands at the next child"
        " boundary and lets in-flight children finish; stop interrupts them"
        " with SIGTERM and journals each as an abandoned attempt. Resume"
        " never reruns a child that settled before, and relaunches only what"
        " was in flight; it can raise the run's agent_budget."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["pause", "stop", "resume"],
                "description": "The control verb to apply.",
            },
            "run_id": {
                "type": "string",
                "description": "The run id or display name of the run.",
            },
            "workdir": {
                "type": "string",
                "description": (
                    "An existing absolute directory; required for resume,"
                    " where relaunched children work."
                ),
            },
            "agent_budget": {
                "type": "integer",
                "description": (
                    "Resume only: a budget at least the run's current one."
                ),
            },
            "approval_policy": {
                "type": "string",
                "description": (
                    "Resume only: the relaunched children's approval policy,"
                    " at most accept-edits; auto-approve and smart-approve"
                    " are refused."
                ),
            },
        },
        "required": ["action", "run_id"],
    },
}

REPORT_TOOL = {
    "name": "workflows_report",
    "description": (
        "Report one run: status, result, error, the children roster with"
        " tokens per child, and the journal-derived usage totals."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "run_id": {
                "type": "string",
                "description": "A run id from workflows_start.",
            }
        },
        "required": ["run_id"],
    },
}

TOOLS = [
    {
        "name": "workflows_validate",
        "description": (
            "Validate a Starlark workflow script without running it: parse the"
            " meta block and return it, or a readable error for a broken"
            " script."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "source": {
                    "type": "string",
                    "description": "The full Starlark workflow script text.",
                },
                "name": {
                    "type": "string",
                    "description": (
                        "A catalog name to validate instead of `source`:"
                        " <name>.star from the nearest .vibe/workflows up to"
                        " the git root of workdir, then the user directory,"
                        " then the builtins."
                    ),
                },
                "workdir": {
                    "type": "string",
                    "description": (
                        "The directory `name` resolves from; the server's own"
                        " cwd is the plugin root, so this is explicit."
                    ),
                },
            },
        },
    },
    START_TOOL,
    REPORT_TOOL,
    CONTROL_TOOL,
    LIST_TOOL,
    SAVE_TOOL,
]


def spec_meta(spec: script.WorkflowSpec) -> dict[str, Any]:
    """The parsed meta as a JSON-ready dict, phases in their declared order."""
    return {
        "name": spec.name,
        "description": spec.description,
        "phases": [{"title": p.title, "detail": p.detail} for p in spec.phases],
        "when_to_use": spec.when_to_use,
    }


def call(params: dict[str, Any]) -> dict[str, Any]:
    name = params.get("name")
    arguments = (
        params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
    )
    handler = _HANDLERS.get(name) if isinstance(name, str) else None
    if handler is None:
        return error_result(
            f"Unknown tool {name!r}.", {"error": f"unknown tool {name}"}
        )
    try:
        return handler(arguments)
    except WorkflowStateError as error:
        return error_result(str(error), {"error": str(error)})
    except WorkflowCatalogError as error:
        return error_result(str(error), {"error": str(error)})
    except Exception as error:  # a broken request must not kill the transport
        return error_result(f"The tool failed: {error}", {"error": str(error)})


def _validate(arguments: dict[str, Any]) -> dict[str, Any]:
    """Validate a script: `source` text, or a catalog `name` like start takes.

    Exactly one of `source` or `name` must carry the script, the doc's rule
    for start and validate alike; a name resolves through the catalog, whose
    WorkflowCatalogError the `call` wrapper already answers.
    """
    source = arguments.get("source")
    name = arguments.get("name")
    has_source = isinstance(source, str) and bool(source.strip())
    has_name = isinstance(name, str) and bool(name.strip())
    if has_source and has_name:
        return error_result(
            "workflows_validate takes either `source` or `name`, not both.",
            {"valid": False, "error": "source and name both given"},
        )
    if not has_source and not has_name:
        return error_result(
            "workflows_validate needs the workflow script text in `source` or a"
            " catalog name in `name`.",
            {"valid": False, "error": "needs source or name"},
        )
    if has_name:
        workdir = Path(arguments.get("workdir") or "")
        if not workdir.is_absolute() or not workdir.is_dir():
            return error_result(
                "workflows_validate needs an existing absolute directory in"
                " `workdir` to resolve `name`.",
                {"valid": False, "error": "missing workdir"},
            )
        source = resolve_workflow_script(name=name, cwd=workdir)
    try:
        spec = script.parse_workflow(source)
    except WorkflowScriptError as error:
        return error_result(
            f"The workflow script does not validate: {error}",
            {"valid": False, "error": str(error)},
        )
    except Exception as error:  # a broken script must not kill the transport
        return error_result(
            f"The workflow script could not be parsed: {error}",
            {"valid": False, "error": str(error)},
        )
    meta = spec_meta(spec)
    return {
        "content": [{"type": "text", "text": json.dumps(meta)}],
        "structuredContent": {"valid": True, "meta": meta},
    }


def _start(arguments: dict[str, Any]) -> dict[str, Any]:
    """Run a script to the end and report; the store is the plugin's hub root."""
    if inside_child():
        return error_result(
            "workflows_start refuses inside a workflow child: a child session"
            " cannot start another workflow.",
            {"error": "workflow nesting refused"},
        )
    checked = _check_start_arguments(arguments)
    if isinstance(checked, dict):
        return checked
    source, workdir, args, budget, policy = checked
    store = WorkflowStore(store_root("mistty-workflows") / "runs")
    try:
        script.parse_workflow(source)
    except WorkflowScriptError as error:
        return error_result(
            f"The workflow script does not validate: {error}", {"error": str(error)}
        )
    service = WorkflowControlService(store, cwd=workdir)

    def port_for(run_id: str) -> SubprocessChildPort:
        return SubprocessChildPort(
            children_root=store.run_dir(run_id) / "children",
            workdir=workdir,
            approval_policy=policy,
        )

    report = service.start(
        source, port_for=port_for, args=args, agent_budget=budget or 128
    )
    structured = {
        "started": report.status is RunStatus.RUNNING,
        "report": report.to_json(),
    }
    return {
        "content": [{"type": "text", "text": json.dumps(structured)}],
        "structuredContent": structured,
    }


def _check_start_arguments(
    arguments: dict[str, Any],
) -> dict[str, Any] | tuple[str, Path, dict[str, Any], int | None, str]:
    """The start arguments, or the error result that refuses them.

    Exactly one of `source` or `name` must carry the script: a name resolves
    through the catalog, which raises WorkflowCatalogError when nothing fits.
    """
    source = arguments.get("source")
    name = arguments.get("name")
    has_source = isinstance(source, str) and bool(source.strip())
    has_name = isinstance(name, str) and bool(name.strip())
    if has_source and has_name:
        return error_result(
            "workflows_start takes either `source` or `name`, not both.",
            {"error": "source and name both given"},
        )
    workdir = Path(arguments.get("workdir") or "")
    if not workdir.is_absolute() or not workdir.is_dir():
        return error_result(
            "workflows_start needs an existing absolute directory in `workdir`.",
            {"error": "missing workdir"},
        )
    if not has_source and not has_name:
        return error_result(
            "workflows_start needs the workflow script text in `source` or a"
            " catalog name in `name`.",
            {"error": "needs source or name"},
        )
    if has_name:
        source = resolve_workflow_script(name=name, cwd=workdir)
    args = arguments.get("args") if isinstance(arguments.get("args"), dict) else {}
    budget = arguments.get("agent_budget")
    if budget is not None and (isinstance(budget, bool) or not isinstance(budget, int)):
        return error_result(
            "agent_budget must be an integer.", {"error": "bad agent_budget"}
        )
    try:
        policy = clamp_policy(arguments.get("approval_policy"))
    except WorkflowStateError as error:
        return error_result(str(error), {"error": "bad approval_policy"})
    return source, workdir, args, budget, policy


def _control(arguments: dict[str, Any]) -> dict[str, Any]:
    """Pause, stop or resume a run; every result is a structured object."""
    if inside_child():
        return error_result(
            "workflows_control refuses inside a workflow child: a child"
            " session cannot drive an outer workflow.",
            {"error": "workflow nesting refused"},
        )
    action = arguments.get("action")
    token = arguments.get("run_id")
    if action not in {"pause", "stop", "resume"}:
        return error_result(
            "workflows_control needs pause, stop or resume in `action`.",
            {"error": "bad action"},
        )
    if not isinstance(token, str) or not token.strip():
        return error_result(
            "workflows_control needs a run id or display name in `run_id`.",
            {"error": "missing run_id"},
        )
    store = WorkflowStore(store_root("mistty-workflows") / "runs")
    service = WorkflowControlService(store)
    if action in {"pause", "stop"}:
        meta = service.pause(token) if action == "pause" else service.stop(token)
        structured = {"action": action, "run": meta.to_json()}
        return {
            "content": [{"type": "text", "text": json.dumps(structured)}],
            "structuredContent": structured,
        }
    checked = _check_resume_arguments(arguments)
    if isinstance(checked, dict):
        return checked
    workdir, budget, policy = checked

    def port_for(run_id: str) -> SubprocessChildPort:
        return SubprocessChildPort(
            children_root=store.run_dir(run_id) / "children",
            workdir=workdir,
            approval_policy=policy,
        )

    service = WorkflowControlService(store, cwd=workdir)
    report = service.resume(token, port_for=port_for, agent_budget=budget)
    structured = {"action": "resume", "report": report.to_json()}
    return {
        "content": [{"type": "text", "text": json.dumps(structured)}],
        "structuredContent": structured,
    }


def _check_resume_arguments(
    arguments: dict[str, Any],
) -> dict[str, Any] | tuple[Path, int | None, str]:
    """The resume arguments, or the error result that refuses them."""
    workdir = Path(arguments.get("workdir") or "")
    if not workdir.is_absolute() or not workdir.is_dir():
        return error_result(
            "resuming needs an existing absolute directory in `workdir`.",
            {"error": "missing workdir"},
        )
    budget = arguments.get("agent_budget")
    if budget is not None and (isinstance(budget, bool) or not isinstance(budget, int)):
        return error_result(
            "agent_budget must be an integer.", {"error": "bad agent_budget"}
        )
    try:
        policy = clamp_policy(arguments.get("approval_policy"))
    except WorkflowStateError as error:
        return error_result(str(error), {"error": "bad approval_policy"})
    return workdir, budget, policy


def _report(arguments: dict[str, Any]) -> dict[str, Any]:
    run_id = arguments.get("run_id")
    if not isinstance(run_id, str) or not run_id.strip():
        return error_result(
            "workflows_report needs a run id in `run_id`.", {"error": "missing run_id"}
        )
    store = WorkflowStore(store_root("mistty-workflows") / "runs")
    try:
        meta = store.load(run_id)
    except WorkflowStateError as error:
        return error_result(str(error), {"error": str(error)})
    journal = Journal.load(store.journal_path(run_id))
    structured = {
        "run": meta.to_json(),
        "children": [
            {
                "seq": row.seq,
                "slot": row.slot,
                "attempt": row.attempt,
                "invocation_id": row.invocation_id,
                "label": row.label,
                "phase": row.phase,
                "model": row.model,
                "child_session_id": row.child_session_id,
                "status": row.status,
                "prompt_tokens": row.prompt_tokens,
                "completion_tokens": row.completion_tokens,
                "duration_ms": row.duration_ms,
            }
            for row in journal.children()
        ],
        "usage": journal.usage(),
    }
    return {
        "content": [{"type": "text", "text": json.dumps(structured)}],
        "structuredContent": structured,
    }


def _list(arguments: dict[str, Any]) -> dict[str, Any]:
    """List catalog scripts: project ones for workdir, then user, then builtin."""
    workdir_arg = arguments.get("workdir")
    workdir: Path | None = None
    if workdir_arg is not None:
        workdir = Path(workdir_arg)
        if not workdir.is_absolute() or not workdir.is_dir():
            return error_result(
                "workflows_list needs an existing absolute directory in `workdir`.",
                {"error": "bad workdir"},
            )
    catalog = list_workflows(cwd=workdir)
    structured = {
        "workflows": [
            {
                "name": source.name,
                "description": source.description,
                "when_to_use": source.when_to_use,
                "scope": source.scope,
                "path": str(source.path),
            }
            for source in catalog.sources
        ],
        "errors": catalog.errors,
    }
    return {
        "content": [{"type": "text", "text": json.dumps(structured)}],
        "structuredContent": structured,
    }


def _save(arguments: dict[str, Any]) -> dict[str, Any]:
    """Save a script into the project or user catalog; the script must validate."""
    source = arguments.get("source")
    if not isinstance(source, str) or not source.strip():
        return error_result(
            "workflows_save needs the workflow script text in `source`.",
            {"error": "missing source"},
        )
    scope = arguments.get("scope")
    if scope not in {"project", "user"}:
        return error_result(
            "workflows_save saves to the project or user scope.", {"error": "bad scope"}
        )
    workdir_arg = arguments.get("workdir")
    workdir: Path | None = None
    if workdir_arg is not None:
        workdir = Path(workdir_arg)
        if not workdir.is_absolute() or not workdir.is_dir():
            return error_result(
                "workflows_save needs an existing absolute directory in `workdir`.",
                {"error": "bad workdir"},
            )
    overwrite = arguments.get("overwrite", False)
    if not isinstance(overwrite, bool):
        return error_result("overwrite must be a boolean.", {"error": "bad overwrite"})
    if scope == "project" and workdir is None:
        return error_result(
            "saving to project scope needs the project directory in `workdir`.",
            {"error": "missing workdir"},
        )
    target = save_workflow_script(
        script=source, scope=scope, cwd=workdir, overwrite=overwrite
    )
    structured = {
        "saved": True,
        "name": target.stem,
        "scope": scope,
        "path": str(target),
    }
    return {
        "content": [{"type": "text", "text": json.dumps(structured)}],
        "structuredContent": structured,
    }


def error_result(text: str, structured: dict[str, Any]) -> dict[str, Any]:
    return {
        "content": [{"type": "text", "text": text}],
        "isError": True,
        "structuredContent": structured,
    }


_HANDLERS = {
    "workflows_validate": _validate,
    "workflows_start": _start,
    "workflows_report": _report,
    "workflows_control": _control,
    "workflows_list": _list,
    "workflows_save": _save,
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
                "serverInfo": {"name": "mistty-workflows", "version": "0.1.0"},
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


def _write_env_probe() -> None:
    """Write this process's env KEY NAMES to MISTTY_WORKFLOWS_ENV_LOG, if set.

    A platform probe channel: the log holds key names only, never values, so
    an env holding API keys is never written anywhere.
    """
    log = os.environ.get("MISTTY_WORKFLOWS_ENV_LOG")
    if not log:
        return
    Path(log).write_text("\n".join(sorted(os.environ)) + "\n", encoding="utf-8")


def main() -> None:
    _write_env_probe()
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
