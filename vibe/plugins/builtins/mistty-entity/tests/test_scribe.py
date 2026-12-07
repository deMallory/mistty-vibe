"""The Scribe prompt and the strict parse: the grammar is the parser, not the endpoint.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-entity/tests
"""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "lib"))

import scribe
import spans


def parsed(text: str, span_count: int = 3) -> tuple[scribe.Fact, ...] | None:
    return scribe.parse_reply(text, span_count)


class PromptTest(unittest.TestCase):
    def test_every_span_is_numbered(self) -> None:
        prompt = scribe.render_prompt(spans.segment("first line\nsecond line"))
        self.assertIn("[1] first line", prompt)
        self.assertIn("[2] second line", prompt)
        self.assertTrue(prompt.startswith(scribe.PROMPT_HEADER.splitlines()[0]))
        self.assertTrue(prompt.endswith("\n"))

    def test_the_shape_is_the_grammar(self) -> None:
        prompt = scribe.render_prompt(spans.segment("one"))
        for word in scribe.TYPES:
            self.assertIn(word, prompt)
        self.assertIn("one JSON array and nothing else", prompt)


class ParseTest(unittest.TestCase):
    def test_empty_array_is_no_facts(self) -> None:
        self.assertEqual((), parsed("[]"))

    def test_full_array_parses(self) -> None:
        facts = parsed('[{"t": "test", "s": 2, "v": "bad"}, {"t": "risk", "s": 3}]')
        self.assertEqual(2, len(facts or ()))
        self.assertEqual(scribe.Fact("test", 2, "bad"), facts[0])
        self.assertEqual(scribe.Fact("risk", 3), facts[1])

    def test_prose_is_a_fallback(self) -> None:
        self.assertIsNone(parsed("The turn shows one failing test."))
        self.assertIsNone(parsed('Sure: [{"t": "test", "s": 1, "v": "bad"}]'))

    def test_noise_around_the_array_is_a_fallback(self) -> None:
        self.assertIsNone(parsed('[{"t": "test", "s": 1, "v": "bad"}] hope that helps'))

    def test_unknown_type_is_a_fallback(self) -> None:
        self.assertIsNone(parsed('[{"t": "decision", "s": 1, "v": "ok"}]'))

    def test_unknown_key_is_a_fallback(self) -> None:
        self.assertIsNone(parsed('[{"t": "risk", "s": 1, "why": "x"}]'))
        self.assertIsNone(parsed('[{"t": "test", "s": 1, "v": "ok", "q": 0.9}]'))

    def test_a_risk_value_is_dropped(self) -> None:
        self.assertEqual(
            (scribe.Fact("risk", 1),), parsed('[{"t": "risk", "s": 1, "v": "ok"}]')
        )
        self.assertEqual((scribe.Fact("risk", 1),), parsed('[{"t": "risk", "s": 1}]'))

    def test_a_risk_value_outside_the_enum_is_a_fallback(self) -> None:
        self.assertIsNone(parsed('[{"t": "risk", "s": 1, "v": "maybe"}]'))
        self.assertIsNone(parsed('[{"t": "risk", "s": 1, "v": true}]'))

    def test_other_types_need_a_value(self) -> None:
        self.assertIsNone(parsed('[{"t": "test", "s": 1}]'))
        self.assertIsNone(parsed('[{"t": "wait", "s": 1, "v": "maybe"}]'))

    def test_span_ids_are_bounded(self) -> None:
        self.assertIsNone(parsed('[{"t": "test", "s": 0, "v": "ok"}]'))
        self.assertIsNone(parsed('[{"t": "test", "s": 4, "v": "ok"}]', span_count=3))
        self.assertIsNone(parsed('[{"t": "test", "s": "1", "v": "ok"}]'))
        self.assertIsNone(parsed('[{"t": "test", "s": true, "v": "ok"}]'))
        self.assertIsNone(parsed('[{"t": "test", "s": 1.5, "v": "ok"}]'))

    def test_a_repeated_pair_is_a_fallback(self) -> None:
        self.assertIsNone(
            parsed(
                '[{"t": "test", "s": 1, "v": "ok"}, {"t": "test", "s": 1, "v": "ok"}]'
            )
        )

    def test_a_different_type_on_one_span_is_allowed(self) -> None:
        facts = parsed(
            '[{"t": "test", "s": 1, "v": "bad"}, {"t": "claim", "s": 1, "v": "bad"}]'
        )
        self.assertEqual(2, len(facts or ()))

    def test_an_item_that_is_not_an_object_is_a_fallback(self) -> None:
        self.assertIsNone(parsed('["test"]'))
        self.assertIsNone(parsed("[[]]"))
        self.assertIsNone(parsed("[null]"))

    def test_a_reply_that_is_not_json_is_a_fallback(self) -> None:
        self.assertIsNone(parsed("["))
        self.assertIsNone(parsed("[{,]"))
        self.assertIsNone(parsed(""))


class FactTest(unittest.TestCase):
    def test_as_dict_keeps_the_grammar_keys(self) -> None:
        self.assertEqual(
            {"t": "test", "s": 1, "v": "ok"}, scribe.Fact("test", 1, "ok").as_dict()
        )
        self.assertEqual({"t": "risk", "s": 1}, scribe.Fact("risk", 1).as_dict())


if __name__ == "__main__":
    unittest.main()
