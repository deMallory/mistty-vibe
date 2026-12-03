"""Rows for the runner core and the subprocess child port.

The fake child port rows drive full runs in-process; the subprocess rows run
a stub mistty3 (a Python script started through sys.executable) so the
constructed command line, the export.json read and the SIGTERM interrupt are
exercised without a real mistty3 (the worker sandbox blocks the mistty3 home; the
live check belongs to search_orchestrator). The proof log the issue asks for
is written by the last row into tmp/demo-1205-check.log.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-workflows
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
SERVER = PLUGIN / "mcp" / "server.py"
WORKTREE_ROOT = PLUGIN.parents[3]
sys.path.insert(0, str(PLUGIN / "lib"))

from child_subprocess import (  # noqa: E402
    CHILD_ENV_MARKER,
    SubprocessChildPort,
    _reply,
    clamp_policy,
    inside_child,
)
from errors import WorkflowStateError  # noqa: E402
from models import AgentRequest, AgentResult, ChildSnapshot, RunStatus  # noqa: E402
import runner  # noqa: E402
from store import WorkflowStore  # noqa: E402

TWO_CHILDREN = textwrap.dedent(
    """
    meta = {
        "name": "two-children",
        "description": "Two children in parallel, then complete.",
        "phases": [{"title": "Run"}],
    }

    results = parallel([
        {"prompt": "first job", "label": "one"},
        {"prompt": "second job", "label": "two"},
    ])
    complete({"jobs": [r["output"] for r in results]})
    """
)


class FakePort:
    """The WorkflowChildPort seam in-process: scriptable results per prompt."""

    def __init__(
        self,
        *,
        fail_words: tuple[str, ...] = (),
        cost_usd: float = 0.25,
        tokens: int = 100,
    ) -> None:
        self.fail_words = fail_words
        self.cost_usd = cost_usd
        self.tokens = tokens
        self.starts = 0
        self.prompts: list[str] = []
        self.waits: dict[str, int] = {}
        self.interrupted: list[str] = []

    def start(self, request: AgentRequest) -> str:
        self.starts += 1
        self.prompts.append(request.prompt)
        return f"child-{self.starts}"

    def wait(self, session_id: str) -> AgentResult:
        index = int(session_id.removeprefix("child-")) - 1
        prompt = self.prompts[index]
        # A prompt with a fail word fails its FIRST wait only: a retried
        # child settles, a retry-less run fails.
        self.waits[prompt] = self.waits.get(prompt, 0) + 1
        success = self.waits[prompt] > 1 or not any(
            word in prompt for word in self.fail_words
        )
        return AgentResult(
            agent_id=session_id,
            success=success,
            output=f"done: {prompt}",
            prompt_tokens=self.tokens,
            completion_tokens=self.tokens // 2,
            cost_usd=self.cost_usd,
            duration_ms=5,
            child_session_id=session_id,
        )

    def follow_up(self, session_id: str, prompt: str) -> AgentResult:
        return self.wait(session_id)

    def lookup(
        self, session_id: str, request: AgentRequest | None = None
    ) -> ChildSnapshot:
        return ChildSnapshot(session_id=session_id, finished=False)

    def apply(self, session_id: str) -> dict:
        raise WorkflowStateError("apply_worktree was removed")

    def interrupt(self, session_id: str) -> None:
        self.interrupted.append(session_id)


class Run(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = WorkflowStore(Path(self.tmp.name))
        self._saved = {
            name: os.environ.get(name) for name in ("VIBE_HOME", "PLUGIN_DATA")
        }
        self.addCleanup(self._restore)

    def _restore(self) -> None:
        for name, value in self._saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value

    def test_two_children_run_to_the_end(self) -> None:
        port = FakePort()
        report = runner.start_run(self.store, TWO_CHILDREN, child_port=port)
        self.assertEqual(report.status, RunStatus.COMPLETED)
        self.assertEqual(report.result["jobs"], ["done: first job", "done: second job"])
        self.assertEqual(port.starts, 2)
        self.assertEqual(report.agents_admitted, 2)
        self.assertEqual(report.total_prompt_tokens, 200)
        self.assertEqual(report.total_completion_tokens, 100)
        self.assertEqual(report.total_cost_usd, 0.5)
        meta = self.store.load(report.run_id)
        self.assertEqual(meta.status, RunStatus.COMPLETED)
        journal = (self.store.journal_path(report.run_id)).read_text()
        self.assertIn('"op":"parallel"', journal)
        self.assertIn('"action":"admit"', journal)

    def test_retry_reruns_a_failed_child(self) -> None:
        script = textwrap.dedent(
            """
            meta = {"name": "retry-run", "description": "Retry once."}

            results = parallel([
                {"prompt": "fail then done", "retry": 1},
            ])
            complete(results[0]["output"])
            """
        )
        port = FakePort(fail_words=("fail",))
        report = runner.start_run(self.store, script, child_port=port)
        self.assertEqual(report.status, RunStatus.COMPLETED)
        self.assertEqual(report.result, "done: fail then done")
        self.assertEqual(report.nb_retry_attempts, 1)
        self.assertEqual(port.starts, 2)

    def test_budget_signal_fails_the_report(self) -> None:
        report = runner.start_run(
            self.store, TWO_CHILDREN, child_port=FakePort(), agent_budget=1
        )
        self.assertEqual(report.status, RunStatus.BUDGET_LIMITED)
        self.assertEqual(report.error_kind, "budget")

    def test_apply_worktree_is_a_loud_script_error(self) -> None:
        script = textwrap.dedent(
            """
            meta = {"name": "apply", "description": "Calls the removed binding."}

            apply_worktree("child-1")
            """
        )
        report = runner.start_run(self.store, script, child_port=FakePort())
        self.assertEqual(report.status, RunStatus.FAILED)
        self.assertIn("apply_worktree was removed", report.error or "")

    def test_telemetry_is_journaled_without_sending(self) -> None:
        script = textwrap.dedent(
            """
            meta = {"name": "tele", "description": "One event."}

            telemetry("workflow.test", {"n": 1})
            complete("ok")
            """
        )
        report = runner.start_run(self.store, script, child_port=FakePort())
        self.assertEqual(report.status, RunStatus.COMPLETED)
        journal = (self.store.journal_path(report.run_id)).read_text()
        self.assertIn('"op":"telemetry"', journal)
        self.assertIn("workflow.test", journal)


class Clamp(unittest.TestCase):
    def test_default_is_accept_edits(self) -> None:
        self.assertEqual(clamp_policy(None), "accept-edits")

    def test_accept_edits_and_ask_pass_through(self) -> None:
        self.assertEqual(clamp_policy("accept-edits"), "accept-edits")
        self.assertEqual(clamp_policy("ask"), "ask")

    def test_auto_approve_and_smart_approve_are_refused(self) -> None:
        for policy in ("auto-approve", "smart-approve"):
            with self.assertRaises(WorkflowStateError):
                clamp_policy(policy)

    def test_unknown_policies_fail_closed(self) -> None:
        with self.assertRaises(WorkflowStateError):
            clamp_policy("custom")


class StubMistty3:
    """A fake mistty3: writes export.json, prints a JSON answer, honors flags."""

    SOURCE = textwrap.dedent(
        """
        import json, os, signal, sys, time
        from pathlib import Path

        args = sys.argv[1:]
        out_dir = Path(args[args.index("--output-dir") + 1])
        prompt = args[args.index("-p") + 1] if "-p" in args else ""
        workdir = args[args.index("--workdir") + 1]
        approval = args[args.index("--approval-policy") + 1]
        os.chdir(workdir)

        def terminate(signum, frame):
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / "export.json").write_text(json.dumps({
                "outcome": "terminated", "session_id": "stub-session",
                "usage": {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0},
                "cost_usd": 0.0,
            }))
            sys.exit(3)

        signal.signal(signal.SIGTERM, terminate)
        # The probe is written AFTER the handler is armed: a probe line
        # proves the stub can already land `terminated` on SIGTERM.
        probe = out_dir.parent.parent / "stub-probe.log"
        with probe.open("a") as handle:
            handle.write(json.dumps(sys.argv[1:]) + "\\n")
        marker = out_dir.parent.parent / "stub-env.log"
        with marker.open("a") as handle:
            handle.write(os.environ.get("MISTTY_WORKFLOW_CHILD", "") + "\\n")
        if "slow" in prompt:
            time.sleep(60)
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "export.json").write_text(json.dumps({
            "outcome": "finished", "session_id": "stub-session",
            "usage": {"input_tokens": 30, "output_tokens": 10, "total_tokens": 40},
            "cost_usd": 0.01,
        }))
        print(json.dumps({"answer": "stubbed: " + prompt, "approval": approval}))
        """
    )

    @classmethod
    def command(cls, tmp: Path) -> list[str]:
        path = tmp / "stub_mistty3.py"
        path.write_text(cls.SOURCE, encoding="utf-8")
        return [sys.executable, str(path)]


class SubprocessPort(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.children = self.root / "children"
        self.workdir = self.root / "workdir"
        self.workdir.mkdir()

    def port(self) -> SubprocessChildPort:
        return SubprocessChildPort(
            children_root=self.children,
            workdir=self.workdir,
            command=StubMistty3.command(self.root),
        )

    def _wait_for_probe(self, lines: int = 1) -> None:
        """Block until the stub wrote its probe: the child is then live."""
        probe = self.root / "stub-probe.log"
        deadline = time.monotonic() + 10
        while not probe.is_file() or len(probe.read_text().splitlines()) < lines:
            if time.monotonic() > deadline:
                self.fail("the stub never wrote its probe")
            time.sleep(0.01)

    def test_command_line_carries_the_explicit_policy_and_caps(self) -> None:
        port = self.port()
        handle = port.start(
            AgentRequest(
                invocation_id="inv-1",
                prompt="do it",
                agent_type="mistty-agents:worker",
                max_turns=4,
                max_output_tokens=500,
            )
        )
        port.wait(handle)
        argv = json.loads((self.root / "stub-probe.log").read_text())
        self.assertIn("accept-edits", argv)
        self.assertIn("--approval-policy", argv)
        self.assertIn("--workdir", argv)
        self.assertIn("--output", argv)
        self.assertIn("json", argv)
        self.assertIn(
            ["--agent", "mistty-agents:worker"],
            [argv[i : i + 2] for i in range(len(argv) - 1)],
        )
        self.assertIn("--max-turns", argv)
        self.assertIn("4", argv)
        self.assertIn("--max-tokens", argv)
        self.assertIn("500", argv)

    def test_child_env_carries_the_nesting_marker(self) -> None:
        port = self.port()
        saved = os.environ.get(CHILD_ENV_MARKER)
        self.addCleanup(self._restore_marker, saved)
        os.environ.pop(CHILD_ENV_MARKER, None)
        self.assertFalse(inside_child())
        handle = port.start(AgentRequest(invocation_id="inv-2", prompt="hi"))
        # The stub records the marker it inherited from the child env.
        marker = self.root / "stub-env.log"
        deadline = time.monotonic() + 10
        while not marker.is_file():
            if time.monotonic() > deadline:
                self.fail("the stub never wrote its env probe")
            time.sleep(0.01)
        self.assertEqual(marker.read_text().strip(), "1")
        result = port.wait(handle)
        self.assertTrue(result.success)
        self.assertEqual(result.output, "stubbed: hi")
        self.assertEqual(result.prompt_tokens, 30)
        self.assertEqual(result.completion_tokens, 10)
        self.assertEqual(result.cost_usd, 0.01)

    def _restore_marker(self, saved: str | None) -> None:
        if saved is None:
            os.environ.pop(CHILD_ENV_MARKER, None)
        else:
            os.environ[CHILD_ENV_MARKER] = saved

    def test_wait_reads_export_and_reply(self) -> None:
        port = self.port()
        handle = port.start(AgentRequest(invocation_id="inv-3", prompt="job"))
        result = port.wait(handle)
        self.assertTrue(result.success)
        self.assertEqual(result.child_session_id, handle)
        export = self.children / "inv-3" / "export.json"
        self.assertTrue(export.is_file())
        self.assertGreater(result.duration_ms, 0)

    def test_interrupt_sends_sigterm_and_lands_cancelled(self) -> None:
        port = self.port()
        handle = port.start(AgentRequest(invocation_id="inv-4", prompt="slow job"))
        # The probe line proves the stub armed its SIGTERM handler already.
        self._wait_for_probe()
        port.interrupt(handle)
        result = port.wait(handle)
        self.assertTrue(result.cancelled)
        self.assertFalse(result.success)

    def test_interrupt_during_wait_signals_the_live_child(self) -> None:
        port = self.port()
        handle = port.start(AgentRequest(invocation_id="inv-6", prompt="slow job"))
        outcome: dict[str, AgentResult] = {}

        def blocking_wait() -> None:
            outcome["result"] = port.wait(handle)

        waiter = threading.Thread(target=blocking_wait)
        waiter.start()
        self._wait_for_probe()
        # wait() is blocked in communicate(); the child must still be reachable,
        # or a stop arrives at nothing and the run hangs on its own child.
        port.interrupt(handle)
        waiter.join(timeout=10)
        self.assertFalse(waiter.is_alive())
        result = outcome["result"]
        self.assertTrue(result.cancelled)
        self.assertFalse(result.success)
        # The interrupted child settles like any waited-on one: a follow-up
        # still finds its finished run.
        follow = port.follow_up(handle, "restate")
        self.assertTrue(follow.success)

    def test_reply_of_an_entries_array_is_the_last_assistant_message(self) -> None:
        # A real `--output json` array: reasoning entries come first and hold
        # `text` too; only the last assistant message, its content parts
        # joined, is the reply.
        entries = json.dumps([
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "text", "text": "an earlier answer"}],
            },
            {"type": "reasoning", "text": "thinking hard"},
            {
                "type": "message",
                "role": "assistant",
                "content": [
                    {"type": "text", "text": "first"},
                    {"type": "tool_use", "name": "grep"},
                    {"type": "text", "text": "second"},
                ],
            },
        ])
        self.assertEqual(_reply(entries), "first\nsecond")
        self.assertEqual(_reply('{"answer": "plain object"}'), "plain object")
        self.assertEqual(_reply("not json"), "not json")
        self.assertEqual(_reply(""), "")
        self.assertEqual(_reply('[{"type": "reasoning", "text": "only thinking"}]'), "")

    def test_follow_up_resumes_the_real_session_id(self) -> None:
        port = self.port()
        handle = port.start(AgentRequest(invocation_id="inv-5", prompt="job"))
        port.wait(handle)
        result = port.follow_up(handle, "restate")
        self.assertTrue(result.success)
        argv = (self.root / "stub-probe.log").read_text().splitlines()
        self.assertIn("--resume", argv[-1])
        self.assertIn("stub-session", argv[-1])


class ServerGuard(unittest.TestCase):
    """workflows_start refuses inside a child, over real MCP stdio."""

    def test_start_refuses_under_the_child_marker(self) -> None:
        script = json.dumps({
            "jsonrpc": "2.0",
            "method": "tools/call",
            "id": 1,
            "params": {
                "name": "workflows_start",
                "arguments": {"source": TWO_CHILDREN, "workdir": "/tmp"},
            },
        })
        env = {
            **os.environ,
            "MISTTY_WORKFLOW_CHILD": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        done = subprocess.run(
            [sys.executable, str(SERVER)],
            input=script + "\n",
            capture_output=True,
            text=True,
            env=env,
            check=True,
        )
        reply = json.loads(done.stdout.splitlines()[0])
        self.assertTrue(reply["result"]["isError"])
        self.assertIn("nesting", reply["result"]["structuredContent"]["error"])
        self.assertIsInstance(reply["result"]["structuredContent"], dict)


class ProofLog(unittest.TestCase):
    """The in-repo proof the issue asks for, logged to tmp/demo-1205-check.log."""

    def test_proof_lines_are_recorded(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        workdir = root / "workdir"
        workdir.mkdir()
        port = SubprocessChildPort(
            children_root=root / "children",
            workdir=workdir,
            command=StubMistty3.command(root),
        )
        port.start(AgentRequest(invocation_id="proof", prompt="job"))
        port.wait("proof")
        argv = json.loads((root / "stub-probe.log").read_text())
        log = WORKTREE_ROOT / "tmp" / "demo-1205-check.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(
            " in-repo proof (the live accept-edits check belongs to"
            " search_orchestrator)\n"
            f"constructed child command line: {argv}\n"
            "policy: --approval-policy accept-edits passed explicitly, port"
            " clamp refuses auto-approve/smart-approve, default accept-edits\n"
            "marker: MISTTY_WORKFLOW_CHILD=1 in the child env;"
            " workflows_start refuses under it (server-side env check)\n"
            "note: whether the marker reaches a child's own MCP server env is"
            " the live question; the MCP allowlist does not pass custom vars\n",
            encoding="utf-8",
        )
        self.assertIn("--approval-policy", argv)


if __name__ == "__main__":
    unittest.main()
