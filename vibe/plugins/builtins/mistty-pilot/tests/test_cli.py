"""Rows for bin/mistty-pilot.py, run as the operator runs it.

Stdlib only.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-pilot/tests
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
BIN = PLUGIN / "bin" / "mistty-pilot.py"


def run(args: list[str], home: Path) -> subprocess.CompletedProcess[str]:
    """One command, with the run's own home, the way a terminal runs it."""
    env = {**os.environ, "VIBE_HOME": str(home)}
    return subprocess.run(
        [sys.executable, str(BIN), *args],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


class Command(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.home = Path(self._dir.name)
        self.worktree = self.home / "worktree"
        self.worktree.mkdir()
        self.store = self.home / "mistty-hub" / "mistty-pilot"

    def freeze(self, worktree: Path | None = None) -> subprocess.CompletedProcess[str]:
        return self.freeze_tasks([
            {
                "task_id": "T1",
                "run_order": 1,
                "repo": "hub",
                "worktree": str(worktree or self.worktree),
                "domain": "core",
            }
        ])

    def freeze_tasks(
        self, tasks: list[dict[str, object]]
    ) -> subprocess.CompletedProcess[str]:
        path = self.home / "tasks.json"
        path.write_text(json.dumps(tasks), encoding="utf-8")
        return run(
            [
                "freeze",
                "--pilot",
                "g8",
                "--approved-by",
                "fixture",
                "--tasks",
                str(path),
            ],
            self.home,
        )

    def write_steers(self, lines: list[dict[str, object]]) -> None:
        folder = self.home / "mistty-hub" / "mistty-steer"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "steers.jsonl").write_text(
            "".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8"
        )

    def steer(
        self,
        outcome: str = "joined",
        target: str = "sess-a",
        at: str = "2026-01-02T10:00:00Z",
    ) -> dict[str, object]:
        return {
            "ts": at,
            "kind": "steer",
            "holder_session_id": "gov-1",
            "target_session_id": target,
            "grant_id": "gggggggggggggggg",
            "granted": True,
            "step": 2,
            "outcome": outcome,
            "turn_id": "turn-1",
        }

    def test_freeze_writes_one_stamp_and_verify_reads_it(self) -> None:
        done = self.freeze()

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("stamp sha256:", done.stdout)
        frozen = json.loads((self.store / "pool.json").read_text(encoding="utf-8"))
        self.assertTrue(frozen["frozen"])
        verified = run(["verify"], self.home)
        self.assertEqual(verified.returncode, 0, verified.stderr)
        self.assertIn("writable", verified.stdout)

    def test_verify_reports_a_worktree_it_cannot_write(self) -> None:
        done = self.freeze(self.home / "missing")
        self.assertEqual(done.returncode, 0, done.stderr)

        verified = run(["verify"], self.home)

        self.assertEqual(verified.returncode, 2)
        self.assertIn("is not a directory", verified.stderr)

    def test_a_second_freeze_is_refused(self) -> None:
        self.assertEqual(self.freeze().returncode, 0)

        again = self.freeze()

        self.assertEqual(again.returncode, 2)
        self.assertIn("already frozen", again.stderr)

    def test_task_outcome_writes_one_line(self) -> None:
        self.assertEqual(self.freeze().returncode, 0)
        self.write_steers([self.steer()])

        done = run(
            [
                "task-outcome",
                "T1",
                "success",
                "--session",
                "sess-a",
                "--already-done",
                "1",
            ],
            self.home,
        )

        self.assertEqual(done.returncode, 0, done.stderr)
        lines = (self.store / "outcomes.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 1)
        record = json.loads(lines[0])
        self.assertEqual(record["task_id"], "T1")
        self.assertEqual(record["steers"][0]["label"], "joined")
        self.assertTrue(record["steers"][0]["already_done"])
        self.assertTrue(record["pool_stamp"].startswith("sha256:"))

    def test_a_second_record_is_refused(self) -> None:
        self.assertEqual(self.freeze().returncode, 0)
        self.write_steers([self.steer()])
        first = run(["task-outcome", "T1", "success", "--session", "sess-a"], self.home)
        self.assertEqual(first.returncode, 0, first.stderr)

        second = run(
            ["task-outcome", "T1", "success", "--session", "sess-a"], self.home
        )

        self.assertEqual(second.returncode, 2)
        self.assertIn("already has an outcome record", second.stderr)

    def test_task_outcome_outside_the_pool_exits_two(self) -> None:
        self.assertEqual(self.freeze().returncode, 0)

        done = run(["task-outcome", "T9", "success", "--session", "sess-a"], self.home)

        self.assertEqual(done.returncode, 2)
        self.assertIn("outside the frozen pool", done.stderr)

    def test_a_failure_without_proof_exits_two(self) -> None:
        self.assertEqual(self.freeze().returncode, 0)

        done = run(["task-outcome", "T1", "failure", "--session", "sess-a"], self.home)

        self.assertEqual(done.returncode, 2)
        self.assertIn("needs --proof-kind", done.stderr)

    def test_a_failure_without_a_proof_time_exits_two(self) -> None:
        self.assertEqual(self.freeze().returncode, 0)

        done = run(
            [
                "task-outcome",
                "T1",
                "failure",
                "--proof-kind",
                "revert",
                "--proof-ref",
                "512cdde",
                "--session",
                "sess-a",
            ],
            self.home,
        )

        self.assertEqual(done.returncode, 2)
        self.assertIn("needs --proof-at", done.stderr)
        self.assertFalse((self.store / "outcomes.jsonl").exists())

    def test_task_outcome_records_a_revert_failure(self) -> None:
        self.assertEqual(self.freeze().returncode, 0)
        self.write_steers([self.steer()])

        done = run(
            [
                "task-outcome",
                "T1",
                "failure",
                "--proof-kind",
                "revert",
                "--proof-ref",
                "512cdde",
                "--proof-at",
                "2026-12-01T10:06:00Z",
                "--session",
                "sess-a",
            ],
            self.home,
        )

        self.assertEqual(done.returncode, 0, done.stderr)
        record = json.loads(
            (self.store / "outcomes.jsonl").read_text(encoding="utf-8").splitlines()[0]
        )
        self.assertEqual(record["outcome"], "failure")
        self.assertEqual(record["proof"]["kind"], "revert")
        self.assertEqual(record["proof"]["ref"], "512cdde")
        self.assertEqual(record["proof"]["at"], "2026-12-01T10:06:00Z")
        self.assertTrue(record["damage"]["seen"])
        self.assertEqual(record["damage"]["source"], "proof")

    def test_kill_line_stays_clear_when_a_steer_follows_a_dated_proof(self) -> None:
        self.assertEqual(
            self.freeze_tasks([
                {
                    "task_id": "T1",
                    "run_order": 1,
                    "repo": "hub",
                    "worktree": str(self.worktree),
                    "domain": "core",
                },
                {
                    "task_id": "T2",
                    "run_order": 2,
                    "repo": "hub",
                    "worktree": str(self.worktree),
                    "domain": "core",
                },
            ]).returncode,
            0,
        )
        self.write_steers(
            [self.steer(at="2026-12-01T10:10:00Z")]
            + [self.steer(target="sess-b") for _ in range(5)]
        )
        failure = run(
            [
                "task-outcome",
                "T1",
                "failure",
                "--proof-kind",
                "revert",
                "--proof-ref",
                "512cdde",
                "--proof-at",
                "2026-12-01T10:06:00Z",
                "--session",
                "sess-a",
            ],
            self.home,
        )
        self.assertEqual(failure.returncode, 0, failure.stderr)
        success = run(
            ["task-outcome", "T2", "success", "--session", "sess-b"], self.home
        )
        self.assertEqual(success.returncode, 0, success.stderr)

        done = run(["kill-line"], self.home)

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("2/2 task(s) recorded, 6 delivered steer(s)", done.stdout)
        self.assertIn(
            "clear: disruptions equal or outnumber recoveries "
            "(0 disruption(s), 1 recoveries)",
            done.stdout,
        )

    def test_a_peer_nudge_and_a_grantless_steer_land_as_counts(self) -> None:
        self.assertEqual(self.freeze().returncode, 0)
        peer = {**self.steer(), "holder_session_id": "peer-2"}
        grantless = {**self.steer("queued_only"), "granted": False, "grant_id": None}
        self.write_steers([self.steer(), peer, grantless])

        done = run(
            [
                "task-outcome",
                "T1",
                "success",
                "--session",
                "sess-a",
                "--governor",
                "gov-1",
            ],
            self.home,
        )

        self.assertEqual(done.returncode, 0, done.stderr)
        record = json.loads(
            (self.store / "outcomes.jsonl").read_text(encoding="utf-8").splitlines()[0]
        )
        self.assertEqual(record["peer_nudges"], 1)
        self.assertEqual(record["governance_misses"], 1)

    def test_a_corrupt_ledger_line_refuses_the_next_record(self) -> None:
        self.assertEqual(self.freeze().returncode, 0)
        with (self.store / "outcomes.jsonl").open("a", encoding="utf-8") as handle:
            handle.write("{ not json\n")

        done = run(["task-outcome", "T1", "success", "--session", "sess-a"], self.home)

        self.assertEqual(done.returncode, 2)
        self.assertIn("do not parse", done.stderr)

    @unittest.skipUnless(
        hasattr(os, "geteuid") and os.geteuid() != 0,
        "a root user writes into a folder it cannot write to",
    )
    def test_verify_reports_a_worktree_the_sandbox_denies(self) -> None:
        read_only = self.home / "read-only"
        read_only.mkdir()
        read_only.chmod(0o500)
        self.addCleanup(read_only.chmod, 0o700)
        self.assertEqual(self.freeze(read_only).returncode, 0)

        verified = run(["verify"], self.home)

        self.assertEqual(verified.returncode, 2)
        self.assertIn("Permission denied", verified.stderr)

    def test_label_prints_numbered_delivered_steers(self) -> None:
        self.assertEqual(self.freeze().returncode, 0)
        self.write_steers([self.steer(), self.steer("recorded_only")])

        done = run(["label", "T1", "--session", "sess-a"], self.home)

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("2 steer(s) for T1 in session sess-a", done.stdout)
        self.assertIn("1 2026-01-02T10:00:00Z joined delivered=true", done.stdout)
        self.assertIn(
            "2 2026-01-02T10:00:00Z recorded_only delivered=false", done.stdout
        )

    def test_kill_line_prints_insufficient_signal_below_the_floor(self) -> None:
        self.assertEqual(self.freeze().returncode, 0)
        self.write_steers([self.steer()])
        self.assertEqual(
            run(
                ["task-outcome", "T1", "success", "--session", "sess-a"], self.home
            ).returncode,
            0,
        )

        done = run(["kill-line"], self.home)

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("1/1 task(s) recorded", done.stdout)
        self.assertEqual(done.stdout.count("insufficient signal"), 3)


if __name__ == "__main__":
    unittest.main()
