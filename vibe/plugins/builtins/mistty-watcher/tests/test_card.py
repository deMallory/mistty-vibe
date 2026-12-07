"""The card's fields, the source each names, and the 800-character bound.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-watcher/tests
"""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "lib"))

import card
from git_facts import Head
from ledger_line import LedgerFacts
from store import LastTurn, Peer, SessionFacts, Summary, Wait

NOW = 1796000000000
SHA = "5971d56843d817d6ca7adc7bdbdd09c460777a83"
HEAD = Head(SHA, "haag/g3-raise-watcher", 1, 2, 1, 4, ("a.py", "b.py"))
LEDGER_ON = LedgerFacts(True, True, 2, 2, "Wrote the card module.")
LEDGER_OFF = LedgerFacts(False, False, 0, None, "")


def facts(
    summary: Summary | None = None,
    waits: tuple[Wait, ...] = (),
    peers: tuple[Peer, ...] = (),
) -> SessionFacts:
    return SessionFacts(
        summary=summary,
        waits=waits,
        last_turn=LastTurn("turn-bb", NOW - 60_000),
        peers=peers,
        mtimes=(1796000000000000000, 1795999999000000000),
    )


def full_summary() -> Summary:
    return Summary("s1", "raise a watcher", "idle", NOW, "/repo", 1200, 128000, 1)


def source(
    session: SessionFacts | None = None,
    head: Head | None = HEAD,
    ledger: LedgerFacts = LEDGER_ON,
    mind_since: int = NOW - 30_000,
) -> card.CardInput:
    return card.CardInput(
        session_id="s1",
        facts=session if session is not None else facts(full_summary()),
        head=head,
        ledger=ledger,
        mind_since=mind_since,
        now_ms=NOW,
    )


class CardTest(unittest.TestCase):
    def test_every_field_names_its_source(self) -> None:
        waits = (Wait("user-input-1", "turn-aa", NOW - 720_000, NOW - 720_000, "done"),)
        peers = (Peer("p2", "hbld 2", "idle", 0),)
        lines = card.build(source(facts(full_summary(), waits, peers)))
        self.assertEqual(
            lines,
            (
                "## Session card (mistty-watcher): raise a watcher",
                "- mind: idle since 2026-11-30T00:52:50.000Z "
                "[listing-summary.json status.type]",
                f"- head: {SHA[:7]} haag/g3-raise-watcher, 1 staged, 2 unstaged, "
                "1 untracked [git status --porcelain=v2]",
                "- last turn: turn-bb at 2026-11-30T00:52:20.000Z [history-index]",
                "- waits: 1 open of 1, oldest 12 min [history-index callback entries]",
                "- context: 1200 of 128000 tokens [listing-summary.json tokenUsage]",
                "- ledger: active, 2 entries, last #2 [mistty-ledger state]",
                "- peers: hbld 2 idle [listing-summary.json status, store words]",
                "- facts as of: 2026-11-30T00:53:20.000Z [store file mtimes]",
                '- recap: entry #2 "Wrote the card module." [mistty-ledger state]',
            ),
        )

    def test_missing_facts_print_none_not_nothing(self) -> None:
        empty = SessionFacts(None, (), None, (), ())
        self.assertEqual(
            card.build(source(empty, head=None, ledger=LEDGER_OFF, mind_since=0)),
            (
                "## Session card (mistty-watcher): s1",
                "- mind: unknown since unknown [listing-summary.json status.type]",
                "- head: none [no git probe at cwd]",
                "- last turn: none [history-index]",
                "- waits: 0 open of 0 [history-index callback entries]",
                "- context: unknown [listing-summary.json tokenUsage]",
                "- ledger: off, no state file [mistty-ledger state]",
                "- peers: none in this folder [listing-summary.json status, store words]",
                "- facts as of: unknown [store file mtimes]",
            ),
        )

    def test_render_keeps_a_short_card_whole(self) -> None:
        lines = card.build(source())
        text = card.render(lines)
        self.assertEqual(text, "\n".join(lines))
        self.assertNotIn(card.CUT, text)
        self.assertLessEqual(len(text), card.CARD_LIMIT)

    def test_render_cuts_a_long_card_at_the_limit(self) -> None:
        title = "a session title that is far too long for one card row"
        peers = tuple(
            Peer(f"p{index}", f"{title}-{index}", "working", 0) for index in range(5)
        )
        summary = Summary("s1", title, "idle", NOW, "/repo", 1200, 128000, 1)
        text = card.render(card.build(source(facts(summary, (), peers))))
        self.assertLessEqual(len(text), card.CARD_LIMIT)
        self.assertTrue(text.endswith(card.CUT))
        self.assertNotIn("- recap", text)

    def test_recap_absent_when_the_ledger_is_off_or_inactive(self) -> None:
        for ledger in (LEDGER_OFF, LedgerFacts(True, False, 0, None, "")):
            with self.subTest(ledger=ledger):
                text = card.render(card.build(source(ledger=ledger)))
                self.assertNotIn("- recap:", text)

    def test_recap_names_the_entry_it_came_from(self) -> None:
        text = card.render(card.build(source()))
        self.assertIn('- recap: entry #2 "Wrote the card module."', text)

    def test_format_stamp_is_utc_with_milliseconds(self) -> None:
        self.assertEqual(card.format_stamp(NOW), "2026-11-30T00:53:20.000Z")
        self.assertEqual(card.format_stamp(0), "unknown")
        self.assertEqual(card.format_stamp(253_402_300_800_000), "unknown")


if __name__ == "__main__":
    unittest.main()
