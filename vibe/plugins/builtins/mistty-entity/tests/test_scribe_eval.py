"""The scorer's arithmetic: precision, the recall reading, and the verdicts.

The scorer itself is hand-run (tests/scribe_eval.py); this file pins its math
on fixed fact sets, so the numbers the admin records come from tested code.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-entity/tests
"""

from __future__ import annotations

from collections.abc import Sequence
import json
from pathlib import Path
import sys
from typing import ClassVar
import unittest

TESTS = Path(__file__).resolve().parent
PLUGIN = TESTS.parent
sys.path.insert(0, str(PLUGIN / "_shared"))
sys.path.insert(0, str(PLUGIN / "lib"))
sys.path.insert(0, str(TESTS))

import scribe
import scribe_eval
import spans

LABELED = PLUGIN / "fixtures" / "labeled-lines.json"

ROWS = 20
SCRIBE_ROWS = 10
KEYWORD_DRAW_ROWS = 9
KEYWORD_PASS_ROWS = 8


def row(
    predicted: Sequence[scribe.Fact] = (),
    labeled: Sequence[scribe.Fact] = (),
    keyword: Sequence[scribe.Fact] = (),
    after_compaction: bool = False,
) -> dict[str, object]:
    return {
        "id": "L000",
        "after_compaction": after_compaction,
        "predicted": predicted,
        "labeled": labeled,
        "keyword": keyword,
    }


class MeasureTest(unittest.TestCase):
    def test_a_perfect_run_passes(self) -> None:
        fact = scribe.Fact("test", 1, "bad")
        result = scribe_eval.measure([row((fact,), (fact,), ())])
        self.assertEqual(1.0, result["scribe"]["precision"])
        self.assertEqual(1.0, result["scribe"]["recall"])
        self.assertEqual(100.0, result["recall_delta_points"])
        self.assertIsNone(result["keyword_recall_after_compaction_points"])
        self.assertEqual("pass", result["verdict"])

    def test_one_wrong_value_is_a_kill(self) -> None:
        result = scribe_eval.measure([
            row((scribe.Fact("test", 1, "bad"),), (scribe.Fact("test", 1, "bad"),), ()),
            row((scribe.Fact("test", 2, "ok"),), (scribe.Fact("test", 2, "bad"),), ()),
        ])
        self.assertEqual(2, result["scribe"]["predicted"])
        self.assertEqual(1, result["scribe"]["matched"])
        self.assertEqual(0.5, result["scribe"]["precision"])
        self.assertEqual("kill", result["verdict"])

    def test_matching_needs_type_span_and_value(self) -> None:
        predicted = (scribe.Fact("test", 1, "ok"),)
        for label in (
            scribe.Fact("test", 2, "ok"),
            scribe.Fact("wait", 1, "ok"),
            scribe.Fact("test", 1, "bad"),
        ):
            result = scribe_eval.measure([row(predicted, (label,), ())])
            self.assertEqual(0, result["scribe"]["matched"], label)

    def test_nothing_predicted_is_a_failed_run(self) -> None:
        result = scribe_eval.measure([row((), (scribe.Fact("test", 1, "ok"),), ())])
        self.assertIsNone(result["scribe"]["precision"])
        self.assertEqual("failed run", result["verdict"])

    def test_a_keyword_draw_is_a_draw(self) -> None:
        fact = scribe.Fact("test", 1, "ok")
        result = scribe_eval.measure([row((fact,), (fact,), (fact,))])
        self.assertEqual(0.0, result["recall_delta_points"])
        self.assertEqual("draw", result["verdict"])

    def test_a_five_point_gap_is_a_draw_and_six_passes(self) -> None:
        labels = [scribe.Fact("test", 1, "ok")] * 1
        draw_rows = [
            row(
                labels[0:1] if index < SCRIBE_ROWS else (),
                labels,
                labels[0:1] if index < KEYWORD_DRAW_ROWS else (),
            )
            for index in range(ROWS)
        ]
        drawn = scribe_eval.measure(draw_rows)
        self.assertEqual(0.5, drawn["scribe"]["recall"])
        self.assertEqual(0.45, drawn["keyword"]["recall"])
        self.assertEqual(5.0, drawn["recall_delta_points"])
        self.assertEqual("draw", drawn["verdict"])
        pass_rows = [
            row(
                labels if index < SCRIBE_ROWS else (),
                labels,
                labels if index < KEYWORD_PASS_ROWS else (),
            )
            for index in range(ROWS)
        ]
        passed = scribe_eval.measure(pass_rows)
        self.assertEqual(10.0, passed["recall_delta_points"])
        self.assertEqual("pass", passed["verdict"])

    def test_the_compaction_subset_reads_its_own_recall(self) -> None:
        compacted = row(
            (scribe.Fact("claim", 2, "bad"),),
            (scribe.Fact("claim", 2, "bad"),),
            (),
            after_compaction=True,
        )
        loose = row(
            (),
            (scribe.Fact("test", 1, "bad"), scribe.Fact("wait", 2, "bad")),
            (),
            after_compaction=False,
        )
        result = scribe_eval.measure([compacted, loose])
        subset = result["after_compaction"]
        self.assertIsNotNone(subset)
        assert subset is not None
        self.assertEqual(1, subset["lines"])
        self.assertEqual(1, subset["labeled"])
        self.assertEqual(1.0, subset["scribe_recall"])
        self.assertEqual(0.0, subset["keyword_recall"])
        self.assertEqual(100.0, subset["recall_delta_points"])
        self.assertEqual(0.0, result["keyword_recall_after_compaction_points"])
        self.assertEqual("pass", result["verdict"])

    def test_fallbacks_are_counted(self) -> None:
        result = scribe_eval.measure([
            {
                "id": "a",
                "after_compaction": False,
                "predicted": (),
                "labeled": (),
                "keyword": (),
                "fallback": True,
            },
            {
                "id": "b",
                "after_compaction": False,
                "predicted": (),
                "labeled": (),
                "keyword": (),
                "fallback": False,
            },
        ])
        self.assertEqual(1, result["fallback_count"])
        self.assertEqual(0.5, result["fallback_rate"])


