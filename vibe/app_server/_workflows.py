"""The workflow run feed for TUI clients (MTY-1232).

Projects the mistty-workflows plugin's on-disk store
(``<home>/mistty-hub/mistty-workflows/runs/<run_id>/``, the store_root order
the plugin itself uses) into run views and pushes ``workflows/runs/updated``
to connections that sent ``workflows/runs/watch``. While at least one
connection watches, a poller re-scans the runs directory every second
comparing each run's meta.json and journal.jsonl mtime and size, and pushes
only on change; the first watch always pushes once. The poller stops when the
last watcher leaves.

``workflows/control`` answers a waiting gate or pauses/stops a run by calling
the plugin's own ``workflows_control`` MCP tool through the session's MCP
client, so the control state stays in the plugin process.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
import contextlib
import json
from pathlib import Path
import time
from typing import Any

from vibe.app_server._harness_errors import harness_call
from vibe.app_server._model import validate_wire
from vibe.app_server._session_backend_port import SessionMCPControl
from vibe.app_server.protocol import (
    ProtocolModel,
    WorkflowControlParams,
    WorkflowControlResponse,
    WorkflowGateView,
    WorkflowRunChildView,
    WorkflowRunsUpdatedParams,
    WorkflowRunsWatchParams,
    WorkflowRunsWatchResponse,
    WorkflowRunView,
)
from vibe.core.paths import VIBE_HOME

POLL_INTERVAL_S = 1.0
WORKFLOWS_MCP_SERVER = "workflows"
WORKFLOWS_CONTROL_TOOL = "workflows_control"
WORKFLOWS_START_TOOL = "workflows_start"
# The exact effect name of the plugin's start tool: the harness runs a plugin
# MCP server under its catalog name (the declared source id, unambiguous among
# the builtin plugins), names the route group ``mcp_<server>`` and the tool by
# its remote name, and a provided-tool effect reports ``<group>.<tool>``.
WORKFLOWS_START_TOOL_NAME = f"mcp_{WORKFLOWS_MCP_SERVER}.{WORKFLOWS_START_TOOL}"
# Run statuses the plugin's store settles into; a run in any of these is done.
TERMINAL_RUN_STATUSES = frozenset({
    "completed",
    "budget_limited",
    "failed",
    "interrupted",
})

# The server's notification router, which serializes the model itself.
type Notify = Callable[[str, ProtocolModel], Awaitable[None]]
type RunsObserver = Callable[[list[WorkflowRunView]], Awaitable[None]]


def is_workflows_start_tool(tool_name: str) -> bool:
    """Whether an effect's tool name is exactly the plugin's ``workflows_start``.

    Another server exposing a tool of the same remote name must not match, so
    this is an equality on the full routed name, never a suffix test.
    """
    return tool_name == WORKFLOWS_START_TOOL_NAME


def parse_workflow_start_run_id(output: Any) -> str | None:
    """The ``run_id`` a ``workflows_start`` tool result carries, if any."""
    if not isinstance(output, dict):
        return None
    structured = output.get("structuredContent")
    if not isinstance(structured, dict):
        return None
    report = structured.get("report")
    if not isinstance(report, dict):
        return None
    run_id = report.get("run_id")
    return run_id if isinstance(run_id, str) and run_id else None


_RUNS_SUBPATH = ("mistty-hub", "mistty-workflows", "runs")


def runs_root(home: Path) -> Path:
    return home.joinpath(*_RUNS_SUBPATH)


def _stat_signature(path: Path) -> tuple[int, int] | None:
    try:
        stat = path.stat()
    except OSError:
        return None
    return (stat.st_mtime_ns, stat.st_size)


def _load_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _load_journal_lines(path: Path) -> list[dict[str, Any]]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    lines: list[dict[str, Any]] = []
    for raw in text.splitlines():
        if not raw.strip():
            continue
        try:
            line = json.loads(raw)
        except ValueError:
            continue
        if isinstance(line, dict):
            lines.append(line)
    return lines


def _as_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _children_from_journal(lines: list[dict[str, Any]]) -> list[WorkflowRunChildView]:
    """One row per (seq, slot) admit, mirroring the plugin's journal view."""
    rows: dict[tuple[Any, Any], dict[str, Any]] = {}
    order: list[tuple[Any, Any]] = []
    for line in lines:
        action = line.get("action")
        op = line.get("op")
        key = (line.get("seq"), line.get("slot"))
        if action == "admit" and op in {"agent", "parallel"}:
            if key not in rows:
                order.append(key)
            rows[key] = {**line, "status": "running"}
        elif action == "bind" and key in rows:
            rows[key]["child_session_id"] = line.get("child_session_id")
        elif action == "result" and op in {"agent", "parallel"} and key in rows:
            row = rows[key]
            result = line.get("result")
            result = result if isinstance(result, dict) else {}
            row["status"] = "completed" if result.get("success") else "failed"
            row["prompt_tokens"] = result.get("prompt_tokens")
            row["completion_tokens"] = result.get("completion_tokens")
            row["duration_ms"] = result.get("duration_ms")
            if line.get("child_session_id"):
                row["child_session_id"] = line["child_session_id"]
        elif action == "abandon" and key in rows:
            rows[key]["status"] = "abandoned"
    children: list[WorkflowRunChildView] = []
    for key in order:
        line = rows[key]
        children.append(
            WorkflowRunChildView(
                session_id=line.get("child_session_id"),
                invocation_id=line.get("invocation_id"),
                status=str(line.get("status") or "running"),
                label=line.get("label"),
                phase=line.get("phase"),
                model=line.get("model"),
                duration_ms=_as_int(line.get("duration_ms")),
                prompt_tokens=_as_int(line.get("prompt_tokens")),
                completion_tokens=_as_int(line.get("completion_tokens")),
            )
        )
    return children


