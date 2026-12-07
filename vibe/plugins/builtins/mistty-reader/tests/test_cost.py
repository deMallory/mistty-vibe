"""The cost figure the kill line reads: dollars per UTC day from the call log.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-reader/tests
"""

from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "lib"))

import calls
import config


def row(at: str, cost: float, outcome: str = "ok") -> dict:
    return {
        "at": at,
        "session": "s1",
        "outcome": outcome,
        "model": "mistral-medium-3.5",
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "cost_usd": cost,
        "latency_ms": 10,
        "codes": [],
        "baseline_matched": [],
        "digest": "",
    }


class CostCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Path(self.tmp.name) / "mistty-reader"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_one_call_is_priced_from_its_usage_block(self) -> None:
        armed = config.load_config(self.store)
        self.assertIsNone(armed)
        os.environ["MISTTY_READER_URL"] = "https://host.example/v1/chat/completions"
        try:
            armed = config.load_config(self.store)
        finally:
            os.environ.pop("MISTTY_READER_URL", None)
        assert armed is not None
        self.assertAlmostEqual(config.cost_usd(armed, 1200, 140), 0.00285, places=9)

    def test_the_custom_prices_price_the_call(self) -> None:
        (self.store).mkdir(parents=True)
        (self.store / "config.json").write_text(
            '{"url": "https://host.example/x", "input_price_per_mtok": 2, '
            '"output_price_per_mtok": 10}',
            encoding="utf-8",
        )
        armed = config.load_config(self.store)
        assert armed is not None
        self.assertAlmostEqual(
            config.cost_usd(armed, 1_000_000, 1_000_000), 12.0, places=9
        )

    def test_the_day_figure_sums_the_priced_calls_of_that_day(self) -> None:
        self.store.mkdir(parents=True)
        (self.store / "config.json").write_text(
            '{"url": "https://host.example/x"}', encoding="utf-8"
        )
        armed = config.load_config(self.store)
        assert armed is not None
        priced = row(
            "2026-12-02T09:00:00.000Z", config.cost_usd(armed, 100_000, 10_000)
        )
        priced["prompt_tokens"] = 100_000
        priced["completion_tokens"] = 10_000
        self.assertAlmostEqual(priced["cost_usd"], 0.225, places=9)
        for log_row in (
            row("2026-11-30T00:10:00.000Z", 1.5),
            row("2026-11-30T23:59:00.000Z", 0.5),
            row("2026-12-01T00:01:00.000Z", 2.25),
            row("2026-12-01T02:00:00.000Z", 0.0, outcome="timeout"),
            priced,
        ):
            calls.append(self.store, log_row)
        rows = calls.read(self.store)
        self.assertEqual(len(rows), 5)
        spend = calls.day_spend(rows)
        self.assertEqual(sorted(spend), ["2026-11-30", "2026-12-01", "2026-12-02"])
        self.assertAlmostEqual(spend["2026-11-30"], 2.0, places=9)
        self.assertAlmostEqual(spend["2026-12-01"], 2.25, places=9)
        self.assertAlmostEqual(spend["2026-12-02"], 0.225, places=9)
        self.assertAlmostEqual(calls.worst_day(rows), 2.25, places=9)
        self.assertFalse(calls.over_kill_line(rows))

    def test_the_kill_line_is_over_three_dollars_a_day(self) -> None:
        calls.append(self.store, row("2026-11-30T00:10:00.000Z", 2.99))
        self.assertFalse(calls.over_kill_line(calls.read(self.store)))
        calls.append(self.store, row("2026-11-30T01:10:00.000Z", 0.02))
        self.assertTrue(calls.over_kill_line(calls.read(self.store)))
        rows = calls.read(self.store)
        self.assertAlmostEqual(calls.worst_day(rows), 3.01, places=9)

    def test_exactly_three_dollars_does_not_fire(self) -> None:
        calls.append(self.store, row("2026-11-30T00:10:00.000Z", 3.0))
        self.assertFalse(calls.over_kill_line(calls.read(self.store)))

    def test_a_missing_log_reads_as_no_spend(self) -> None:
        self.assertEqual(calls.read(self.store), [])
        self.assertEqual(calls.worst_day([]), 0.0)
        self.assertFalse(calls.over_kill_line([]))

    def test_a_line_that_is_not_json_is_skipped(self) -> None:
        calls.append(self.store, row("2026-11-30T00:10:00.000Z", 1.0))
        with (self.store / "calls.jsonl").open("a", encoding="utf-8") as handle:
            handle.write("not json\n")
        rows = calls.read(self.store)
        self.assertEqual(len(rows), 1)
        self.assertAlmostEqual(calls.worst_day(rows), 1.0, places=9)
