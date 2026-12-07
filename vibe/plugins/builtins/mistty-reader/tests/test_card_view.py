"""The reader's card view: the source each line names, and the 800 bound.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-reader/tests
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "lib"))

import card_view

NOW = 1_796_000_000_000
MTIME_NS = 1_795_999_999_000_000_000


def summary(
    title: str = "g7 reader build",
    mind: str = "idle",
    tokens: int = 100,
    window: int = 200_000,
    cwd: str = "/work/hub",
    parent: str = "",
) -> dict:
    return {
        "entry": {
            "session": {
                "id": "s1",
                "title": title,
                "status": {"type": mind},
                "tokenUsage": {"totalTokens": tokens},
                "parentSessionId": parent,
            },
            "metadata": {
                "cwd": cwd,
                "completion_catalogue": json.dumps({"context_window": window}),
            },
        }
    }


def rows() -> list:
    return [
        ["id-a", "callback", {}, "turn-aa", NOW - 600_000, NOW - 600_000, "open"],
        ["id-b", "callback", {}, "turn-bb", NOW - 900_000, NOW - 60_000, "answered"],
        ["id-c", "message", {}, "turn-cc", NOW - 30_000, NOW - 30_000, "done"],
        ["id-d", "message", {}, "turn-bb", NOW - 60_000, NOW - 60_000, "done"],
    ]


class CardCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.sessions = self.home / "logs" / "session" / "unified"
        self.session = self.sessions / "s1"
        (self.session / "history-index").mkdir(parents=True)
        (self.home / "mistty-hub" / "mistty-ledger" / "sessions").mkdir(parents=True)
        (self.home / "mistty-hub" / "mistty-watcher" / "sessions").mkdir(parents=True)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def write(self, path: Path, value: object) -> None:
        path.write_text(json.dumps(value), encoding="utf-8")

    def write_store(self) -> None:
        listing = self.session / "listing-summary.json"
        self.write(listing, summary())
        os.utime(listing, ns=(MTIME_NS, MTIME_NS))
        chunk = self.session / "history-index" / "0001.json"
        self.write(chunk, {"entries": rows()})
        os.utime(chunk, ns=(MTIME_NS - 1_000_000_000, MTIME_NS - 1_000_000_000))
        self.write(
            self.home / "mistty-hub" / "mistty-ledger" / "sessions" / "s1.json",
            {
                "active": True,
                "entries": [
                    {"index": 1, "summary": "first"},
                    {"index": 2, "summary": "Wrote the card module."},
                ],
            },
        )
        self.write(
            self.home / "mistty-hub" / "mistty-watcher" / "sessions" / "s1.json",
            {"mind": "idle", "mind_since": NOW - 120_000},
        )

    def test_each_line_names_its_source(self) -> None:
        self.write_store()
        store = card_view.read(self.home, "s1", "/work/hub")
        lines = card_view.build(store, "s1", NOW)
        self.assertEqual(
            lines,
            (
                "## Session card (mistty-reader): g7 reader build",
                "- mind: idle since "
                f"{card_view.format_stamp(NOW - 120_000)} [listing-summary.json status.type]",
                "- last turn: turn-cc at "
                f"{card_view.format_stamp(NOW - 30_000)} [history-index]",
                "- waits: 1 open of 2, oldest 10 min [history-index callback entries]",
                "- context: 100 of 200000 tokens [listing-summary.json tokenUsage]",
                "- ledger: active, 2 entries, last #2 [mistty-ledger state]",
                "- peers: none in this folder [listing-summary.json status, store words]",
                "- facts as of: "
                f"{card_view.format_stamp(MTIME_NS // 1_000_000)} [store file mtimes]",
                '- recap: entry #2 "Wrote the card module." [mistty-ledger state]',
            ),
        )

    def test_a_sibling_with_the_same_folder_is_a_peer(self) -> None:
        self.write_store()
        peer = self.sessions / "p1"
        peer.mkdir()
        self.write(peer / "listing-summary.json", summary("peer watching", "running"))
        child = self.sessions / "child-1"
        child.mkdir()
        self.write(child / "listing-summary.json", summary("child", parent="s1"))
        elsewhere = self.sessions / "p2"
        elsewhere.mkdir()
        self.write(
            elsewhere / "listing-summary.json", summary("other tree", cwd="/work/x")
        )
        store = card_view.read(self.home, "s1", "/work/hub")
        line = card_view.build(store, "s1", NOW)[6]
        self.assertIn("peer watching running", line)
        self.assertNotIn("child", line)
        self.assertNotIn("other tree", line)

    def test_a_missing_store_reads_as_none_and_never_raises(self) -> None:
        store = card_view.read(self.home, "s1", "/work/hub")
        lines = card_view.build(store, "s1", NOW)
        joined = "\n".join(lines)
        self.assertIn("## Session card (mistty-reader): s1", joined)
        self.assertIn(
            "- mind: unknown since unknown [listing-summary.json status.type]", joined
        )
        self.assertIn("- last turn: none [history-index]", joined)
        self.assertIn("- context: unknown [listing-summary.json tokenUsage]", joined)
        self.assertIn("- ledger: off, no state file [mistty-ledger state]", joined)
        self.assertIn("- facts as of: unknown [store file mtimes]", joined)

    def test_the_bound_cuts_and_says_so(self) -> None:
        store = card_view.read(self.home, "s1", "/work/hub")
        lines = card_view.build(store, "s1", NOW)
        cut = card_view.render(lines, limit=40)
        self.assertEqual(cut.splitlines()[-1], card_view.CUT)
        whole = card_view.render(lines)
        self.assertNotIn(card_view.CUT, whole)
        self.assertLessEqual(len(whole), card_view.CARD_LIMIT)

    def test_a_title_is_cut_to_thirty_characters(self) -> None:
        long_title = "a" * 40
        self.write(self.session / "listing-summary.json", summary(long_title))
        store = card_view.read(self.home, "s1", "/work/hub")
        first = card_view.build(store, "s1", NOW)[0]
        self.assertTrue(first.endswith("a" * 27 + "..."), first)
