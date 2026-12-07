"""The opt-in governance status feed (MTY-1234, ADR 0024 shape on 3.x).

A client sends ``governance/status/watch`` with a session id and gets ``{}``
back; the server then pushes ``governance/statusUpdated`` with the session's
providers, once at first and then only when the list changes. An empty list
means the session is not governed.

On 3.x there is no native governance state: the one governance engine is the
``mistty-gates`` hook plugin, whose state is a JSON file per project under
``<home>/mistty-hub/gates/`` keyed by the session's folder. The plugin folder
is vendored and pinned, so the feed reads that file read-only and mirrors its
vocabulary here; a drift test fails when the plugin changes its mind.

Any host hook can also report through a top-level ``governance`` object in
its session-start stdout. The hook's configured name is its ``source``; the
latest report replaces its earlier one. Hook entries follow the state-file
entry. Harness-run plugin hook stdout never reaches the app server, so a
pre_tool hook cannot report this way on 3.x.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from vibe.app_server._dispatch import DispatchResult
from vibe.app_server._file_watch import awatch_rooted
from vibe.app_server.protocol import (
    EmptyResponse,
    GovernanceGate,
    GovernanceProvider,
    GovernanceStatusUpdated,
)
from vibe.core.paths import VIBE_HOME
from vibe.observability.logging import logger

type SendNotification = Callable[[str, Any], Awaitable[None]]

# Read-only mirrors of the mistty-gates vocabulary (vibe/plugins/builtins/
# mistty-gates/hooks/gates.py). The drift test loads the plugin and fails
# when any of these no longer matches.
GATES: tuple[str, ...] = ("plan", "tests", "root-cause", "write")
MODE_GATES: dict[str, tuple[str, ...]] = {
    "work": ("plan", "tests"),
    "debug": ("root-cause",),
    "investigate": ("write",),
    "review": (),
    "conversation": (),
    "patch": (),
    "dev": (),
}
MODES: tuple[str, ...] = tuple(MODE_GATES)
# The plugin's store_root("gates"): <home>/mistty-hub/gates.


def _default_state_dir() -> Path:
    return VIBE_HOME.path / "mistty-hub" / "gates"


STATE_DIR = _default_state_dir()
GATES_SOURCE = "mistty-gates"

# ADR 0024 bounds.
MAX_PROVIDERS = 4
MAX_GATES = 8
MAX_CHARS = 120

GOVERNANCE_STATUS_UPDATED = "governance/statusUpdated"


def bounded_text(value: object) -> str:
    """One stringy field, cut at the ADR bound."""
    return str(value)[:MAX_CHARS] if isinstance(value, str) else ""


def _bounded_mode(value: object) -> str:
    return bounded_text(value)


def _bounded_blocks(value: object) -> str | None:
    return bounded_text(value) if isinstance(value, str) and value else None


def state_path(project: Path) -> Path:
    """The plugin's state file for one project folder (read-only mirror)."""
    digest = hashlib.sha256(str(_real_path(project)).encode()).hexdigest()[:16]
    return STATE_DIR / f"{digest}.json"


def _real_path(project: Path) -> Path:
    return Path(os.path.realpath(project))


def _gate_open(mode: str, approved: list[str], root_cause: str, wanted: str) -> bool:
    """The plugin's gate_open rule, mirrored: debug's root-cause gate also
    needs a recorded root cause.
    """
    if wanted not in approved:
        return False
    return not (mode == "debug" and wanted == "root-cause" and not root_cause.strip())


def _phase(mode: str, approved: list[str], root_cause: str) -> str | None:
    """The plugin's phase rule, mirrored: only work has phases."""
    if mode != "work":
        return None
    if "plan" not in approved:
        return "planning"
    if "tests" not in approved:
        return "tests"
    return "implementation"


def _blocks(mode: str, approved: list[str], root_cause: str) -> str | None:
    """What the mode refuses right now, in the plugin's own wording."""
    if mode in {"review", "conversation"}:
        return "every edit"
    if mode == "debug" and not _gate_open(mode, approved, root_cause, "root-cause"):
        return "every edit but the plan, until a root cause is recorded"
    if mode == "investigate" and "write" not in approved:
        return "every edit but the plan, until the write gate opens"
    if mode == "work" and "plan" not in approved:
        return "every edit but the plan, until the plan gate opens"
    if mode == "work" and "tests" not in approved:
        return "source edits (test files are allowed), until the tests gate opens"
    return None