def project_run(directory: Path, *, now_ms: int) -> WorkflowRunView | None:
    """One run directory's view, or None when it holds no readable meta."""
    meta = _load_json(directory / "meta.json")
    run_id = meta.get("run_id")
    if not isinstance(run_id, str) or not run_id:
        return None
    status = str(meta.get("status") or "running")
    raw_phases = meta.get("phases")
    phases = (
        [str(p.get("title") or "") for p in raw_phases if isinstance(p, dict)]
        if isinstance(raw_phases, list)
        else []
    )
    current = meta.get("current_phase")
    current = current if isinstance(current, str) else None
    current_index = phases.index(current) if current in phases else -1
    phase_states = [
        "active"
        if index == current_index
        else "done"
        if index < current_index
        else "pending"
        for index in range(len(phases))
    ]
    created_at = float(meta.get("created_at") or 0.0)
    settled_at = meta.get("settled_at")
    settled_at = float(settled_at) if isinstance(settled_at, int | float) else None
    ended = settled_at if settled_at is not None else now_ms / 1000.0
    pause_message = meta.get("pause_message")
    gates = (
        [WorkflowGateView(kind="await_user", message=str(pause_message or ""))]
        if status == "awaiting_user"
        else []
    )
    return WorkflowRunView(
        run_id=run_id,
        display_name=str(meta.get("display_name") or run_id),
        workflow_name=str(meta.get("workflow_name") or ""),
        status=status,
        phases=phases,
        current_phase=current,
        phase_states=phase_states,
        description=meta.get("description")
        if isinstance(meta.get("description"), str)
        else None,
        agents_admitted=int(meta.get("agents_admitted") or 0),
        agent_budget=int(meta.get("agent_budget") or 0),
        created_at=created_at,
        settled_at=settled_at,
        elapsed_ms=max(0, int((ended - created_at) * 1000.0)),
        error=meta.get("error") if isinstance(meta.get("error"), str) else None,
        pause_message=pause_message if isinstance(pause_message, str) else None,
        gates=gates,
        children=_children_from_journal(
            _load_journal_lines(directory / "journal.jsonl")
        ),
    )


def _run_signature(directory: Path) -> tuple[Any, Any] | None:
    meta = _stat_signature(directory / "meta.json")
    journal = _stat_signature(directory / "journal.jsonl")
    if meta is None and journal is None:
        return None
    return (meta, journal)


