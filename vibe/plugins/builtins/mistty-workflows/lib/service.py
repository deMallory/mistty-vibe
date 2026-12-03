"""The control verbs over run_control plus the store.

The 2.x service bridged the typed tool and the app-server RPC; in the
plugin the MCP tools are the only surface, so this is the pause, stop
and resume-and-drive logic they share. Telemetry and the context file
are not part of the plugin port. A start or a resume returns while its
run is still live: the drive thread this module starts finishes the run
in the background, and pause and stop land through run_control.
"""

from __future__ import annotations

from collections.abc import Callable
import logging
from pathlib import Path
import threading
import time
from typing import Any

from control import run_control
from errors import WorkflowStateError
from models import RunMeta, RunStatus, WorkflowReport
from port import WorkflowChildPort
from runner import begin_resume, begin_run, drive_run, note_process_exit
from store import WorkflowStore

logger = logging.getLogger(__name__)

_SETTLE_SECONDS = 10.0
PortFor = Callable[[str], WorkflowChildPort]


class WorkflowControlService:
    """Token resolve, pause, stop, and start/resume-and-drive for one store.

    The MCP tools call these, so the two surfaces cannot drift. Every
    method runs on the caller's thread; the drive thread a start or a
    resume starts settles the run in the background.
    """

    def __init__(self, store: WorkflowStore, *, cwd: Path | None = None) -> None:
        self._store = store
        self._cwd = cwd

    def resolve(self, token: str) -> RunMeta:
        live_id = run_control.live_id_for(token)
        if live_id is not None:
            return self._store.load(live_id)
        found = self._load_token(token)
        if found is not None:
            return found
        matches = [
            meta for meta in self._store.list_metas() if meta.display_name == token
        ]
        if len(matches) == 1:
            return matches[0]
        if not matches:
            raise WorkflowStateError(f"unknown workflow run: {token}")
        raise WorkflowStateError(f"workflow display name is ambiguous: {token}")

    def start(
        self,
        script: str,
        *,
        port_for: PortFor,
        args: dict[str, Any] | None = None,
        agent_budget: int = 128,
    ) -> WorkflowReport:
        """Create a run, attach it, and start its drive thread."""
        report = begin_run(self._store, script, args=args, agent_budget=agent_budget)
        return self._drive_admitted(report, port_for=port_for)

    def resume(
        self, token: str, *, port_for: PortFor, agent_budget: int | None = None
    ) -> WorkflowReport:
        """Reopen a settled run, attach it, and start its drive thread."""
        run_id = self.resolve(token).run_id
        report = begin_resume(self._store, run_id, agent_budget=agent_budget)
        return self._drive_admitted(report, port_for=port_for)

    def pause(self, token: str) -> RunMeta:
        """Pause a run; a live run gets a bounded wait to settle.

        A live run that has not settled within the bound comes back
        ``running``; workflows_report shows the outcome once it settles.
        """
        meta = self.resolve(token)
        if run_control.request(meta.run_id, "pause"):
            return self._settle(meta.run_id)
        meta = self._store.load(meta.run_id)
        if meta.status is RunStatus.RUNNING:
            raise WorkflowStateError(
                "workflow run is not live; stop it before resuming"
            )
        return meta

    def stop(self, token: str) -> RunMeta:
        """Stop a run; a live run interrupts its in-flight children.

        The wait for a live run to settle is bounded like ``pause``.
        """
        meta = self.resolve(token)
        if run_control.request(meta.run_id, "stop"):
            return self._settle(meta.run_id)
        meta = self._store.load(meta.run_id)
        if meta.status is RunStatus.RUNNING:
            note_process_exit(self._store, meta.run_id)
            meta = self._store.load(meta.run_id)
        elif meta.status in {RunStatus.PAUSED, RunStatus.AWAITING_USER}:
            # A parked run has no drive to hear the request, so settle it
            # here the way a live stop settles.
            meta = self._settle_parked_stop(meta)
        return meta

    def _drive_admitted(
        self, report: WorkflowReport, *, port_for: PortFor
    ) -> WorkflowReport:
        if report.status is not RunStatus.RUNNING or report.run_id is None:
            # A script that fails to parse never gets a drive thread.
            return report
        port = port_for(report.run_id)
        thread = threading.Thread(
            target=drive_run,
            args=(self._store, report.run_id),
            kwargs={"child_port": port, "cwd": self._cwd},
            name=f"mistty-workflow:{report.run_id}",
            daemon=True,
        )
        try:
            thread.start()
        except Exception as exc:
            logger.error(
                "workflow thread failed to start run_id=%s error=%s", report.run_id, exc
            )
            return self._abandon_admission(report.run_id, str(exc))
        return report

    def _settle(self, run_id: str) -> RunMeta:
        run_control.wait_until_idle(run_id, timeout=_SETTLE_SECONDS)
        return self._store.load(run_id)

    def _settle_parked_stop(self, meta: RunMeta) -> RunMeta:
        meta.status = RunStatus.FAILED
        meta.error = "stopped"
        meta.pause_kind = None
        meta.pause_message = None
        meta.settled_at = time.time()
        self._store.save(meta)
        return meta

    def _abandon_admission(self, run_id: str, error: str) -> WorkflowReport:
        meta = self._store.load(run_id)
        if meta.status is RunStatus.RUNNING:
            meta.status = RunStatus.FAILED
            meta.error = error
            self._store.save(meta)
        if run_control.is_live(run_id):
            run_control.detach(run_id)
        return WorkflowReport(
            status=meta.status,
            workflow_name=meta.workflow_name,
            display_name=meta.display_name,
            run_id=meta.run_id,
            error=meta.error,
            agent_budget=meta.agent_budget,
            agents_admitted=meta.agents_admitted,
        )

    def _load_token(self, token: str) -> RunMeta | None:
        try:
            return self._store.load(token)
        except WorkflowStateError as exc:
            text = str(exc)
            if text.startswith("unknown run") or text.startswith("invalid run id"):
                return None
            raise
