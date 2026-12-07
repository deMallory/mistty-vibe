"""Rows for lib/steers.py. Stdlib only.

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

import steers  # noqa: E402

UNTIL = steers.epoch_ms("2026-12-06T12:00:00Z")
WINDOW_END = steers.epoch_ms("2026-12-06T10:06:00Z")


class Labels(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.home = Path(self._dir.name)
        folder = self.home / "mistty-hub" / "mistty-steer"
        folder.mkdir(parents=True)
        shutil.copy(FIXTURES / "steers-mixed.jsonl", folder / "steers.jsonl")

    def test_every_delivered_steer_gets_a_label(self) -> None:
        found = steers.labels(steers.read(self.home), target="sess-a", until_ms=UNTIL)

        self.assertEqual(
            [steer["label"] for steer in found],
            ["malformed", "joined", "recorded_only", "joined", "recorded_only"],
        )
        self.assertEqual(
            [steer["delivered"] for steer in found], [False, True, False, True, False]
        )

    def test_the_labels_come_back_newest_first(self) -> None:
        found = steers.labels(steers.read(self.home), target="sess-a", until_ms=UNTIL)

        self.assertEqual(
            [steer["ts"] for steer in found],
            [
                "2026-12-06T10:15:00Z",
                "2026-12-06T10:10:00Z",
                "2026-12-06T10:05:00Z",
                "2026-12-06T10:00:00Z",
                "2026-12-06T09:30:00Z",
            ],
        )

    def test_a_refused_steer_is_not_a_delivery(self) -> None:
        found = steers.labels(steers.read(self.home), target="sess-a", until_ms=UNTIL)

        refused = [steer for steer in found if steer["label"] == "recorded_only"]
        self.assertEqual(len(refused), 2)
        for steer in refused:
            self.assertFalse(steer["delivered"])

    def test_a_word_outside_the_outcome_set_is_malformed(self) -> None:
        found = steers.labels(steers.read(self.home), target="sess-a", until_ms=UNTIL)

        bogus = [steer for steer in found if steer["ts"] == "2026-12-06T10:15:00Z"]
        self.assertEqual(len(bogus), 1)
        self.assertEqual(bogus[0]["label"], "malformed")
        self.assertFalse(bogus[0]["delivered"])

    def test_a_steer_outside_the_task_window_is_not_counted(self) -> None:
        found = steers.labels(
            steers.read(self.home), target="sess-a", until_ms=WINDOW_END
        )

        self.assertEqual(
            [steer["ts"] for steer in found],
            ["2026-12-06T10:05:00Z", "2026-12-06T10:00:00Z", "2026-12-06T09:30:00Z"],
        )
        self.assertEqual(found[0]["label"], "recorded_only")

    def test_a_steer_on_another_target_is_not_counted(self) -> None:
        found = steers.labels(steers.read(self.home), target="sess-b", until_ms=UNTIL)

        self.assertEqual([steer["label"] for steer in found], ["queued_only"])
        self.assertTrue(found[0]["delivered"])

    def test_a_grant_line_is_not_a_steer(self) -> None:
        lines = steers.read(self.home)

        self.assertEqual(len(lines), 6)
        for line in lines:
            self.assertEqual(line["kind"], "steer")

    def test_peer_nudges_and_governance_misses_are_counted(self) -> None:
        lines = steers.read(self.home)

        self.assertEqual(
            steers.peer_nudges(lines, target="sess-a", governor="gov-1"), 1
        )
        self.assertEqual(steers.governance_misses(lines, target="sess-a"), 1)

    def test_a_missing_record_reads_empty(self) -> None:
        empty = self.home / "elsewhere"

        self.assertEqual(steers.read(empty), [])
        self.assertEqual(steers.labels([], target="sess-a", until_ms=UNTIL), [])


if __name__ == "__main__":
    unittest.main()
