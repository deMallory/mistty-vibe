"""Rows for lib/grants.py. Stdlib only.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-steer/tests
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import grants  # noqa: E402
from paths import grants_path  # noqa: E402

NOW = 1_000_000_000_000
HOUR = 60 * 60 * 1000


class Grants(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.store = Path(self.dir.name)

    def test_a_grant_lasts_eight_hours(self) -> None:
        given = grants.grant(self.store, "lead-1", NOW)
        self.assertEqual(given.expires_ms, NOW + grants.TTL_MS)
        self.assertIsNotNone(grants.live_for(self.store, "lead-1", NOW + 8 * HOUR - 1))
        self.assertIsNone(grants.live_for(self.store, "lead-1", NOW + 8 * HOUR))

    def test_a_second_grant_replaces_the_first_and_restarts_the_clock(self) -> None:
        first = grants.grant(self.store, "lead-1", NOW)
        second = grants.grant(self.store, "lead-1", NOW + HOUR)
        self.assertNotEqual(first.grant_id, second.grant_id)
        self.assertEqual(second.expires_ms, NOW + HOUR + grants.TTL_MS)
        self.assertEqual(len(grants.load(self.store)), 1)

    def test_a_grant_is_per_target(self) -> None:
        grants.grant(self.store, "lead-1", NOW)
        self.assertIsNotNone(grants.live_for(self.store, "lead-1", NOW))
        self.assertIsNone(grants.live_for(self.store, "lead-2", NOW))

    def test_revoke_removes_the_record(self) -> None:
        grants.grant(self.store, "lead-1", NOW)
        self.assertTrue(grants.revoke(self.store, "lead-1"))
        self.assertIsNone(grants.live_for(self.store, "lead-1", NOW))
        self.assertFalse(grants.revoke(self.store, "lead-1"))

    def test_an_unreadable_file_counts_as_no_grant(self) -> None:
        grants_path(self.store).write_text("{not json", encoding="utf-8")
        self.assertIsNone(grants.live_for(self.store, "lead-1", NOW))
        grants_path(self.store).write_text(json.dumps({"schema": 2}), encoding="utf-8")
        self.assertIsNone(grants.live_for(self.store, "lead-1", NOW))

    def test_a_broken_record_is_dropped_and_the_rest_still_read(self) -> None:
        grants.grant(self.store, "lead-1", NOW)
        raw = json.loads(grants_path(self.store).read_text(encoding="utf-8"))
        raw["grants"]["lead-2"] = {"grant_id": 7, "granted_ms": "x", "expires_ms": None}
        grants_path(self.store).write_text(json.dumps(raw), encoding="utf-8")
        self.assertEqual(list(grants.load(self.store)), ["lead-1"])

    def test_an_expired_grant_is_pruned_by_the_next_one(self) -> None:
        grants.grant(self.store, "lead-1", NOW)
        grants.grant(self.store, "lead-2", NOW + 9 * HOUR)
        self.assertEqual(list(grants.load(self.store)), ["lead-2"])

    def test_a_successor_session_holds_nothing(self) -> None:
        grants.grant(self.store, "lead-1", NOW)
        self.assertIsNone(grants.live_for(self.store, "lead-1-successor", NOW))


if __name__ == "__main__":
    unittest.main()
