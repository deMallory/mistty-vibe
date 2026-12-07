"""Rows for lib/claims.py. Stdlib only: python3 -m unittest discover tests"""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

PLUGIN = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PLUGIN / "lib"))

import claims  # noqa: E402


class Numbers(unittest.TestCase):
    def test_a_ratio_and_a_thousands_count_are_read_in_text_order(self) -> None:
        self.assertEqual(
            claims.numbers("Suite: 42/42 passed, 1,405 assertions, 0 skipped."),
            ["42/42", "1,405"],
        )

    def test_a_plain_integer_is_not_a_cited_number(self) -> None:
        self.assertEqual(
            claims.numbers("3 files changed, 12 insertions, 4 deletions"), []
        )

    def test_a_date_and_a_fraction_of_a_path_are_not_ratios(self) -> None:
        self.assertEqual(claims.numbers("Ran on 2026/12/06 in docs/12/notes.md"), [])

    def test_one_number_counted_twice_is_cited_once(self) -> None:
        self.assertEqual(claims.numbers("42/42 here and 42/42 there"), ["42/42"])

    def test_the_cap_bounds_what_one_answer_can_carry(self) -> None:
        text = " ".join(
            f"{index}/{index}" for index in range(1, claims.MAX_TOKENS + 40)
        )
        self.assertEqual(len(claims.numbers(text)), claims.MAX_TOKENS)


class Shas(unittest.TestCase):
    def test_a_commit_sha_is_read_in_lower_case(self) -> None:
        self.assertEqual(
            claims.shas("Landed in 512CDDE and 1cd9164."), ["512cdde", "1cd9164"]
        )

    def test_a_bare_number_and_a_hex_word_are_not_shas(self) -> None:
        self.assertEqual(
            claims.shas("generation 0000000000008253, a decade, faced"), []
        )

    def test_a_forty_character_sha_is_read_and_a_longer_run_is_not(self) -> None:
        full = "a" * 33 + "0123456"
        self.assertEqual(claims.shas(full), [full])
        self.assertEqual(claims.shas(full + "7"), [])


class Sides(unittest.TestCase):
    def test_the_claim_side_reads_the_answer_and_the_seen_side_joins_the_tool_texts(
        self,
    ) -> None:
        numbers, shas = claims.claimed("Tests passed: 42/42 at 512cdde.")
        self.assertEqual((numbers, shas), (["42/42"], ["512cdde"]))

        seen_numbers, seen_shas = claims.seen([
            '{"command": "pytest -q"}',
            '{"stdout": "42/42 passed at 512cdde"}',
        ])
        self.assertEqual((seen_numbers, seen_shas), (["42/42"], ["512cdde"]))

    def test_a_turn_that_saw_nothing_has_seen_nothing(self) -> None:
        self.assertEqual(claims.seen([]), ([], []))


class Mutation(unittest.TestCase):
    def test_a_complete_line_gives_the_five_keys(self) -> None:
        text = (
            "Done.\n\nmutation: broke=pytest -k cache red=2 failed revert=512cdde "
            "green=42/42 passed diff=clean\n"
        )
        self.assertEqual(
            claims.mutation_line(text),
            {
                "broke": "pytest -k cache",
                "red": "2 failed",
                "revert": "512cdde",
                "green": "42/42 passed",
                "diff": "clean",
            },
        )

    def test_a_line_missing_a_key_is_no_record(self) -> None:
        self.assertIsNone(
            claims.mutation_line(
                "mutation: broke=pytest red=2 failed revert=512cdde green=42/42"
            )
        )

    def test_an_empty_value_is_no_record(self) -> None:
        self.assertIsNone(
            claims.mutation_line(
                "mutation: broke= red=2 failed revert=512cdde green=1 diff=clean"
            )
        )

    def test_an_answer_without_the_line_is_no_record(self) -> None:
        self.assertIsNone(claims.mutation_line("Fixed. Tests pass."))


class Causes(unittest.TestCase):
    def test_a_sentence_that_explains_a_behaviour_is_flagged(self) -> None:
        self.assertEqual(
            claims.causal_claim(
                "The suite is green now. The suite failed because the parser dropped "
                "trailing newlines."
            ),
            "The suite failed because the parser dropped trailing newlines.",
        )

    def test_a_sentence_without_a_behaviour_is_not_flagged(self) -> None:
        self.assertIsNone(
            claims.causal_claim(
                "I could not run the tests because the database is down."
            )
        )

    def test_a_denied_cause_is_not_flagged(self) -> None:
        self.assertIsNone(
            claims.causal_claim("The build did not fail because of the stale lock.")
        )

    def test_the_flag_is_one_sentence_and_bounded(self) -> None:
        flagged = claims.causal_claim("It crashed because " + "x " * 400)
        self.assertEqual(len(flagged or ""), claims.MAX_CAUSE_CHARS)


class Fixes(unittest.TestCase):
    def test_a_verified_fix_is_a_fix_claim(self) -> None:
        for text in [
            "The fix is verified by the new test.",
            "I verified the fix against the reproduction.",
            "Fixed and verified.",
            "The regression test proves the fix.",
        ]:
            self.assertTrue(claims.claims_fix(text), text)

    def test_a_plain_fix_and_a_test_tally_are_not_fix_claims(self) -> None:
        for text in [
            "Fixed the parser.",
            "Tests pass: 42/42.",
            "The ticket is closed.",
        ]:
            self.assertFalse(claims.claims_fix(text), text)


if __name__ == "__main__":
    unittest.main()
