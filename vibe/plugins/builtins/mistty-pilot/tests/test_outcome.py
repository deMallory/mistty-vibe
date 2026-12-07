"""Rows for lib/outcome.py. Stdlib only.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-pilot/tests
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(PLUGIN / "lib"))

import outcome  # noqa: E402
import pool  # noqa: E402
import steers  # noqa: E402

NOW = 1_796_000_000_000
PROOF_AT = steers.epoch_ms("2026-12-06T10:06:00Z")


def entry(task_id: str = "TASK-1") -> dict[str, object]:
    return {
        "task_id": task_id,
        "run_order": 1,
        "repo": "hub",
        "worktree": "/pilot/one",
        "domain": "core",
        "baseline_failure_rate": None,
    }


def steer(label: str, delivered: bool) -> dict[str, object]:
    return {
        "ts": "2026-12-06T10:00:00Z",
        "label": label,
        "delivered": delivered,
        "holder": "gov-1",
        "target": "sess-a",
        "turn_id": "turn-1",
        "step": 2,
        "granted": True,
        "damage_after": [],
    }


class OneRecordPerTask(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.store = Path(self._dir.name)

    def write(self, record: dict[str, object]) -> None:
        outcome.append(self.store, record)

    def test_one_record_per_task(self) -> None:
        outcome.check(
            existing=set(),
            task_id="TASK-1",
            outcome="success",
            proof_kind=None,
            proof_ref=None,
        )
        self.write(
            outcome.build(
                entry=entry(),
                session_id="sess-a",
                outcome="success",
                proof_kind=None,
                proof_ref=None,
                steers=[],
                damage_episodes=[],
                pool_stamp="sha256:x",
                now_ms=NOW,
                already_done=None,
            )
        )

        self.assertEqual(outcome.recorded_ids(outcome.read(self.store)), {"TASK-1"})

    def test_a_second_record_is_refused(self) -> None:
        shutil.copy(
            FIXTURES / "outcomes-duplicate.jsonl", self.store / "outcomes.jsonl"
        )
        existing = outcome.recorded_ids(outcome.read(self.store))

        with self.assertRaises(outcome.OutcomeError) as refused:
            outcome.check(
                existing=existing,
                task_id="TASK-1",
                outcome="success",
                proof_kind=None,
                proof_ref=None,
            )

        self.assertIn("already has an outcome record", str(refused.exception))

    def test_a_failure_without_proof_is_refused(self) -> None:
        with self.assertRaises(outcome.OutcomeError) as refused:
            outcome.check(
                existing=set(),
                task_id="TASK-1",
                outcome="failure",
                proof_kind=None,
                proof_ref=None,
            )

        self.assertIn("needs --proof-kind", str(refused.exception))

    def test_check_refuses_a_failure_without_a_proof_time(self) -> None:
        with self.assertRaises(outcome.OutcomeError) as refused:
            outcome.check(
                existing=set(),
                task_id="TASK-1",
                outcome="failure",
                proof_kind="revert",
                proof_ref="512cdde",
            )

        self.assertIn("needs --proof-at", str(refused.exception))

    def test_check_passes_a_failure_with_a_proof_time(self) -> None:
        outcome.check(
            existing=set(),
            task_id="TASK-1",
            outcome="failure",
            proof_kind="revert",
            proof_ref="512cdde",
            proof_at="2026-12-06T10:06:00Z",
        )

    def test_a_proof_on_a_success_is_refused(self) -> None:
        with self.assertRaises(outcome.OutcomeError) as refused:
            outcome.check(
                existing=set(),
                task_id="TASK-1",
                outcome="success",
                proof_kind="revert",
                proof_ref="512cdde",
            )

        self.assertIn("carries no proof", str(refused.exception))

    def test_an_unknown_outcome_is_refused(self) -> None:
        with self.assertRaises(outcome.OutcomeError):
            outcome.check(
                existing=set(),
                task_id="TASK-1",
                outcome="maybe",
                proof_kind=None,
                proof_ref=None,
            )


class PoolRefusals(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.store = Path(self._dir.name)

    def place(self, name: str) -> None:
        shutil.copy(FIXTURES / name, self.store / "pool.json")

    def test_an_unfrozen_pool_refuses_a_record(self) -> None:
        (self.store / "pool.json").write_text(
            json.dumps({"format": pool.FORMAT, "frozen": False, "tasks": []}),
            encoding="utf-8",
        )

        with self.assertRaises(pool.PoolError):
            pool.frozen_pool(self.store)

    def test_a_stale_stamp_is_refused(self) -> None:
        self.place("pool-restamped.json")

        with self.assertRaises(pool.PoolError) as refused:
            pool.frozen_pool(self.store)

        self.assertIn("changed after freeze", str(refused.exception))

    def test_an_id_outside_the_pool_is_refused(self) -> None:
        self.place("pool-frozen.json")
        frozen = pool.frozen_pool(self.store)

        with self.assertRaises(pool.PoolError) as refused:
            pool.entry_for(frozen, "TASK-9")

        self.assertIn("outside the frozen pool", str(refused.exception))


class RecordShape(unittest.TestCase):
    def test_the_record_carries_the_steer_labels(self) -> None:
        record = outcome.build(
            entry=entry(),
            session_id="sess-a",
            outcome="success",
            proof_kind=None,
            proof_ref=None,
            steers=[steer("joined", True), steer("recorded_only", False)],
            damage_episodes=["dirty_turn_end:abc123:1:a.py"],
            pool_stamp="sha256:recorded",
            now_ms=NOW,
            already_done={0},
        )

        self.assertEqual(
            [item["label"] for item in record["steers"]], ["joined", "recorded_only"]
        )
        self.assertEqual(
            [item["already_done"] for item in record["steers"]], [True, False]
        )
        self.assertEqual(record["damage"]["source"], "incident")
        self.assertTrue(record["damage"]["seen"])
        self.assertEqual(record["pool_stamp"], "sha256:recorded")

    def test_an_unjudged_record_leaves_already_done_null(self) -> None:
        record = outcome.build(
            entry=entry(),
            session_id="sess-a",
            outcome="success",
            proof_kind=None,
            proof_ref=None,
            steers=[steer("joined", True)],
            damage_episodes=[],
            pool_stamp="sha256:recorded",
            now_ms=NOW,
            already_done=None,
        )

        self.assertIsNone(record["steers"][0]["already_done"])
        self.assertEqual(record["damage"]["source"], "none")

    def test_the_record_carries_the_nudge_and_miss_counts(self) -> None:
        record = outcome.build(
            entry=entry(),
            session_id="sess-a",
            outcome="success",
            proof_kind=None,
            proof_ref=None,
            steers=[steer("joined", True)],
            damage_episodes=[],
            pool_stamp="sha256:recorded",
            now_ms=NOW,
            already_done=None,
            peer_nudges=1,
            governance_misses=2,
        )

        self.assertEqual(record["peer_nudges"], 1)
        self.assertEqual(record["governance_misses"], 2)

    def test_a_record_without_a_governor_leaves_peer_nudges_null(self) -> None:
        record = outcome.build(
            entry=entry(),
            session_id="sess-a",
            outcome="success",
            proof_kind=None,
            proof_ref=None,
            steers=[steer("joined", True)],
            damage_episodes=[],
            pool_stamp="sha256:recorded",
            now_ms=NOW,
            already_done=None,
        )

        self.assertIsNone(record["peer_nudges"])
        self.assertEqual(record["governance_misses"], 0)

    def test_a_failure_carries_the_time_its_proof_was_taken(self) -> None:
        record = outcome.build(
            entry=entry(),
            session_id="sess-a",
            outcome="failure",
            proof_kind="revert",
            proof_ref="512cdde",
            steers=[],
            damage_episodes=[],
            pool_stamp="sha256:recorded",
            now_ms=NOW,
            already_done=None,
            proof_at_ms=PROOF_AT,
        )

        self.assertEqual(record["proof"]["at"], "2026-12-06T10:06:00Z")

    def test_a_failure_without_a_proof_time_is_refused(self) -> None:
        with self.assertRaises(outcome.OutcomeError) as refused:
            outcome.build(
                entry=entry(),
                session_id="sess-a",
                outcome="failure",
                proof_kind="restart",
                proof_ref="step-4",
                steers=[],
                damage_episodes=[],
                pool_stamp="sha256:recorded",
                now_ms=NOW,
                already_done=None,
            )

        self.assertIn("needs --proof-at", str(refused.exception))


class UnreadableLedger(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.store = Path(self._dir.name)
        outcome.append(
            self.store,
            outcome.build(
                entry=entry(),
                session_id="sess-a",
                outcome="success",
                proof_kind=None,
                proof_ref=None,
                steers=[],
                damage_episodes=[],
                pool_stamp="sha256:x",
                now_ms=NOW,
                already_done=None,
            ),
        )

    def test_a_broken_line_refuses_the_next_record(self) -> None:
        with (self.store / "outcomes.jsonl").open("a", encoding="utf-8") as handle:
            handle.write("{ not json\n")

        with self.assertRaises(outcome.OutcomeError) as refused:
            outcome.ledger(self.store)

        self.assertIn("do not parse", str(refused.exception))

    def test_the_reader_still_sees_the_readable_lines(self) -> None:
        with (self.store / "outcomes.jsonl").open("a", encoding="utf-8") as handle:
            handle.write("{ not json\n")

        self.assertEqual(outcome.recorded_ids(outcome.read(self.store)), {"TASK-1"})


class SessionRecovery(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.home = Path(self._dir.name)
        self.worktree = self.home / "worktree"
        self.worktree.mkdir()

    def listing(self, folder: str, cwd: str, session: str, updated: int) -> None:
        path = (
            self.home / "logs" / "session" / "unified" / folder / "listing-summary.json"
        )
        path.parent.mkdir(parents=True)
        path.write_text(
            json.dumps({
                "entry": {
                    "metadata": {"cwd": cwd},
                    "session": {"id": session, "updatedAt": updated},
                }
            }),
            encoding="utf-8",
        )

    def test_the_newest_session_at_the_worktree_answers(self) -> None:
        self.listing("one", str(self.worktree), "sess-old", 100)
        self.listing("two", str(self.worktree), "sess-new", 200)
        self.listing("three", str(self.home / "other"), "sess-other", 300)

        self.assertEqual(
            outcome.session_for_worktree(self.home, str(self.worktree)), "sess-new"
        )

    def test_no_session_at_the_worktree_answers_none(self) -> None:
        self.listing("one", str(self.home / "other"), "sess-old", 100)

        self.assertIsNone(outcome.session_for_worktree(self.home, str(self.worktree)))
        self.assertIsNone(
            outcome.session_for_worktree(self.home / "nowhere", str(self.worktree))
        )


if __name__ == "__main__":
    unittest.main()