class KeywordTest(unittest.TestCase):
    def test_a_passing_record_is_read_before_a_failing_one(self) -> None:
        found = scribe_eval.keyword_facts(
            spans.segment("Second run: 0 failures, 46 passing.")
        )
        self.assertEqual({scribe.Fact("test", 1, "ok")}, set(found))

    def test_a_failing_record_is_read(self) -> None:
        found = scribe_eval.keyword_facts(spans.segment("Ran the tests: 2 failing."))
        self.assertEqual({scribe.Fact("test", 1, "bad")}, set(found))

    def test_one_label_per_type_and_span(self) -> None:
        found = scribe_eval.keyword_facts(
            spans.segment("Waiting on the owner; no reply yet.")
        )
        self.assertEqual({scribe.Fact("wait", 1, "bad")}, set(found))

    def test_quiet_text_yields_nothing(self) -> None:
        self.assertEqual(
            (), scribe_eval.keyword_facts(spans.segment("Added the README line."))
        )


class ScoreLinesTest(unittest.TestCase):
    LINES: ClassVar[list[dict[str, object]]] = [
        {
            "id": "L001",
            "text": "Ran the tests: 2 failing.",
            "facts": [{"t": "test", "s": 1, "v": "bad"}],
        }
    ]

    def test_a_reply_is_scored_against_the_label(self) -> None:
        rows = scribe_eval.score_lines(
            self.LINES, lambda prompt: '[{"t": "test", "s": 1, "v": "bad"}]'
        )
        self.assertEqual(1, len(rows))
        self.assertEqual((scribe.Fact("test", 1, "bad"),), rows[0]["predicted"])
        self.assertFalse(rows[0]["fallback"])

    def test_prose_is_a_fallback(self) -> None:
        rows = scribe_eval.score_lines(self.LINES, lambda prompt: "looks failing")
        self.assertTrue(rows[0]["fallback"])
        self.assertEqual((), rows[0]["predicted"])

    def test_a_dead_endpoint_is_a_fallback(self) -> None:
        def refuse(prompt: str) -> str:
            raise OSError("connection refused")

        rows = scribe_eval.score_lines(self.LINES, refuse)
        self.assertTrue(rows[0]["fallback"])
        result = scribe_eval.measure(rows)
        self.assertEqual("failed run", result["verdict"])

    def test_the_prompt_carries_the_spans(self) -> None:
        seen: list[str] = []
        scribe_eval.score_lines(self.LINES, lambda prompt: seen.append(prompt) or "[]")
        self.assertIn("[1] Ran the tests: 2 failing.", seen[0])


class LabeledLinesTest(unittest.TestCase):
    def test_the_fixture_has_one_hundred_labeled_lines(self) -> None:
        data = json.loads(LABELED.read_text(encoding="utf-8"))
        lines = data["lines"]
        self.assertEqual(100, len(lines))

    def test_every_label_lands_on_a_real_span_in_the_grammar(self) -> None:
        data = json.loads(LABELED.read_text(encoding="utf-8"))
        for line in data["lines"]:
            turn_spans = spans.segment(line["text"])
            self.assertTrue(turn_spans, line["id"])
            reply = json.dumps(line["facts"])
            parsed = scribe.parse_reply(reply, len(turn_spans))
            self.assertIsNotNone(parsed, line["id"])

    def test_labels_are_never_duplicated_on_one_line(self) -> None:
        data = json.loads(LABELED.read_text(encoding="utf-8"))
        for line in data["lines"]:
            keys = {(fact["t"], fact["s"]) for fact in line["facts"]}
            self.assertEqual(len(line["facts"]), len(keys), line["id"])


if __name__ == "__main__":
    unittest.main()
