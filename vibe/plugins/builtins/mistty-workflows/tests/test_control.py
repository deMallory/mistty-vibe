"""Rows for the control verbs: pause, stop, resume, budgets, kill recovery.

The fake interruptible child blocks each wait until the test finishes it or
a stop interrupts it, so every row drives a live run on a real thread the
way the service drives one. The kill row simulates a dead server with a
SystemExit mid-panel: the drive thread dies with the meta still `running`
and the lock released, exactly what a killed process leaves behind.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-workflows
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any
import unittest

import pytest

# The kill row ends its drive thread on SystemExit by design; the unhandled
# thread exception that follows is the killed server, not a failure.
pytestmark = pytest.mark.filterwarnings(
    "ignore::pytest.PytestUnhandledThreadExceptionWarning"
)

PLUGIN = Path(__file__).resolve().parents[1]
SERVER = PLUGIN / "mcp" / "server.py"
sys.path.insert(0, str(PLUGIN / "lib"))

from control import run_control  # noqa: E402
from errors import WorkflowStateError  # noqa: E402
from journal import Journal  # noqa: E402
from models import (  # noqa: E402
    AgentRequest,
    AgentResult,
    ChildSnapshot,
    JournalAction,
    RunStatus,
)
from runner import (  # noqa: E402
    begin_resume,
    begin_run,
    drive_run,
    note_process_exit,
    resume_run,
    start_run,
)
from service import WorkflowControlService  # noqa: E402
from store import WorkflowStore  # noqa: E402

ONE_AGENT = """
meta = {"name": "stop-agent", "description": "One long child"}
result = agent("Work.", label="work")
complete({"label": result["output"]["label"]})
"""

PANEL = """
meta = {"name": "stop-panel", "description": "Three long children"}
results = parallel([
    {"prompt": "Check one.", "label": "one"},
    {"prompt": "Check two.", "label": "two"},
    {"prompt": "Check three.", "label": "three"},
])
labels = []
for result in results:
    labels.append(result["output"]["label"])
