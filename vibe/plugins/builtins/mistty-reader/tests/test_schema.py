"""The reply schema: a valid draft passes whole, each broken one fails whole.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-reader/tests
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "lib"))

import schema

CARD = "- head: 5971d56 main, 1 staged [git status --porcelain=v2]\n- mind: idle"


def reply(**overrides: object) -> dict:
    value: dict = {
        "schema_version": "1",
        "risks": [
            {
                "text": "work is uncommitted at the turn end",
                "category": "dirty_turn_end",
                "evidence": [
                    {"card_field": "head", "source": "git status --porcelain=v2"}
                ],
            }
        ],
        "digest": "One turn, one risk, nothing answered.",
        "draft_steer": {
            "text": "Commit before the next turn.",
            "reason": "uncommitted",
        },
    }
    value.update(overrides)
    return value


class SchemaTests(unittest.TestCase):
    def test_a_full_valid_draft_passes(self) -> None:
        self.assertEqual(schema.validate(json.dumps(reply())), reply())

    def test_a_null_draft_steer_passes(self) -> None:
        self.assertIsNotNone(schema.validate(json.dumps(reply(draft_steer=None))))

    def test_no_draft_steer_key_passes(self) -> None:
        value = reply()
        value.pop("draft_steer")
        self.assertIsNotNone(schema.validate(json.dumps(value)))

    def test_no_risks_with_a_digest_passes(self) -> None:
        self.assertIsNotNone(schema.validate(json.dumps(reply(risks=[]))))

    def test_a_missing_digest_fails(self) -> None:
        value = reply()
        value.pop("digest")
        self.assertIsNone(schema.validate(json.dumps(value)))

    def test_the_schema_version_is_one(self) -> None:
        self.assertIsNone(schema.validate(json.dumps(reply(schema_version="2"))))

    def test_an_extra_top_level_key_fails(self) -> None:
        self.assertIsNone(schema.validate(json.dumps(reply(score=0.9))))

    def test_a_risk_with_no_evidence_fails(self) -> None:
        broken = reply()
        broken["risks"][0]["evidence"] = []
        self.assertIsNone(schema.validate(json.dumps(broken)))

    def test_six_risks_fail(self) -> None:
        broken = reply()
        broken["risks"] = [broken["risks"][0]] * 6
        self.assertIsNone(schema.validate(json.dumps(broken)))

    def test_a_risk_text_of_281_characters_fails(self) -> None:
        broken = reply()
        broken["risks"][0]["text"] = "x" * 281
        self.assertIsNone(schema.validate(json.dumps(broken)))

    def test_a_risk_text_of_280_characters_passes(self) -> None:
        value = reply()
        value["risks"][0]["text"] = "x" * 280
        self.assertIsNotNone(schema.validate(json.dumps(value)))

    def test_evidence_needs_both_keys(self) -> None:
        broken = reply()
        broken["risks"][0]["evidence"][0].pop("source")
        self.assertIsNone(schema.validate(json.dumps(broken)))

    def test_an_extra_evidence_key_fails(self) -> None:
        broken = reply()
        broken["risks"][0]["evidence"][0]["line"] = 4
        self.assertIsNone(schema.validate(json.dumps(broken)))

    def test_a_draft_steer_without_a_reason_fails(self) -> None:
        self.assertIsNone(
            schema.validate(json.dumps(reply(draft_steer={"text": "Commit."})))
        )

    def test_text_that_is_not_json_fails(self) -> None:
        self.assertIsNone(schema.validate("not json"))
        self.assertIsNone(schema.validate('["an", "array"]'))
        self.assertIsNone(schema.validate("{}"))

    def test_evidence_holds_checks_the_card(self) -> None:
        self.assertTrue(schema.evidence_holds(reply(), CARD))
        broken = reply()
        broken["risks"][0]["evidence"][0]["card_field"] = "the transcript"
        self.assertFalse(schema.evidence_holds(broken, CARD))

    def test_evidence_holds_checks_the_source_of_that_field(self) -> None:
        wrong_source = reply()
        wrong_source["risks"][0]["evidence"][0]["source"] = "model memory"
        self.assertFalse(schema.evidence_holds(wrong_source, CARD))
        right_source = reply()
        right_source["risks"][0]["evidence"][0] = {
            "card_field": "mind",
            "source": "listing-summary.json status.type",
        }
        card = "- mind: idle since unknown [listing-summary.json status.type]"
        self.assertTrue(schema.evidence_holds(right_source, card))

    def test_evidence_holds_needs_a_source_at_all(self) -> None:
        no_source = reply()
        no_source["risks"][0]["evidence"][0]["source"] = ""
        self.assertFalse(schema.evidence_holds(no_source, CARD))

    def test_the_request_carries_the_schema_strictly(self) -> None:
        self.assertEqual(schema.RESPONSE_FORMAT["type"], "json_schema")
        self.assertTrue(schema.RESPONSE_FORMAT["json_schema"]["strict"])
        self.assertIs(schema.RESPONSE_FORMAT["json_schema"]["schema"], schema.SCHEMA)