class WorkflowsFeedService:
    """Process-wide workflow run feed: one watcher set, one poller."""

    def __init__(self, *, home: Callable[[], Path] = lambda: VIBE_HOME.path) -> None:
        self._home = home
        self._listeners: dict[int, Notify] = {}
        self._next_listener = 0
        # Runs the todo mirror retained: the poller also runs for these, even
        # with no watching client (headless, ACP), and stops when the last of
        # both interests goes away.
        self._retained: dict[str, int] = {}
        self._observers: list[RunsObserver] = []
        self._task: asyncio.Task[None] | None = None
        self._snapshot: dict[str, tuple[Any, Any] | None] = {}
        self._closed = False

    @staticmethod
    def handles(method: str) -> bool:
        return method in {"workflows/runs/watch", "workflows/control"}

    async def dispatch(
        self,
        method: str,
        raw_params: dict[str, Any],
        *,
        root: SessionMCPControl | None,
        notify: Notify,
    ) -> tuple[Any, Callable[[], None] | None]:
        match method:
            case "workflows/runs/watch":
                validate_wire(WorkflowRunsWatchParams, raw_params)
                return WorkflowRunsWatchResponse(), self.listen(notify)
            case "workflows/control":
                params = validate_wire(WorkflowControlParams, raw_params)
                return await control_workflow(root, params), None
            case _:
                raise AssertionError(f"unhandled workflow method {method!r}")

    def listen(self, notify: Notify) -> Callable[[], None]:
        """One channel's ``workflows/runs/updated``; call the result to stop it."""
        key = self._next_listener
        self._next_listener += 1
        self._listeners[key] = notify
        # The first watch always pushes once, so the client never waits for a
        # change: reset the snapshot so the next poll sees every run as new.
        self._snapshot = {}
        self._ensure_poller()

        def stop() -> None:
            self._listeners.pop(key, None)
            self._stop_poller_if_idle()

        return stop

    def retain(self, run_id: str) -> None:
        """Keep the poller running for ``run_id`` even with no watcher."""
        self._retained[run_id] = self._retained.get(run_id, 0) + 1
        self._ensure_poller()

    def release(self, run_id: str) -> None:
        """Drop one retained interest in ``run_id``; the last one may stop the poller."""
        count = self._retained.get(run_id, 0) - 1
        if count > 0:
            self._retained[run_id] = count
        else:
            self._retained.pop(run_id, None)
        self._stop_poller_if_idle()

    def add_observer(self, observer: RunsObserver) -> None:
        """One feed consumer, called with the projected runs on every changed push."""
        if observer not in self._observers:
            self._observers.append(observer)
        self._ensure_poller()

    def _stop_poller_if_idle(self) -> None:
        if not self._listeners and not self._retained and self._task is not None:
            self._task.cancel()
            self._task = None

    def _ensure_poller(self) -> None:
        if (
            self._task is None
            and not self._closed
            and (self._listeners or self._retained)
        ):
            self._task = asyncio.create_task(self._poll())

    async def _poll(self) -> None:
        while True:
            await asyncio.sleep(POLL_INTERVAL_S)
            await self._push_if_changed()

    async def _push_if_changed(self) -> None:
        root = runs_root(self._home())
        current: dict[str, tuple[Any, Any] | None] = {}
        try:
            directories = sorted(p for p in root.iterdir() if p.is_dir())
        except OSError:
            directories = []
        for directory in directories:
            signature = _run_signature(directory)
            if signature is not None:
                current[directory.name] = signature
        if current == self._snapshot:
            return
        self._snapshot = current
        now_ms = int(time.time() * 1000.0)
        runs = [
            view
            for directory in directories
            if (view := project_run(directory, now_ms=now_ms)) is not None
        ]
        runs.sort(key=lambda view: view.created_at, reverse=True)
        params = WorkflowRunsUpdatedParams(runs=runs)
        for notify in list(self._listeners.values()):
            with contextlib.suppress(Exception):
                await notify("workflows/runs/updated", params)
        for observer in list(self._observers):
            with contextlib.suppress(Exception):
                await observer(runs)

    async def close(self) -> None:
        self._closed = True
        self._listeners.clear()
        self._retained.clear()
        self._observers.clear()
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None


_FEED_SERVICE: WorkflowsFeedService | None = None


def feed_service() -> WorkflowsFeedService:
    """The process-wide run feed, shared by watchers and the todo mirror."""
    global _FEED_SERVICE
    if _FEED_SERVICE is None:
        _FEED_SERVICE = WorkflowsFeedService()
    return _FEED_SERVICE


class WorkflowTodoMirror:
    """Mirrors a live run's phases into the session's todo list (MTY-1241).

    The app server records session -> run when it observes a ``workflows_start``
    tool result; the feed's own poller interest keeps the phases coming while
    the run is live, and a settled run releases it.
    """

    def __init__(self, *, tools: Any, service: WorkflowsFeedService) -> None:
        self._tools = tools
        self._service = service
        # run_id -> session_id
        self._runs: dict[str, str] = {}
        self._observing = False

    def note_workflow_start(self, session_id: str, run_id: str) -> None:
        self._runs[run_id] = session_id
        if not self._observing:
            self._observing = True
            self._service.add_observer(self._on_runs)
        self._service.retain(run_id)

    async def _on_runs(self, runs: list[WorkflowRunView]) -> None:
        for view in runs:
            session_id = self._runs.get(view.run_id)
            if session_id is None:
                continue
            if view.phases:
                self._tools.mirror_workflow_run(
                    session_id, view.run_id, view.phases, view.phase_states
                )
            if view.status in TERMINAL_RUN_STATUSES:
                self._tools.settle_workflow_run(session_id, view.run_id, view.status)
                del self._runs[view.run_id]
                self._service.release(view.run_id)


async def control_workflow(
    root: SessionMCPControl | None, params: WorkflowControlParams
) -> WorkflowControlResponse:
    """Answer a gate / pause / stop / resume through the plugin's MCP tool."""
    if root is None:
        return WorkflowControlResponse(
            ok=False, message="no session on this connection"
        )
    result = await harness_call(
        root.call_mcp_server_tool(
            server_name=WORKFLOWS_MCP_SERVER,
            remote_name=WORKFLOWS_CONTROL_TOOL,
            arguments={"action": params.action, "run_id": params.run_id},
        )
    )
    message = ""
    content = result.get("content")
    if isinstance(content, list):
        message = " ".join(
            str(block.get("text"))
            for block in content
            if isinstance(block, dict) and isinstance(block.get("text"), str)
        )
    return WorkflowControlResponse(
        ok=not result.get("isError", False), message=message or None
    )