complete({"labels": labels})
"""

PANEL_KILL = """
meta = {"name": "kill-panel", "description": "Two children, then a third"}
results = parallel([
    {"prompt": "Check one.", "label": "one"},
    {"prompt": "Check two.", "label": "two"},
])
last = agent("Check three.", label="three")
complete({
    "labels": [r["output"]["label"] for r in results] + [last["output"]["label"]]
})
"""

SCORED = """
meta = {"name": "stop-restate", "description": "One child that must restate"}
result = agent("Score it.", label="scorer", output_schema={
    "type": "object",
    "required": ["score"],
    "properties": {"score": {"type": "integer"}},
})
complete({"score": result["output"]["score"]})
"""

TWO_AGENTS_BUDGET_ONE = """
meta = {"name": "two-agents", "description": "Spend past the budget"}
first = agent("First job.", label="first")
second = agent("Second job.", label="second")
complete({"ok": True})
"""

AGENT_THEN_PANEL = """
meta = {"name": "agent-then-panel", "description": "Panel follows a spend"}
first = agent("First job.", label="first")
rest = parallel([
    {"prompt": "A.", "label": "a"},
    {"prompt": "B.", "label": "b"},
    {"prompt": "C.", "label": "c"},
])
complete({"ok": True})
"""


class FakeInterruptibleChild:
    """Child port whose waits block until the test settles them.

    The first settle wins: an interrupt turns a still-running child into a
    cancelled result, while `finish` gives it a successful one. `follow_up`
    opens a second turn that blocks the same way; `follow_up_output`, when
    set, is what that turn answers with.
    """

    def __init__(
        self, *, ignore_interrupts: bool = False, autofinish: bool = False
    ) -> None:
        self.ignore_interrupts = ignore_interrupts
        self.autofinish = autofinish
        self.started: list[AgentRequest] = []
        self.interrupted: list[str] = []
        self.results: dict[str, AgentResult] = {}
        self.follow_ups: list[tuple[str, str]] = []
        self.follow_up_output: Any = None
        self.launched = threading.Semaphore(0)
        self._labels: dict[str, str | None] = {}
        self._settled: dict[str, threading.Event] = {}
        self._lock = threading.Lock()

    def start(self, request: AgentRequest) -> str:
        with self._lock:
            self.started.append(request)
            session_id = f"child-{len(self.started)}"
            self._labels[session_id] = request.label
            self._settled[session_id] = threading.Event()
        self.launched.release()
        if self.autofinish:
            # A synchronous run needs a child that answers immediately.
            self._settle(session_id, cancelled=False)
        return session_id

    def wait(self, session_id: str) -> AgentResult:
        if not self.autofinish:
            self._settled[session_id].wait()
        return self.results[session_id]

    def follow_up(self, session_id: str, prompt: str) -> AgentResult:
        with self._lock:
            self.follow_ups.append((session_id, prompt))
            self._settled[session_id] = threading.Event()
        if self.autofinish:
            return self._restate(session_id)
        self.launched.release()
        output = self.follow_up_output
        if output is None:
            return self.wait(session_id)
        self.finish(session_id, output=output)
        return self.wait(session_id)

    def _restate(self, session_id: str) -> AgentResult:
        first = self.results[session_id]
        output = (
            self.follow_up_output if self.follow_up_output is not None else first.output
        )
        restated = AgentResult(
            agent_id=first.agent_id,
            success=first.success,
            output=output,
            cancelled=first.cancelled,
            tokens_used=first.tokens_used + 1,
            child_session_id=first.child_session_id,
        )
        self.results[session_id] = restated
        return restated

    def interrupt(self, session_id: str) -> None:
        with self._lock:
            self.interrupted.append(session_id)
        if not self.ignore_interrupts:
            self._settle(session_id, cancelled=True)

    def finish(self, session_id: str, output: Any = None) -> None:
        self._settle(session_id, cancelled=False, output=output)

    def finish_all(self) -> None:
        with self._lock:
            session_ids = list(self._settled)
        for session_id in session_ids:
            self.finish(session_id)

    def lookup(
        self, session_id: str, request: AgentRequest | None = None
    ) -> ChildSnapshot:
        del request
        with self._lock:
            event = self._settled.get(session_id)
            finished = event is not None and event.is_set()
            result = self.results.get(session_id) if finished else None
        return ChildSnapshot(session_id=session_id, finished=finished, result=result)

    def apply(self, session_id: str) -> dict[str, Any]:
        del session_id
        raise WorkflowStateError("apply_worktree was removed")

    def _settle(self, session_id: str, *, cancelled: bool, output: Any = None) -> None:
        with self._lock:
            event = self._settled.get(session_id)
            if event is None or event.is_set():
                return
            label = self._labels[session_id]
            self.results[session_id] = AgentResult(
                agent_id=session_id,
                success=not cancelled,
                output=(
                    "interrupted by parent"
                    if cancelled
                    else output
                    if output is not None
                    else {"label": label}
                ),
                cancelled=cancelled,
                tokens_used=1,
                child_session_id=session_id,
            )
            event.set()


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = WorkflowStore(Path(self.tmp.name) / "runs")
        self._ports: list[FakeInterruptibleChild] = []

    def port(self, **kwargs: Any) -> FakeInterruptibleChild:
        child = FakeInterruptibleChild(**kwargs)
        self._ports.append(child)
        self.addCleanup(child.finish_all)
        return child

    def drive(self, run_id: str, port: FakeInterruptibleChild) -> threading.Thread:
        driver = threading.Thread(
            target=drive_run, args=(self.store, run_id), kwargs={"child_port": port}
        )
        driver.start()
        self.addCleanup(driver.join, 5.0)
        return driver

    def launched(self, port: FakeInterruptibleChild, count: int) -> None:
        for _ in range(count):
            self.assertTrue(
                port.launched.acquire(timeout=5.0), "a child was never launched"
            )

    def lines(self, run_id: str, action: JournalAction) -> list[str]:
        journal = Journal.load(self.store.journal_path(run_id))
        return [
            line.child_session_id or ""
            for line in journal.lines
            if line.action == action
        ]

    def until(self, predicate: Any) -> None:
        deadline = time.monotonic() + 5.0
        while not predicate():
            self.assertLess(time.monotonic(), deadline, "timed out waiting for the run")
            time.sleep(0.01)


class PauseStop(_Base):
    def test_pause_lets_a_child_finish_and_settles_paused(self) -> None:
        port = self.port()
        run_id = begin_run(self.store, ONE_AGENT).run_id or ""
        driver = self.drive(run_id, port)
        self.launched(port, 1)
        self.assertTrue(run_control.request(run_id, "pause"))
        time.sleep(0.3)
        self.assertTrue(driver.is_alive(), "pause must not cut the child short")
        port.finish("child-1")
        self.until(lambda: not driver.is_alive())
        self.assertEqual(port.interrupted, [])
        self.assertEqual(self.store.load(run_id).status, RunStatus.PAUSED)
        self.assertEqual(self.lines(run_id, JournalAction.RESULT), ["child-1"])

    def test_resume_after_pause_completes_without_rerunning(self) -> None:
        port = self.port()
        run_id = begin_run(self.store, ONE_AGENT).run_id or ""
        driver = self.drive(run_id, port)
        self.launched(port, 1)
        run_control.request(run_id, "pause")
        port.finish("child-1")
        self.until(lambda: not driver.is_alive())
        self.assertEqual(self.store.load(run_id).status, RunStatus.PAUSED)
        done = resume_run(self.store, run_id, child_port=self.port())
        self.assertEqual(done.status, RunStatus.COMPLETED)
        self.assertEqual(done.result, {"label": "work"})
        self.assertEqual([r.label for r in port.started], ["work"])

    def test_stop_interrupts_a_running_agent_and_settles_stopped(self) -> None:
        port = self.port()
        run_id = begin_run(self.store, ONE_AGENT).run_id or ""
        driver = self.drive(run_id, port)
        self.launched(port, 1)
        began = time.monotonic()
        meta = WorkflowControlService(self.store).stop(run_id)
        elapsed = time.monotonic() - began
        self.until(lambda: not driver.is_alive())
        self.assertLess(elapsed, 3.0, f"stop waited for the child: {elapsed:.2f}s")
        self.assertEqual(meta.status, RunStatus.FAILED)
        self.assertIn("stopped", meta.error or "")
        self.assertEqual(port.interrupted, ["child-1"])
        self.assertEqual(self.lines(run_id, JournalAction.ABANDON), ["child-1"])
        self.assertEqual(self.lines(run_id, JournalAction.RESULT), [])

    def test_stop_interrupts_every_in_flight_child_of_a_panel(self) -> None:
        port = self.port()
        run_id = begin_run(self.store, PANEL).run_id or ""
        driver = self.drive(run_id, port)
        self.launched(port, 3)
        port.finish("child-1")
        self.until(lambda: self.lines(run_id, JournalAction.RESULT) == ["child-1"])
        began = time.monotonic()
        meta = WorkflowControlService(self.store).stop(run_id)
        elapsed = time.monotonic() - began
        self.until(lambda: not driver.is_alive())
        self.assertLess(elapsed, 3.0, f"stop drained the panel: {elapsed:.2f}s")
        self.assertEqual(meta.status, RunStatus.FAILED)
        self.assertIn("stopped", meta.error or "")
        self.assertEqual(self.lines(run_id, JournalAction.RESULT), ["child-1"])
        self.assertEqual(
            sorted(self.lines(run_id, JournalAction.ABANDON)), ["child-2", "child-3"]
        )

    def test_resume_after_a_panel_stop_relaunches_only_interrupted_slots(self) -> None:
        stopped = self.port()
        run_id = begin_run(self.store, PANEL).run_id or ""
        driver = self.drive(run_id, stopped)
        self.launched(stopped, 3)
        stopped.finish("child-1")
        self.until(lambda: self.lines(run_id, JournalAction.RESULT) == ["child-1"])
        WorkflowControlService(self.store).stop(run_id)
        self.until(lambda: not driver.is_alive())
        resumed = self.port()
        begin_resume(self.store, run_id)
        driver2 = self.drive(run_id, resumed)
        self.launched(resumed, 2)
        resumed.finish_all()
        self.until(lambda: not driver2.is_alive())
        meta = self.store.load(run_id)
        self.assertEqual(meta.status, RunStatus.COMPLETED)
        self.assertEqual(meta.result, {"labels": ["one", "two", "three"]})
        self.assertEqual([r.label for r in stopped.started], ["one", "two", "three"])
        self.assertEqual([r.label for r in resumed.started], ["two", "three"])

    def test_service_pause_of_a_parked_run_returns_its_meta(self) -> None:
        port = self.port()
        run_id = begin_run(self.store, ONE_AGENT).run_id or ""
        driver = self.drive(run_id, port)
        self.launched(port, 1)
        run_control.request(run_id, "pause")
        port.finish("child-1")
        self.until(lambda: not driver.is_alive())
        meta = WorkflowControlService(self.store).pause(run_id)
        self.assertEqual(meta.status, RunStatus.PAUSED)

    def test_service_stop_of_a_parked_run_settles_failed(self) -> None:
        port = self.port()
        run_id = begin_run(self.store, ONE_AGENT).run_id or ""
        driver = self.drive(run_id, port)
        self.launched(port, 1)
        run_control.request(run_id, "pause")
        port.finish("child-1")
        self.until(lambda: not driver.is_alive())
        meta = WorkflowControlService(self.store).stop(run_id)
        self.assertEqual(meta.status, RunStatus.FAILED)
        self.assertEqual(meta.error, "stopped")
        self.assertEqual(self.store.load(run_id).status, RunStatus.FAILED)

    def test_service_resume_drives_a_paused_run_to_the_end(self) -> None:
        port = self.port()
        run_id = begin_run(self.store, ONE_AGENT).run_id or ""
        driver = self.drive(run_id, port)
        self.launched(port, 1)
        run_control.request(run_id, "pause")
        port.finish("child-1")
        self.until(lambda: not driver.is_alive())
        fresh = self.port()
        service = WorkflowControlService(self.store)

        def port_for(current: str) -> FakeInterruptibleChild:
            self.assertEqual(current, run_id)
            return fresh

        report = service.resume(run_id, port_for=port_for)
        self.assertEqual(report.status, RunStatus.RUNNING)
        # The paused child committed before the pause: resume replays its
        # result and starts nothing.
        self.until(lambda: self.store.load(run_id).status is RunStatus.COMPLETED)
        self.assertEqual(fresh.started, [])


class KillRecovery(_Base):
    class _CrashingPort(FakeInterruptibleChild):
        """A child whose wait dies the way a killed server does.

        The crash lands on the third child's WAIT, gated until the test
        opens it: the drive dies on SystemExit with the meta still
        `running`, the lock released, the panel's two children committed
        and the third bound but never settled. An agent call runs its
        single wait on a one-worker pool, so the crash drains nothing.
        """

        def __init__(self) -> None:
            super().__init__()
            self.gate = threading.Event()

        def wait(self, session_id: str) -> AgentResult:
            if session_id == "child-3":
                self.gate.wait()
                raise SystemExit("server killed")
            return super().wait(session_id)

    def test_kill_mid_run_then_resume_reruns_nothing_finished(self) -> None:
        crashed = self._CrashingPort()
        run_id = begin_run(self.store, PANEL_KILL).run_id or ""
        driver = self.drive(run_id, crashed)
        self.launched(crashed, 2)
        crashed.finish("child-1")
        crashed.finish("child-2")
        self.until(
            lambda: self.lines(run_id, JournalAction.RESULT) == ["child-1", "child-2"]
        )
        self.launched(crashed, 1)
        crashed.gate.set()
        self.until(lambda: not driver.is_alive())
        # A killed process: the meta stays running, the lock was released,
        # and the in-flight child was admitted but never bound.
        self.assertEqual(self.store.load(run_id).status, RunStatus.RUNNING)
        self.assertFalse(self.store.lock_path(run_id).exists())
        self.assertEqual(
            self.lines(run_id, JournalAction.RESULT), ["child-1", "child-2"]
        )
        changed = note_process_exit(self.store, run_id)
        self.assertEqual(changed, [run_id])
        self.assertEqual(self.store.load(run_id).status, RunStatus.INTERRUPTED)
        fresh = self.port()
        begin_resume(self.store, run_id)
        driver2 = self.drive(run_id, fresh)
        self.launched(fresh, 1)
        fresh.finish_all()
        self.until(lambda: not driver2.is_alive())
        meta = self.store.load(run_id)
        self.assertEqual(meta.status, RunStatus.COMPLETED)
        self.assertEqual(meta.result, {"labels": ["one", "two", "three"]})
        self.assertEqual([r.label for r in fresh.started], ["three"])

    def test_resume_reopens_a_run_left_running_by_a_dead_host(self) -> None:
        run_id = begin_run(self.store, ONE_AGENT).run_id or ""
        # The process that admitted it is gone, not driving it.
        run_control.detach(run_id)
        # The host died holding the lock: the pid it names is dead, but the
        # run is still marked running. Resume must reopen it, not refuse it.
        dead = subprocess.Popen([sys.executable, "-c", "pass"])
        dead.wait()
        lock = self.store.lock_path(run_id)
        lock.parent.mkdir(parents=True, exist_ok=True)
        lock.write_text(f"{dead.pid} dead-host", encoding="utf-8")
        report = begin_resume(self.store, run_id)
        self.assertEqual(report.status, RunStatus.RUNNING)
        self.assertEqual(self.store.load(run_id).status, RunStatus.RUNNING)

    def test_note_process_exit_marks_an_admitted_run_and_clears_its_lock(self) -> None:
        run_id = begin_run(self.store, ONE_AGENT).run_id or ""
        # The process that admitted it is gone, not driving it.
        run_control.detach(run_id)
        changed = note_process_exit(self.store, run_id)
        self.assertEqual(changed, [run_id])
        meta = self.store.load(run_id)
        self.assertEqual(meta.status, RunStatus.INTERRUPTED)
        self.assertIsNotNone(meta.settled_at)
        done = resume_run(self.store, run_id, child_port=self.port(autofinish=True))
        self.assertEqual(done.status, RunStatus.COMPLETED)
        settled = self.store.load(run_id)
        self.assertIsNotNone(settled.settled_at)


class Budget(_Base):
    # start_run and resume_run drive synchronously: children answer at once.

    def port(self) -> FakeInterruptibleChild:
        return super().port(autofinish=True)

    def test_a_spent_budget_settles_budget_limited(self) -> None:
        port = self.port()
        limited = start_run(
            self.store, TWO_AGENTS_BUDGET_ONE, child_port=port, agent_budget=1
        )
        self.assertEqual(limited.status, RunStatus.BUDGET_LIMITED)
        self.assertEqual(limited.error_kind, "budget")
        self.assertEqual(len(port.started), 1)

    def test_resume_without_a_raise_fails_again(self) -> None:
        port = self.port()
        run_id = start_run(
            self.store, TWO_AGENTS_BUDGET_ONE, child_port=port, agent_budget=1
        ).run_id
        again = resume_run(self.store, run_id or "", child_port=port)
        self.assertEqual(again.status, RunStatus.BUDGET_LIMITED)
        self.assertEqual(again.error_kind, "budget")
        self.assertEqual(len(port.started), 1)

    def test_resume_with_a_raised_budget_continues(self) -> None:
        port = self.port()
        run_id = start_run(
            self.store, AGENT_THEN_PANEL, child_port=port, agent_budget=3
        ).run_id
        self.assertEqual(len(port.started), 1)
        done = resume_run(self.store, run_id or "", child_port=port, agent_budget=4)
        self.assertEqual(done.status, RunStatus.COMPLETED)
        self.assertEqual([r.label for r in port.started], ["first", "a", "b", "c"])

    def test_resume_refuses_a_lower_budget(self) -> None:
        run_id = start_run(
            self.store, TWO_AGENTS_BUDGET_ONE, child_port=self.port(), agent_budget=2
        ).run_id
        with self.assertRaises(WorkflowStateError):
            resume_run(self.store, run_id or "", child_port=self.port(), agent_budget=1)


class Schema(_Base):
    def port(self) -> FakeInterruptibleChild:
        return super().port(autofinish=True)

    def test_a_mismatch_restates_once_then_fails(self) -> None:
        port = self.port()
        report = start_run(self.store, SCORED, child_port=port)
        self.assertEqual(report.status, RunStatus.FAILED)
        self.assertEqual(len(port.follow_ups), 1, "the mismatch was never restated")

    def test_a_restate_that_conforms_completes(self) -> None:
        port = self.port()
        port.follow_up_output = {"score": 3}
        report = start_run(self.store, SCORED, child_port=port)
        self.assertEqual(report.status, RunStatus.COMPLETED)
        self.assertEqual(report.result, {"score": 3})
        self.assertEqual(len(port.follow_ups), 1)


class ServerControl(unittest.TestCase):
    """workflows_control over real MCP stdio: refusal and error shapes."""

    def _ask(self, request: dict[str, Any]) -> dict[str, Any]:
        done = subprocess.run(
            [sys.executable, str(SERVER)],
            input=json.dumps(request) + "\n",
            capture_output=True,
            text=True,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
            check=True,
        )
        return json.loads(done.stdout.splitlines()[0])

    def test_tools_list_offers_workflows_control(self) -> None:
        reply = self._ask({"method": "tools/list", "id": 1})
        names = [tool["name"] for tool in reply["result"]["tools"]]
        self.assertIn("workflows_control", names)

    def test_a_bad_action_is_a_structured_error(self) -> None:
        reply = self._ask({
            "method": "tools/call",
            "id": 2,
            "params": {
                "name": "workflows_control",
                "arguments": {"action": "restart", "run_id": "none"},
            },
        })
        result = reply["result"]
        self.assertTrue(result["isError"])
        self.assertIsInstance(result["structuredContent"], dict)
        self.assertEqual(result["structuredContent"]["error"], "bad action")

    def test_resume_of_an_unknown_run_is_a_structured_error(self) -> None:
        workdir = tempfile.TemporaryDirectory()
        self.addCleanup(workdir.cleanup)
        reply = self._ask({
            "method": "tools/call",
            "id": 3,
            "params": {
                "name": "workflows_control",
                "arguments": {
                    "action": "resume",
                    "run_id": "does-not-exist",
                    "workdir": workdir.name,
                },
            },
        })
        result = reply["result"]
        self.assertTrue(result["isError"])
        self.assertIsInstance(result["structuredContent"], dict)
        self.assertIn("unknown workflow run", result["structuredContent"]["error"])


if __name__ == "__main__":
    unittest.main()
