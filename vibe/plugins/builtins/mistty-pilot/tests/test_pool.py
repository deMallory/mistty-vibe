"""Rows for lib/pool.py. Stdlib only.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-pilot/tests
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(PLUGIN / "lib"))

import pool  # noqa: E402

NOW = 1_796_000_000_000


def task(task_id: str, order: int, worktree: str = "/pilot/one") -> dict[str, object]:
    return {
        "task_id": task_id,
        "run_order": order,
        "repo": "hub",
        "worktree": worktree,
        "domain": "core",
    }


class Stamp(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.store = Path(self._dir.name)

    def test_the_stamp_is_the_sha256_of_the_canonical_pool(self) -> None:
        frozen = pool.freeze(
            store=self.store,
            pilot="p",
            approved_by="a",
            tasks=[task("T1", 1)],
            now_ms=NOW,
        )
        stamp = pool.stamp_of(frozen)

        self.assertEqual(frozen["stamp"], stamp)
        self.assertTrue(stamp.startswith("sha256:"))
        self.assertEqual(len(stamp), len("sha256:") + 64)

    def test_a_changed_task_breaks_the_stamp(self) -> None:
        stale = json.loads(
            (FIXTURES / "pool-restamped.json").read_text(encoding="utf-8")
        )

        with self.assertRaises(pool.PoolError) as refused:
            pool.verify(stale)

        self.assertIn("changed after freeze", str(refused.exception))

    def test_the_frozen_fixture_answers_its_stamp(self) -> None:
        frozen = json.loads((FIXTURES / "pool-frozen.json").read_text(encoding="utf-8"))

        pool.verify(frozen)

        self.assertEqual(frozen["task_count"], len(frozen["tasks"]))
        self.assertEqual(frozen["stamp"], pool.stamp_of(frozen))

    def test_the_stamp_ignores_the_order_tasks_are_written_in(self) -> None:
        one = pool.freeze(
            store=self.store,
            pilot="p",
            approved_by="a",
            tasks=[task("T1", 1), task("T2", 2, "/pilot/two")],
            now_ms=NOW,
        )
        other = pool.freeze(
            store=self.store / "second",
            pilot="p",
            approved_by="a",
            tasks=[task("T2", 2, "/pilot/two"), task("T1", 1)],
            now_ms=NOW,
        )

        self.assertEqual(one["stamp"], other["stamp"])
        self.assertEqual([entry["task_id"] for entry in other["tasks"]], ["T1", "T2"])

    def test_an_unfrozen_pool_refuses(self) -> None:
        unfrozen = {"format": pool.FORMAT, "frozen": False, "tasks": []}

        with self.assertRaises(pool.PoolError) as refused:
            pool.verify(unfrozen)

        self.assertIn("not frozen", str(refused.exception))

    def test_a_pool_without_a_stamp_refuses(self) -> None:
        bare = {"format": pool.FORMAT, "frozen": True, "tasks": []}

        with self.assertRaises(pool.PoolError):
            pool.verify(bare)

    def test_a_missing_pool_refuses(self) -> None:
        with self.assertRaises(pool.PoolError) as refused:
            pool.load(self.store / "nowhere")

        self.assertIn("no pool", str(refused.exception))


class Freeze(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.store = Path(self._dir.name)

    def test_an_empty_pool_refuses(self) -> None:
        with self.assertRaises(pool.PoolError) as refused:
            pool.freeze(
                store=self.store, pilot="p", approved_by="a", tasks=[], now_ms=NOW
            )

        self.assertIn("empty pool", str(refused.exception))

    def test_a_repeated_run_order_refuses(self) -> None:
        with self.assertRaises(pool.PoolError) as refused:
            pool.freeze(
                store=self.store,
                pilot="p",
                approved_by="a",
                tasks=[task("T1", 1), task("T2", 1)],
                now_ms=NOW,
            )

        self.assertIn("run_order", str(refused.exception))

    def test_a_repeated_task_id_refuses(self) -> None:
        with self.assertRaises(pool.PoolError) as refused:
            pool.freeze(
                store=self.store,
                pilot="p",
                approved_by="a",
                tasks=[task("T1", 1), task("T1", 2, "/pilot/two")],
                now_ms=NOW,
            )

        self.assertIn("task_id", str(refused.exception))

    def test_a_task_without_a_worktree_refuses(self) -> None:
        with self.assertRaises(pool.PoolError) as refused:
            pool.freeze(
                store=self.store,
                pilot="p",
                approved_by="a",
                tasks=[
                    {"task_id": "T1", "run_order": 1, "repo": "hub", "domain": "core"}
                ],
                now_ms=NOW,
            )

        self.assertIn("worktree", str(refused.exception))

    def test_a_second_freeze_refuses(self) -> None:
        pool.freeze(
            store=self.store,
            pilot="p",
            approved_by="a",
            tasks=[task("T1", 1)],
            now_ms=NOW,
        )

        with self.assertRaises(pool.PoolError) as refused:
            pool.freeze(
                store=self.store,
                pilot="p",
                approved_by="a",
                tasks=[task("T2", 2)],
                now_ms=NOW,
            )

        self.assertIn("already frozen", str(refused.exception))

    def test_a_frozen_pool_records_the_four_sources_and_the_dropped_ones(self) -> None:
        frozen = pool.freeze(
            store=self.store,
            pilot="p",
            approved_by="a",
            tasks=[task("T1", 1)],
            now_ms=NOW,
        )

        self.assertEqual(tuple(frozen["steer_sources"]), pool.STEER_SOURCES)
        self.assertIn("code:spin", frozen["steer_sources_dropped"])
        self.assertEqual(frozen["already_done_share_limit"], 0.2)
        self.assertEqual(frozen["judging_floor"], 5)


if __name__ == "__main__":
    unittest.main()
