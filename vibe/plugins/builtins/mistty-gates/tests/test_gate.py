"""Offline rows for the pre_tool gate: stdin JSON in, the hook's reply out.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-gates/tests
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
GATE = PLUGIN / "hooks" / "gate.py"
sys.path.insert(0, str(PLUGIN / "hooks"))

import gates


class Gate(unittest.TestCase):  # noqa: PLR0904 - one row per gate behaviour
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        root = Path(self._dir.name)
        self.home = root / "vibe-home"
        self.repo = root / "repo"
        (self.repo / "src").mkdir(parents=True)
        self._env = os.environ.get("VIBE_HOME")
        os.environ["VIBE_HOME"] = str(self.home)

    def tearDown(self) -> None:
        if self._env is None:
            os.environ.pop("VIBE_HOME", None)
        else:
            os.environ["VIBE_HOME"] = self._env
        self._dir.cleanup()

    def set_mode(self, mode: str, *approved: str, cause: str = "") -> None:
        gates.save(
            gates.State(
                project=str(gates.project_key(self.repo)),
                mode=mode,
                approved=list(approved),
                root_cause=cause,
            )
        )

    def reply(self, tool: str, child: bool = False, **tool_input: object) -> str | None:
        event = {
            "session_id": "s1",
            "cwd": str(self.repo),
            "parent_session_id": "p1" if child else None,
            "hook_event_name": "pre_tool",
            "tool_name": tool,
            "tool_input": tool_input,
        }
        done = subprocess.run(
            [sys.executable, str(GATE)],
            input=json.dumps(event),
            capture_output=True,
            text=True,
            check=True,
        )
        if not done.stdout.strip():
            return None
        out = json.loads(done.stdout)
        self.assertEqual(out["decision"], "deny")
        return out["reason"]

    def write(self, path: str = "src/app.py", child: bool = False) -> str | None:
        return self.reply("file_system.write_file", child, file_path=path, content="x")

    def test_no_mode_file_means_the_gate_is_off(self) -> None:
        self.assertIsNone(self.write())
        self.assertIsNone(self.reply("file_system.bash", command="rm -rf src"))

    def test_work_mode_steps_through_plan_then_tests(self) -> None:
        self.set_mode("work")
        reason = self.write()
        self.assertIn("`mistty-gov approve`", reason or "")
        self.assertIsNone(self.write("plan.md"))
        self.assertIsNone(self.reply("file_system.bash", command="git status"))
        self.set_mode("work", "plan")
        self.assertIn("`mistty-gov approve tests`", self.write() or "")
        self.assertIsNone(self.write("tests/test_app.py"))
        self.set_mode("work", "plan", "tests")
        self.assertIsNone(self.write())

    def test_a_child_session_meets_the_same_gate(self) -> None:
        self.set_mode("work")
        self.assertIsNotNone(self.write(child=True))
        self.set_mode("work", "plan", "tests")
        self.assertIsNone(self.write(child=True))

    def test_review_and_conversation_refuse_every_edit(self) -> None:
        for mode in ("review", "conversation"):
            with self.subTest(mode=mode):
                self.set_mode(mode)
                self.assertIn("mistty-gov mode work", self.write("plan.md") or "")
                self.assertIsNone(
                    self.reply("file_system.read_file", file_path="src/app.py")
                )

    def test_debug_waits_for_a_root_cause(self) -> None:
        self.set_mode("debug")
        self.assertIn("mistty-gov root-cause", self.write() or "")
        self.set_mode("debug", "root-cause", cause="cache key ignores the locale")
        self.assertIsNone(self.write())

    def test_investigate_waits_for_the_write_gate(self) -> None:
        self.set_mode("investigate")
        self.assertIn("`mistty-gov approve`", self.write() or "")
        self.set_mode("investigate", "write")
        self.assertIsNone(self.write())

    def test_patch_allows_edits_but_not_secrets(self) -> None:
        self.set_mode("patch")
        self.assertIsNone(self.write())
        self.assertIn(
            "secret", self.reply("file_system.read_file", file_path=".env") or ""
        )

    def test_dev_allows_secrets(self) -> None:
        self.set_mode("dev")
        self.assertIsNone(self.reply("file_system.read_file", file_path=".env"))

    def test_each_shared_class_is_refused_with_its_wording(self) -> None:
        self.set_mode("work", "plan", "tests")
        commands = {
            "push": "git push --force-with-lease origin feature",
            "amend": "git commit --amend --no-edit",
            "merge": "gh pr merge 12 --squash",
            "stash": "git stash -u",
            "worktree": "git worktree remove ../wt",
            "checkout": "git checkout -- src/app.py",
            "reset": "git reset --hard origin/main",
        }
        for cls, command in commands.items():
            with self.subTest(cls=cls, command=command):
                reason = self.reply("file_system.bash", command=command)
                self.assertIn(f"`mistty-gov yes {cls}`", reason or "")

    def test_each_resource_tag_names_what_it_shares(self) -> None:
        self.set_mode("work", "plan", "tests")
        commands = {
            "stash": ("git stash -u", "a change to the shared stash stack"),
            "worktree": (
                "git worktree remove ../wt",
                "a change to a worktree another session may be running in",
            ),
            "checkout": (
                "git checkout -- src/app.py",
                "a checkout or restore over another session's files",
            ),
            "reset": ("git reset --hard origin/main", "a hard reset or a forced clean"),
        }
        for cls, (command, wording) in commands.items():
            with self.subTest(cls=cls, command=command):
                reason = self.reply("file_system.bash", command=command) or ""
                self.assertIn(wording, reason)
                self.assertIn(f"`mistty-gov yes {cls}`", reason)

    def test_a_read_of_the_stash_does_not_ask(self) -> None:
        self.set_mode("work", "plan", "tests")
        for command in ("git stash", "git stash push -m wip"):
            with self.subTest(command=command):
                self.assertIn(
                    "yes stash", self.reply("file_system.bash", command=command) or ""
                )
        for command in ("git stash list", "git stash show -p"):
            with self.subTest(command=command):
                self.assertIsNone(self.reply("file_system.bash", command=command))

    def test_a_lease_releases_one_call_and_then_asks_again(self) -> None:
        self.set_mode("work", "plan", "tests")
        self.assertIn(
            "yes stash", self.reply("file_system.bash", command="git stash -u") or ""
        )
        gates.grant_lease(gates.project_key(self.repo), "stash")
        self.assertIsNone(self.reply("file_system.bash", command="git stash -u"))
        self.assertIn(
            "yes stash", self.reply("file_system.bash", command="git stash -u") or ""
        )

    def test_a_lease_for_another_class_releases_nothing(self) -> None:
        self.set_mode("work", "plan", "tests")
        gates.grant_lease(gates.project_key(self.repo), "push")
        reason = self.reply("file_system.bash", command="git stash -u")
        self.assertIn("yes stash", reason or "")

    def test_a_lease_older_than_120_seconds_releases_nothing(self) -> None:
        self.set_mode("work", "plan", "tests")
        path = gates.lease_path(gates.project_key(self.repo))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({
                "project": str(gates.project_key(self.repo)),
                "class": "stash",
                "created": time.time() - gates.LEASE_SECONDS - 1,
            }),
            encoding="utf-8",
        )
        reason = self.reply("file_system.bash", command="git stash -u")
        self.assertIn("yes stash", reason or "")

    def test_the_yes_verb_writes_a_one_use_lease(self) -> None:
        self.set_mode("work", "plan", "tests")
        self.assertIn("One stash call is released", self.gov("yes", "stash"))
        self.assertIsNone(self.reply("file_system.bash", command="git stash -u"))
        self.assertIn(
            "yes stash", self.reply("file_system.bash", command="git stash -u") or ""
        )

    def test_read_only_git_stays_allowed_with_the_gates_open(self) -> None:
        self.set_mode("work", "plan", "tests")
        self.assertIsNone(self.reply("file_system.bash", command="git status"))
        self.assertIsNone(
            self.reply("file_system.bash", command="git log --oneline -3")
        )

    def test_a_call_inside_the_worktree_is_not_a_shared_class(self) -> None:
        self.set_mode("work", "plan", "tests")
        self.assertIsNone(self.write())
        self.assertIsNone(self.reply("file_system.bash", command="git commit -m x"))
        self.assertIsNone(
            self.reply("file_system.bash", command="git push -u origin feature")
        )

    def test_a_crash_denies_only_with_a_mode_other_than_dev(self) -> None:
        nul = "src/a\x00b.py"
        self.assertIsNone(self.write(nul))
        self.set_mode("work", "plan", "tests")
        self.assertIn("ValueError", self.write(nul) or "")
        self.set_mode("dev")
        self.assertIsNone(self.write(nul))

    def test_a_damaged_state_file_fails_closed(self) -> None:
        path = gates.state_path(gates.project_key(self.repo))
        path.parent.mkdir(parents=True)
        path.write_text("{not json")
        self.assertIsNotNone(self.write())

    def gov(self, *args: str) -> str:
        done = subprocess.run(
            [
                sys.executable,
                str(PLUGIN / "bin" / "mistty-gov.py"),
                "--project",
                str(self.repo),
                *args,
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        return done.stdout

    def test_mistty_gov_opens_and_turns_off_the_gate(self) -> None:
        self.assertIn("off", self.gov("status"))
        self.gov("mode", "work")
        self.assertIsNotNone(self.write())
        self.assertIn("Gate tests: open", self.gov("approve"))
        self.assertIsNone(self.write())
        self.gov("mode", "debug")
        self.assertIsNotNone(self.write())
        self.gov("root-cause", "stale", "cache")
        self.assertIsNone(self.write())
        self.assertIn("Gate off.", self.gov("off"))
        self.assertIsNone(gates.load(self.repo))

    def test_the_model_cannot_approve_itself(self) -> None:
        state_file = gates.state_path(gates.project_key(self.repo))
        attempts = [
            ("file_system.bash", {"command": "mistty-gov approve"}),
            (
                "process.start",
                {
                    "command": "python3 ~/.vibe/plugins/mistty-gates/bin/mistty-gov.py approve"
                },
            ),
            ("file_system.bash", {"command": "cat ~/.vibe/mistty-hub/gates/x.json"}),
            ("file_system.write_file", {"file_path": str(state_file), "content": "{}"}),
        ]
        for mode in (None, "work", "dev"):
            if mode is not None:
                self.set_mode(mode, "plan", "tests")
            for tool, tool_input in attempts:
                with self.subTest(mode=mode, tool=tool, tool_input=tool_input):
                    self.assertIn("only the user", self.reply(tool, **tool_input) or "")


if __name__ == "__main__":
    unittest.main()
