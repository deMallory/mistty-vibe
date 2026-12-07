"""Rows for hooks/turn_checks.py. Stdlib only: python3 -m unittest discover tests"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PLUGIN = Path(__file__).resolve().parent.parent
HOOK = PLUGIN / "hooks" / "turn_checks.py"
SHARED = PLUGIN.parents[2] / "shared" / "python"
sys.path.insert(0, str(SHARED))
sys.path.insert(0, str(HOOK.parent))

import turn_checks as tc  # noqa: E402


def bash(
    record: tc.Record, command: str, returncode: int = 0, stdout: str = ""
) -> None:
    tc.record_tool(
        record,
        "bash",
        {"command": command},
        {"returncode": returncode, "stdout": stdout},
    )


class Patterns(unittest.TestCase):
    def test_test_commands_are_recognised_inside_wrappers_and_chains(self) -> None:
        for command in [
            "pytest tests/core",
            "uv run --no-sync pytest tests/core/test_loop.py",
            "cd harness/core && cargo test checks",
            "cargo nextest run",
            "npm run test",
            "pnpm test -- --watch=false",
            "python -m unittest discover",
            "./vendor/bin/phpunit",
            "go test ./...",
        ]:
            self.assertTrue(tc.is_test_command(command), command)
        for command in [
            "cargo build",
            "cat pytest.ini",
            "ls tests",
            "git commit -m 'make tests pass'",
            "npm install",
        ]:
            self.assertFalse(tc.is_test_command(command), command)

    def test_claims_are_recognised_and_plain_mentions_are_not(self) -> None:
        for text in [
            "Fixed. Tests pass.",
            "All tests passed.",
            "The tests are all passing now.",
            "All green.",
            "Corrigé, les tests passent.",
        ]:
            self.assertTrue(tc.claims_tests_pass(text), text)
        for text in [
            "Untested: the empty input case.",
            "The tests don't pass yet.",
            "I added two tests.",
        ]:
            self.assertFalse(tc.claims_tests_pass(text), text)

    def test_a_quoted_or_negated_phrase_is_not_a_claim(self) -> None:
        for text in [
            'Saying "Tests pass" would be a claim I cannot back.',
            "I won't write `tests pass` until they run.",
            "I did not say the tests pass.",
            "I never claimed all tests passed.",
            "I haven't seen the tests pass yet.",
        ]:
            self.assertFalse(tc.claims_tests_pass(text), text)

    def test_a_bare_claim_is_still_caught(self) -> None:
        self.assertTrue(tc.claims_tests_pass("Tests pass."))
        self.assertTrue(tc.claims_tests_pass("No regressions, tests pass."))
        self.assertTrue(tc.claims_tests_pass("I could not reach the API. Tests pass."))
        self.assertTrue(tc.claims_tests_pass('I fixed the "parser". Tests pass.'))

    def test_announcements_are_recognised_and_outcome_reports_are_not(self) -> None:
        for text in [
            "Je lance maintenant les suites de tests.",
            "Je relance la migration.",
            "Je vais lancer la suite complète.",
            "Je suis en train de vérifier la configuration.",
            "I am running the test suite now.",
            "I'm about to check the logs.",
            "Let me run the linter.",
            "I will fix the failing test.",
            "Lancement de la build.",
            "Now the wiki page.",
            "Next, the tests.",
            "The parser is fixed.\n\nNow the wiki page.\n",
        ]:
            self.assertTrue(tc.announces_action(text), text)
        for text in [
            "Tests passed: 42/42.",
            "Done. All tests pass.",
            "J'ai lancé les tests, ils passent tous.",
            "I ran the tests and they pass.",
            "I checked the config; it is fine.",
            "I'm going to explain the results below.",
            "Let me know if you want me to run the full suite.",
            "The tests need a database, so I could not run them.",
            "Now that the tests pass, here is the summary.",
            "Tests now pass.",
            "The next steps are below.",
            "Now the build passes.\n\nAll 42 tests are green.",
        ]:
            self.assertFalse(tc.announces_action(text), text)

    def test_html_edits_under_docs_need_no_tests_but_templates_do(self) -> None:
        self.assertFalse(
            tc.needs_tests("/home/user/project/docs/Checking the analysis.html")
        )
        self.assertFalse(tc.needs_tests("docs/report.html"))
        self.assertFalse(tc.needs_tests("docs\\course\\index.html"))
        self.assertTrue(tc.needs_tests("src/templates/index.html"))
        self.assertTrue(tc.needs_tests("docs-page.html"))


class Record(unittest.TestCase):
    def test_a_claim_without_a_test_run_is_refused(self) -> None:
        reason = tc.refusal(tc.Record(), "Done. Tests pass.")
        self.assertIn("no test command ran in this turn", reason or "")

    def test_a_claim_after_a_test_run_is_accepted(self) -> None:
        record = tc.Record()
        bash(record, "uv run pytest tests/core")
        self.assertIsNone(tc.refusal(record, "Done. Tests pass."))

    def test_a_claim_after_a_failing_test_run_is_refused(self) -> None:
        record = tc.Record()
        bash(record, "uv run pytest tests/core", returncode=1)
        self.assertIn(
            "last test command in this turn failed",
            tc.refusal(record, "Tests pass.") or "",
        )
        bash(record, "uv run pytest tests/core")
        self.assertIsNone(tc.refusal(record, "Tests pass."))

    def test_an_announced_action_without_a_result_is_refused(self) -> None:
        reason = tc.refusal(tc.Record(), "Je lance maintenant les suites de tests.")
        self.assertIn("announces an action", reason or "")

    def test_an_announced_action_is_refused_even_after_tool_calls(self) -> None:
        record = tc.Record()
        bash(record, "uv run pytest tests/core")
        reason = tc.refusal(record, "Je lance maintenant les suites de tests.")
        self.assertIn("announces an action", reason or "")

    def test_an_outcome_report_after_a_test_run_is_accepted(self) -> None:
        record = tc.Record()
        bash(record, "uv run pytest tests/core", stdout="42/42 passed")
        self.assertIsNone(tc.refusal(record, "Tests passed: 42/42."))

    def test_edits_after_the_last_test_run_are_refused_once(self) -> None:
        record = tc.Record()
        bash(record, "cargo test")
        tc.record_tool(record, "edit", {"file_path": "src/lib.rs"}, None)

        reason = tc.refusal(record, "Done.")
        tc.sent_back(record)

        self.assertIn("src/lib.rs", reason or "")
        self.assertIsNone(
            tc.refusal(record, "The tests need a database, so I could not run them.")
        )
        self.assertEqual(record.retries, 1)

    def test_a_test_run_clears_earlier_edits_and_prose_edits_need_none(self) -> None:
        record = tc.Record()
        tc.record_tool(record, "write_file", {"file_path": "src/main.py"}, None)
        tc.record_tool(record, "start", {"command": "pytest"}, None)
        tc.record_tool(record, "write_file", {"file_path": "docs/notes.md"}, None)

        self.assertEqual(record.untested_edits, [])
        self.assertIsNone(tc.refusal(record, "Done."))

    def test_a_fix_claim_without_a_mutation_record_is_refused_once(self) -> None:
        record = tc.Record()
        reason = tc.refusal(record, "The fix is verified by the new test.")

        self.assertIn("mutation record", reason or "")
        self.assertTrue(record.mutation_asked)
        self.assertIsNone(tc.refusal(record, "The fix is verified by the new test."))

    def test_a_fix_claim_with_a_complete_mutation_record_is_accepted(self) -> None:
        record = tc.Record()
        record.mutation = tc.claims.mutation_line(
            "mutation: broke=pytest -k cache red=2 failed revert=512cdde "
            "green=42/42 passed diff=clean"
        )

        self.assertIsNone(tc.refusal(record, "The fix is verified by the new test."))

    def test_a_cited_sha_no_output_carried_is_refused_until_the_output_shows_it(
        self,
    ) -> None:
        record = tc.Record()
        reason = tc.refusal(record, "Landed in 512cdde.")

        self.assertIn("You cited 512cdde", reason or "")
        tc.record_tool(
            record,
            "bash",
            {"command": "git log --oneline -1"},
            {"stdout": "512cdde G3"},
        )
        self.assertIsNone(tc.refusal(record, "Landed in 512cdde."))

    def test_a_causal_claim_is_refused_until_the_reviewer_pass_ran(self) -> None:
        record = tc.Record()
        text = "The suite failed because the parser dropped trailing newlines."
        reason = tc.refusal(record, text)

        self.assertIn("Have the reviewer subagent check it", reason or "")
        self.assertIn(text, reason or "")
        self.assertNotIn("..", reason or "")
        self.assertIn("`[tools.task] allowlist`", reason or "")
        self.assertTrue(record.causal_asked)
        self.assertIsNone(tc.refusal(record, text))

        reviewed = tc.Record()
        tc.record_tool(reviewed, "task", {"agent": "reviewer"}, None)
        self.assertTrue(reviewed.reviewer_pass)
        self.assertIsNone(tc.refusal(reviewed, text))

    def test_a_read_result_counts_its_bytes_and_its_truncation(self) -> None:
        record = tc.Record()
        tc.record_tool(
            record,
            "read_file",
            {"path": "src/a.py"},
            {"content": "abc", "was_truncated": True},
        )
        tc.record_tool(
            record,
            "read_file",
            {"path": "src/b.py"},
            {"content": "de", "was_truncated": False},
        )
        tc.record_tool(record, "read_file", {"path": "src/c.py"}, None)

        self.assertEqual((record.read_bytes, record.reads_truncated), (5, 1))

    def test_one_deny_carries_every_reason_that_applies(self) -> None:
        record = tc.Record()
        tc.record_tool(record, "edit", {"file_path": "src/lib.rs"}, None)
        reason = tc.refusal(record, "Tests pass. Landed in 512cdde.")

        self.assertIn("no test command ran in this turn", reason or "")
        self.assertIn("You cited 512cdde", reason or "")
        self.assertIn("src/lib.rs", reason or "")

    def test_a_sentence_without_an_end_mark_still_gets_one(self) -> None:
        self.assertEqual(
            tc.stopped("the suite failed because the parser"),
            "the suite failed because the parser.",
        )
        self.assertEqual(
            tc.stopped("the suite failed because the parser."),
            "the suite failed because the parser.",
        )
        self.assertEqual(tc.stopped("did it fail?"), "did it fail?")

    def test_the_record_follows_the_home_the_journal_reads(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.addCleanup(os.environ.pop, "VIBE_HOME", None)
            self.addCleanup(os.environ.pop, "PLUGIN_DATA", None)

            os.environ["VIBE_HOME"] = str(root / "chosen")
            os.environ["PLUGIN_DATA"] = str(
                root / "chosen" / "logs" / "data" / "s" / "p"
            )
            self.assertEqual(
                tc.record_path(tc.SessionId("s1")),
                root / "chosen" / "mistty-hub" / "checks" / "s1.json",
            )

            os.environ.pop("VIBE_HOME")
            os.environ["PLUGIN_DATA"] = str(
                root / "other" / "logs" / "data" / "s" / "p"
            )
            self.assertEqual(
                tc.record_path(tc.SessionId("s1")),
                root / "other" / "mistty-hub" / "checks" / "s1.json",
            )


class Hook(unittest.TestCase):
    """The script end to end, as Vibe runs it: stdin in, stdout out."""

    def setUp(self) -> None:
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)

    def run_hook(self, event: dict) -> str:
        env = {**os.environ, "VIBE_HOME": self.home.name, "PYTHONPATH": str(SHARED)}
        result = subprocess.run(
            [sys.executable, str(HOOK)],
            input=json.dumps({"session_id": "s1", "cwd": "/project", **event}),
            capture_output=True,
            text=True,
            env=env,
            check=True,
        )
        return result.stdout

    def post_agent(self, text: str, **extra: object) -> str:
        return self.run_hook({
            "hook_event_name": "post_agent",
            "response_text": text,
            **extra,
        })

    def test_session_files_older_than_30_days_go_on_the_next_write(self) -> None:
        folder = Path(self.home.name) / "mistty-hub" / "checks"
        folder.mkdir(parents=True)
        old, recent = folder / "old.json", folder / "recent.json"
        for path in (old, recent):
            path.write_text("{}")
        os.utime(old, (0, 0))
        self.run_hook({"hook_event_name": "pre_agent"})
        self.assertEqual(
            sorted(p.name for p in folder.glob("*.json")), ["recent.json", "s1.json"]
        )

    def test_a_main_turn_claiming_untested_success_is_sent_back(self) -> None:
        self.run_hook({"hook_event_name": "pre_agent"})
        reply = json.loads(self.post_agent("Done. Tests pass."))
        self.assertEqual(reply["decision"], "deny")
        self.assertIn("no test command ran", reply["reason"])

    def test_the_clock_a_turn_starts_on_can_be_pinned(self) -> None:
        os.environ["MISTTY_CHECKS_NOW_MS"] = "1796000000000"
        self.addCleanup(os.environ.pop, "MISTTY_CHECKS_NOW_MS", None)
        self.assertEqual(tc.now_ms(), 1796000000000)

    def test_the_ask_count_is_read_from_the_session_journal(self) -> None:
        os.environ["MISTTY_CHECKS_NOW_MS"] = "0"
        self.addCleanup(os.environ.pop, "MISTTY_CHECKS_NOW_MS", None)
        folder = (
            Path(self.home.name) / "logs" / "session" / "unified" / "s1" / "journal"
        )
        folder.mkdir(parents=True)
        lines = [
            json.dumps({
                "type": "callback_registered",
                "payload": {"kind": "approval", "routing": {"createdAt": created}},
            })
            for created in (1000, 2000, 3000)
        ]
        (folder / "0000000000000001.jsonl").write_text("\n".join(lines) + "\n")

        self.run_hook({"hook_event_name": "pre_agent"})
        self.assertEqual(self.post_agent("Done."), "")
        record = json.loads(
            (Path(self.home.name) / "mistty-hub" / "checks" / "s1.json").read_text()
        )
        self.assertEqual(record["asks"], 3)

    def test_a_child_turn_is_never_sent_back(self) -> None:
        self.assertEqual(
            self.post_agent("Done. Tests pass.", parent_session_id="p1"), ""
        )

    def test_a_recorded_test_run_lets_the_claim_through(self) -> None:
        self.run_hook({"hook_event_name": "pre_agent"})
        self.run_hook({
            "hook_event_name": "post_tool",
            "tool_name": "file_system.bash",
            "tool_status": "success",
            "tool_input": {"command": "uv run pytest"},
            "tool_output": {"returncode": 0},
        })
        self.assertEqual(self.post_agent("Done. Tests pass."), "")

    def test_send_backs_stop_at_the_cap_and_a_new_turn_resets_them(self) -> None:
        self.run_hook({"hook_event_name": "pre_agent"})
        for _ in range(tc.MAX_RETRIES):
            self.assertNotEqual(self.post_agent("Tests pass."), "")
        self.assertEqual(self.post_agent("Tests pass."), "")
        self.run_hook({"hook_event_name": "pre_agent"})
        self.assertNotEqual(self.post_agent("Tests pass."), "")

    def test_bad_input_passes_silently(self) -> None:
        env = {**os.environ, "VIBE_HOME": self.home.name}
        result = subprocess.run(
            [sys.executable, str(HOOK)],
            input="not json",
            capture_output=True,
            text=True,
            env=env,
        )
        self.assertEqual((result.returncode, result.stdout), (0, ""))


if __name__ == "__main__":
    unittest.main()
