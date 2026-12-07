"""Segmentation: line boundaries, 1-based ids, the cap and the merged tail.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-entity/tests
"""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "lib"))

import spans


class SpansTest(unittest.TestCase):
    def test_ids_start_at_one(self) -> None:
        found = spans.segment("first line\nsecond line")
        self.assertEqual([1, 2], [span.id for span in found])
        self.assertEqual(["first line", "second line"], [span.text for span in found])

    def test_blank_lines_are_dropped(self) -> None:
        found = spans.segment("  one  \n\n\n two \n   \n")
        self.assertEqual(["one", "two"], [span.text for span in found])

    def test_empty_text_has_no_spans(self) -> None:
        self.assertEqual((), spans.segment(""))
        self.assertEqual((), spans.segment("\n\n  \n"))

    def test_zero_max_spans_has_no_spans(self) -> None:
        self.assertEqual((), spans.segment("one line", max_spans=0))

    def test_one_line_keeps_its_text(self) -> None:
        found = spans.segment("single line", max_spans=1)
        self.assertEqual(("single line",), tuple(span.text for span in found))

    def test_long_line_is_cut_with_the_marker(self) -> None:
        found = spans.segment("x" * (spans.MAX_SPAN_CHARS + 50))
        self.assertEqual(1, len(found))
        self.assertEqual(spans.MAX_SPAN_CHARS, len(found[0].text))
        self.assertTrue(found[0].text.endswith(spans.CUT))

    def test_over_the_cap_the_tail_is_merged_into_the_last_span(self) -> None:
        lines = [f"line {number}" for number in range(1, 51)]
        found = spans.segment("\n".join(lines))
        self.assertEqual(spans.MAX_SPANS, len(found))
        self.assertEqual(f"line {spans.MAX_SPANS - 1}", found[-2].text)
        merged = found[-1].text
        self.assertEqual(spans.MAX_SPANS, found[-1].id)
        self.assertIn(f"line {spans.MAX_SPANS} ", merged)
        self.assertIn("line 50", merged)
        self.assertEqual(
            list(range(1, spans.MAX_SPANS + 1)), [span.id for span in found]
        )

    def test_exactly_the_cap_keeps_every_line(self) -> None:
        lines = [f"line {number}" for number in range(1, spans.MAX_SPANS + 1)]
        found = spans.segment("\n".join(lines))
        self.assertEqual(spans.MAX_SPANS, len(found))
        self.assertEqual(f"line {spans.MAX_SPANS}", found[-1].text)

    def test_span_is_frozen(self) -> None:
        found = spans.segment("one")
        with self.assertRaises(AttributeError):
            found[0].text = "changed"  # type: ignore[misc]


if __name__ == "__main__":
    unittest.main()