def entry_from_state(project: Path) -> dict[str, Any] | None:
    """The mistty-gates entry for a project folder, or None with no state file.

    Damaged files fail closed to review, mirroring the plugin's load, so the
    feed never shows an ungoverned session while the hook refuses edits.
    """
    try:
        raw = json.loads(state_path(project).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        raw = None
    if not isinstance(raw, dict):
        raw = {}
    mode = _bounded_mode(raw.get("mode"))
    if mode not in MODE_GATES:
        mode = "review"
    raw_approved = raw.get("approved")
    approved = [
        gate
        for gate in (raw_approved if isinstance(raw_approved, list) else ())
        if isinstance(gate, str) and gate in GATES
    ]
    root_cause = raw.get("root_cause") if isinstance(raw.get("root_cause"), str) else ""
    gates = [
        GovernanceGate(
            name=gate[:MAX_CHARS], approved=_gate_open(mode, approved, root_cause, gate)
        )
        for gate in MODE_GATES.get(mode, ())[:MAX_GATES]
    ]
    return {
        "source": GATES_SOURCE,
        "mode": mode,
        "gates": [gate.model_dump() for gate in gates],
        "blocks": _blocks(mode, approved, root_cause),
        "phase": _phase(mode, approved, root_cause),
        "grants": [],
    }


def parse_hook_governance(raw: object, source: str) -> dict[str, Any] | None:
    """One hook's top-level ``governance`` object, bounded; None when malformed."""
    if not isinstance(raw, dict):
        return None
    gates: list[dict[str, Any]] = []
    raw_gates = raw.get("gates")
    if isinstance(raw_gates, list):
        for gate in raw_gates[:MAX_GATES]:
            if not isinstance(gate, dict):
                return None
            gates.append({
                "name": bounded_text(gate.get("name")),
                "approved": bool(gate.get("approved")),
            })
    grants = raw.get("grants")
    if not isinstance(grants, list):
        grants = []
    return {
        "source": bounded_text(source) or "hook",
        "mode": _bounded_mode(raw.get("mode")),
        "gates": gates,
        "blocks": _bounded_blocks(raw.get("blocks")),
        "phase": _bounded_blocks(raw.get("phase")),
        "grants": [bounded_text(grant) for grant in grants if isinstance(grant, str)][
            :MAX_GATES
        ],
    }


class GovernanceReports:
    """The host-hook governance reports of every session, process-wide.

    Written where a session's start hooks run, read by any connection's
    feed, so a client watching a session sees the same reports whichever
    channel hosts it.
    """

    def __init__(self) -> None:
        self._reports: dict[str, dict[str, dict[str, Any]]] = {}
        self._listeners: dict[str, list[Callable[[], None]]] = {}

    def report(self, session_id: str, source: str, raw: object) -> None:
        """Store one hook's report; a malformed object drops with a warning."""
        entry = parse_hook_governance(raw, source)
        if entry is None:
            logger.warning(
                "governance object of hook %s is malformed; dropped (MTY-1234)", source
            )
            return
        reports = self._reports.setdefault(session_id, {})
        if reports.get(entry["source"]) == entry:
            return
        reports[entry["source"]] = entry
        for listener in self._listeners.get(session_id, []):
            listener()

    def entries(self, session_id: str) -> list[dict[str, Any]]:
        """The session's hook entries, in first-report order."""
        return list(self._reports.get(session_id, {}).values())

    def subscribe(
        self, session_id: str, listener: Callable[[], None]
    ) -> Callable[[], None]:
        """Listen for reports on one session; returns the unsubscribe."""
        listeners = self._listeners.setdefault(session_id, [])
        listeners.append(listener)

        def unsubscribe() -> None:
            listeners.remove(listener)

        return unsubscribe


class GovernanceFeed:
    """One connection's ``governance/status/watch`` subscription.

    Copies the lease subscription's lifecycle: one task, retargeted by a new
    watch, taken at close; the initial push rides the response's
    ``after_response`` so it is only sent once the watch reply is out.
    """

    def __init__(
        self, send_notification: SendNotification, reports: GovernanceReports
    ) -> None:
        self._send_notification = send_notification
        self._reports = reports
        self._unsubscribe: Callable[[], None] | None = None
        self._task: asyncio.Task[None] | None = None
        self._watching: asyncio.Lock = asyncio.Lock()
        # One push at a time, so two triggers of the same change push once.
        self._pushing: asyncio.Lock = asyncio.Lock()
        self._session_id: str | None = None
        self._project: Path | None = None
        self._last: list[GovernanceProvider] | None = None

    async def watch(self, session_id: str, project: Path | None) -> DispatchResult:
        async with self._watching:
            for task in self._take():
                task.cancel()
            if self._unsubscribe is not None:
                self._unsubscribe()
                self._unsubscribe = None
            self._session_id = session_id
            self._project = project
            self._last = None
            self._unsubscribe = self._reports.subscribe(session_id, self.hook_reported)
            written: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
            task = asyncio.create_task(self._publish(written))
            self._task = task
            task.add_done_callback(self._finished)
        return DispatchResult(
            EmptyResponse(),
            after_response=lambda: _settle(written, True),
            on_response_abandoned=lambda: _settle(written, False),
        )

    async def _providers(self) -> list[GovernanceProvider]:
        """The session's provider entries, state file first, bounded."""
        entries: list[dict[str, Any]] = []
        if self._project is not None:
            state_entry = await asyncio.to_thread(entry_from_state, self._project)
            if state_entry is not None:
                entries.append(state_entry)
        entries.extend(self._reports.entries(self._session_id))
        providers: list[GovernanceProvider] = []
        for entry in entries[:MAX_PROVIDERS]:
            try:
                providers.append(GovernanceProvider.model_validate(entry))
            except Exception:
                logger.warning("governance entry %r is malformed; dropped", entry)
        return providers

    def hook_reported(self) -> None:
        """A hook reported: refresh and push if the list changed."""
        self._refresh()

    def turn_ended(self, session_id: str) -> None:
        """Each turn end catches a state file changed outside the server."""
        if session_id != self._session_id:
            return
        self._refresh()

    def _refresh(self) -> None:
        if self._session_id is None:
            return
        task = asyncio.create_task(self._push_if_changed())
        task.add_done_callback(_log_push_error)

    async def _push_if_changed(self) -> None:
        async with self._pushing:
            providers = await self._providers()
            if providers == (self._last or []):
                return
            await self._push(providers)

    async def _push(self, providers: list[GovernanceProvider]) -> None:
        assert self._session_id is not None
        self._last = providers
        await self._send_notification(
            GOVERNANCE_STATUS_UPDATED,
            GovernanceStatusUpdated(session_id=self._session_id, providers=providers),
        )

    async def _publish(self, written: asyncio.Future[bool]) -> None:
        if not await written:
            return
        # The first push always goes out, empty list included: it tells the
        # client the session is not governed.
        async with self._pushing:
            self._last = await self._providers()
            await self._push(self._last)
        if self._project is None:
            return

        def relevant(path: Path) -> bool:
            return self._project is not None and path == state_path(self._project)

        try:
            async for _batch in awatch_rooted(STATE_DIR, relevant=relevant):
                if self._project is None:
                    return
                await self._push_if_changed()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("Governance status watch stopped", exc_info=True)

    def _take(self) -> list[asyncio.Task[None]]:
        task = self._task
        self._task = None
        return [] if task is None else [task]

    def _finished(self, task: asyncio.Task[None]) -> None:
        if self._task is task:
            self._task = None

    def close(self) -> list[asyncio.Task[None]]:
        """Stop the watch; the caller awaits or cancels the returned task."""
        self._session_id = None
        if self._unsubscribe is not None:
            self._unsubscribe()
            self._unsubscribe = None
        return self._take()


def _settle(written: asyncio.Future[bool], value: bool) -> None:
    if not written.done():
        written.set_result(value)


def _log_push_error(task: asyncio.Task[None]) -> None:
    if not task.cancelled() and task.exception() is not None:
        logger.warning("Governance status push failed", exc_info=task.exception())
