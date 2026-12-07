"""Judge-marked corpus rules (MTY-1208, port of 2.x _judge.py).

A corpus rule carries judge fields when it is marked for model-based
enforcement. This module selects and validates those marks. It never calls a
model and never denies anything: the marks are data for whatever surface
consumes them. Marks are validated in corpus order and at most
``MAX_TURN_END_RULES`` turn-end rules are returned; an overflow mark is
skipped with a warning; the corpus author decides what to mark.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
import logging
from pathlib import Path

from corpus import CorpusRule, load_corpus

logger = logging.getLogger(__name__)

TURN_END = "turn-end"
PRE_TOOL = "pre-tool"
ENFORCEMENTS = (TURN_END, PRE_TOOL)
MAX_TURN_END_RULES = 8


@dataclass
class JudgeRule:
    """One validated judge mark: what the judge checks and where it bites."""

    rule_id: str
    enforcement: str
    policy: str
    pretool_trigger: str | None = None
    source_path: Path = field(default_factory=lambda: Path("rules.md"))


def judge_rules_from(rules: list[CorpusRule]) -> list[JudgeRule]:
    """Select and validate the judge marks from parsed corpus rules."""
    return list(_validated_judge_marks(rules))


def _validated_judge_marks(rules: list[CorpusRule]) -> tuple[JudgeRule, ...]:
    marks: list[JudgeRule] = []
    turn_end_count = 0
    for rule in rules:
        if rule.judge_enforcement is None:
            continue
        if rule.judge_enforcement not in ENFORCEMENTS:
            logger.warning(
                "Rule %s has an unknown Judge_Enforcement %r; skipping",
                rule.rule_id,
                rule.judge_enforcement,
            )
            continue
        if not rule.judge_policy:
            logger.warning(
                "Rule %s is marked %s without a Judge_Policy; skipping",
                rule.rule_id,
                rule.judge_enforcement,
            )
            continue
        if rule.judge_enforcement == PRE_TOOL and not rule.judge_pretool_trigger:
            logger.warning(
                "Rule %s is marked pre-tool without a Judge_Pretool_Trigger; skipping",
                rule.rule_id,
            )
            continue
        if rule.judge_enforcement == TURN_END:
            turn_end_count += 1
            if turn_end_count > MAX_TURN_END_RULES:
                logger.warning(
                    "Rule %s exceeds the %d turn-end judge cap; skipping",
                    rule.rule_id,
                    MAX_TURN_END_RULES,
                )
                continue
        marks.append(
            JudgeRule(
                rule_id=rule.rule_id,
                enforcement=rule.judge_enforcement,
                policy=rule.judge_policy,
                pretool_trigger=rule.judge_pretool_trigger,
                source_path=rule.source_path,
            )
        )
    return tuple(marks)


@lru_cache(maxsize=1)
def _shipped_judge_marks() -> tuple[JudgeRule, ...]:
    return _validated_judge_marks(load_corpus())


def judge_rules() -> list[JudgeRule]:
    """The shipped corpus's judge marks, loaded once per process."""
    return list(_shipped_judge_marks())
