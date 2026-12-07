"""Rows for lib/incidents.py. Stdlib only.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-pilot/tests
"""

from __future__ import annotations

from pathlib import Path
import shutil
import sys
import tempfile
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(PLUGIN / "lib"))

import incidents  # noqa: E402
import outcome  # noqa: E402
import steers  # noqa: E402


def at(stamp: str) -> int:
    value = steers.epoch_ms(stamp)
    assert value is not None
    return value


class Damage(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.home = Path(self._dir.name)
        folder = self.home / "mistty-hub" / "mistty-watcher"
        folder.mkdir(parents=True)
        shutil.copy(FIXTURES / "incidents-damage.jsonl", folder / "incidents.jsonl")

    def test_a_dirty_turn_after_a_steer_sets_damage(self) -> None:
        rows = incidents.read(self.home)

        found = incidents.damage_after(
            rows, target="sess-a", at_ms=at("2026-12-06T10:00:00Z")
        )

        self.assertEqual(found, ["dirty_turn_end:abc123:1:a.py"])

    def test_a_dirty_turn_at_the_steer_moment_does_not_count(self) -> None:
        rows = incidents.read(self.home)

        found = incidents.damage_after(
            rows, target="sess-a", at_ms=at("2026-12-06T10:07:00Z")
        )

        self.assertEqual(found, [])

    def test_an_ask_and_a_recap_are_not_damage(self) -> None:
        rows = incidents.read(self.home)

        found = incidents.damage_after(
            rows, target="sess-a", at_ms=at("2026-12-06T10:19:00Z")
        )

        self.assertEqual(found, [])

    def test_another_session_is_not_counted(self) -> None:
        rows = incidents.read(self.home)

        found = incidents.damage_after(
            rows, target="sess-a", at_ms=at("2026-12-06T10:08:00Z")
        )

        self.assertEqual(found, [])
        other = incidents.damage_after(
            rows, target="sess-b", at_ms=at("2026-12-06T10:00:00Z")
        )
        self.assertEqual(other, ["dirty_turn_end:def456:2:b.py"])

    def test_a_missing_log_reads_empty(self) -> None:
        self.assertEqual(incidents.read(self.home / "elsewhere"), [])


class ProofDamage(unittest.TestCase):
    def test_a_revert_proof_sets_damage(self) -> None:
        entry = {
            "task_id": "TASK-1",
            "run_order": 1,
            "repo": "hub",
            "worktree": "/pilot/one",
            "domain": "core",
        }

        record = outcome.build(
            entry=entry,
            session_id="sess-a",
            outcome="failure",
            proof_kind="revert",
            proof_ref="512cdde",
            steers=[],
            damage_episodes=[],
            pool_stamp="sha256:recorded",
            now_ms=1_796_000_000_000,
            already_done=None,
            proof_at_ms=1_796_000_000_000,
        )

        self.assertTrue(record["damage"]["seen"])
        self.assertEqual(record["damage"]["source"], "proof")
        self.assertEqual(record["proof"]["kind"], "revert")
        self.assertEqual(record["proof"]["ref"], "512cdde")


if __name__ == "__main__":
    unittest.main()
