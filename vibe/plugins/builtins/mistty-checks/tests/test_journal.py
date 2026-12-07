"""Rows for lib/journal.py. Stdlib only: python3 -m unittest discover tests"""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

PLUGIN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN / "lib"))

import journal  # noqa: E402

SESSION = "s1"


def approval(created_at: int, kind: str = "approval") -> str:
    """One callback line, the shape the app server writes."""
    return json.dumps({
        "type": "callback_registered",
        "payload": {
            "callback_id": f"approval-{created_at}",
            "kind": kind,
            "routing": {
                "callbackId": f"approval-{created_at}",
                "createdAt": created_at,
            },
        },
    })


class AskCount(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.home = Path(self._dir.name)
        self._env = {key: os.environ.get(key) for key in ("VIBE_HOME", "PLUGIN_DATA")}
        os.environ["VIBE_HOME"] = str(self.home)
        self.addCleanup(self._restore)

    def _restore(self) -> None:
        for key, value in self._env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def write_journal(
        self, lines: list[str], generation: str = "0000000000000001"
    ) -> Path:
        folder = self.home / "logs" / "session" / "unified" / SESSION / "journal"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{generation}.jsonl"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    def test_the_window_counts_the_approvals_at_or_after_the_turn_start(self) -> None:
        self.write_journal([
            approval(1000),
            approval(2000),
            approval(3000),
            approval(4000),
            approval(5000),
        ])
        self.assertEqual(journal.asks_since(SESSION, 3000), 3)
        self.assertEqual(journal.asks_since(SESSION, 6000), 0)
        self.assertEqual(journal.asks_since(SESSION, 0), 5)

    def test_a_session_with_no_store_asks_nothing(self) -> None:
        self.assertEqual(journal.asks_since("never-written", 0), 0)

    def test_a_malformed_line_is_skipped_and_nothing_raises(self) -> None:
        self.write_journal([
            approval(3000),
            '{"type":"callback_registered","payload":',
            "not json",
        ])
        self.assertEqual(journal.asks_since(SESSION, 3000), 1)

    def test_the_newest_generation_that_holds_approvals_is_the_one_counted(
        self,
    ) -> None:
        self.write_journal([approval(3000)], generation="0000000000000001")
        self.write_journal([approval(4000)], generation="0000000000000002")
        self.assertEqual(journal.asks_since(SESSION, 0), 1)

    def test_an_empty_newest_generation_falls_back_to_the_one_before_it(self) -> None:
        self.write_journal(
            [approval(3000), approval(4000), approval(5000)],
            generation="0000000000000001",
        )
        self.write_journal([], generation="0000000000000002")
        self.assertEqual(journal.asks_since(SESSION, 4000), 2)
        self.assertEqual(journal.asks_since(SESSION, 6000), 0)

    def test_two_empty_generations_later_the_approvals_are_still_counted(self) -> None:
        self.write_journal([approval(3000)], generation="0000000000000001")
        self.write_journal([], generation="0000000000000002")
        self.write_journal([], generation="0000000000000003")
        self.assertEqual(journal.asks_since(SESSION, 0), 1)

    def test_the_rate_is_the_count_over_the_window_the_journal_bounds_give(
        self,
    ) -> None:
        self.write_journal([approval(1000), approval(2000), approval(3000)])
        first, last = 1000, 3000
        asks = journal.asks_since(SESSION, first)
        self.assertEqual(asks, 3)
        self.assertEqual(journal.ask_rate(asks, last - first), 3 * 3_600_000 / 2000)
        self.assertEqual(journal.ask_rate(0, 3_600_000), 0.0)
        self.assertEqual(journal.ask_rate(6, 0), 0.0)

    def test_a_callback_that_is_not_an_approval_is_not_an_ask(self) -> None:
        self.write_journal([
            approval(3000, kind="file"),
            approval(4000),
            json.dumps({"type": "callback_resolved", "payload": {"kind": "approval"}}),
        ])
        self.assertEqual(journal.asks_since(SESSION, 3000), 1)

    def test_a_turn_with_no_start_time_asks_nothing(self) -> None:
        self.write_journal([approval(3000)])
        self.assertEqual(journal.asks_since(SESSION, None), 0)

    def test_a_session_id_with_a_slash_reads_its_own_folder(self) -> None:
        folder = self.home / "logs" / "session" / "unified" / "child_a_b" / "journal"
        folder.mkdir(parents=True)
        (folder / "0000000000000001.jsonl").write_text(
            approval(3000) + "\n", encoding="utf-8"
        )
        self.assertEqual(journal.asks_since("child/a?b", 0), 1)


if __name__ == "__main__":
    unittest.main()
