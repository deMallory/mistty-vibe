"""The recap line and the ledger counts, against a state file set and unset.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-watcher/tests
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "lib"))

import ledger_line


def entry(index: int, summary: str) -> dict[str, object]:
    return {
        "index": index,
        "turn_id": f"turn-{index}",
        "summary": summary,
        "file_paths": [],
        "tool_names": [],
        "tokens": 10,
    }


class LedgerLineTest(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.hub = Path(self._dir.name) / "mistty-hub"

    def write(self, state: object, session: str = "s1") -> None:
        path = self.hub / "mistty-ledger" / "sessions" / f"{session}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(state), encoding="utf-8")

    def test_reads_the_last_entry_and_its_summary(self) -> None:
        self.write({"active": True, "entries": [entry(1, "first"), entry(2, "second")]})
        facts = ledger_line.read(self.hub, "s1")
        self.assertTrue(facts.present)
        self.assertTrue(facts.active)
        self.assertEqual(facts.entry_count, 2)
        self.assertEqual(facts.last_index, 2)
        self.assertEqual(facts.last_summary, "second")
        self.assertEqual(
            ledger_line.recap_line(facts),
            '- recap: entry #2 "second" [mistty-ledger state]',
        )

    def test_no_state_file_is_off_with_no_recap(self) -> None:
        facts = ledger_line.read(self.hub, "s1")
        self.assertFalse(facts.present)
        self.assertFalse(facts.active)
        self.assertEqual(facts.entry_count, 0)
        self.assertEqual(ledger_line.recap_line(facts), "")

    def test_inactive_ledger_has_no_recap(self) -> None:
        self.write({"active": False, "entries": [entry(1, "first")]})
        self.assertEqual(ledger_line.recap_line(ledger_line.read(self.hub, "s1")), "")

    def test_a_long_summary_is_cut_to_the_display_limit(self) -> None:
        self.write({"active": True, "entries": [entry(1, "x" * 200)]})
        facts = ledger_line.read(self.hub, "s1")
        self.assertEqual(len(facts.last_summary), ledger_line.SUMMARY_CHARS)

    def test_a_broken_state_file_reads_as_off(self) -> None:
        path = self.hub / "mistty-ledger" / "sessions" / "s1.json"
        path.parent.mkdir(parents=True)
        path.write_text("{not json", encoding="utf-8")
        self.assertFalse(ledger_line.read(self.hub, "s1").present)

    def test_an_unsafe_session_id_cannot_leave_the_store(self) -> None:
        path = ledger_line.state_path(self.hub, "../s1")
        self.assertEqual(path.parent, self.hub / "mistty-ledger" / "sessions")


if __name__ == "__main__":
    unittest.main()
