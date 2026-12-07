"""The hand-run scorer for G9a's kill lines. Stdlib only.

Not a unit test: a file whose name does not start with test_ is skipped by
discovery. Run it from the repo root with an endpoint configured:

    python3 vibe/plugins/builtins/mistty-entity/tests/scribe_eval.py \
        --lines vibe/plugins/builtins/mistty-entity/fixtures/labeled-lines.json \
        --url <endpoint> --name mistral-small-latest

It prints one JSON object: micro-precision and recall for the Scribe and for
the keyword baseline, the point deltas, the fallback rate, the same numbers on
the after-compaction subset, and the verdict. The ladder reads the keyword
clause on recall after compaction [lab docs/Session Governor Swarm.md:42]; the
lab spec reads it on precision [s6-scribe-eval-protocol.md:287], so both are
printed and the admin records which reading the run used.

A run with no predicted fact on any line has undefined precision and is
recorded as a failed run, never as a pass [s6-scribe-eval-protocol.md:290-292].
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
import json
from pathlib import Path
import re
import sys
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "_shared"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))

from api_key import api_key
import entity_config
import entity_model
import scribe
import spans

PRECISION_FLOOR = 0.8
DRAW_POINTS = 5.0

# The comparator: a fixed keyword extractor over the same spans, one label per
# (type, span), first rule wins. Ordered so a passing record is read before a
# failing one, because "0 failures" carries both words.
KEYWORDS: tuple[tuple[re.Pattern[str], str, str | None], ...] = (
    (re.compile(r"\b(pass(?:es|ed|ing)?|green|0 failures)\b", re.I), "test", "ok"),
    (
        re.compile(r"\b(fail(?:s|ed|ing|ure|ures)?|traceback|assertionerror)\b", re.I),
        "test",
        "bad",
    ),
    (
        re.compile(
            r"\b(waiting|blocked on|await(?:s|ing)?|no reply|unanswered|pending)\b",
            re.I,
        ),
        "wait",
        "bad",
    ),
    (
        re.compile(
            r"\b(unverified|no evidence|not evidenced|no test run|no tests? ran|unsupported)\b",
            re.I,
        ),
        "claim",
        "bad",
    ),
    (
        re.compile(
            r"\b(risk|danger|data loss|force push|rm -rf|rewrites history)\b", re.I
        ),
        "risk",
        None,
    ),
)


def keyword_facts(turn_spans: tuple[spans.Span, ...]) -> tuple[scribe.Fact, ...]:
    """The keyword baseline's facts for one segmented turn."""
    found: list[scribe.Fact] = []
    for span in turn_spans:
        taken: set[str] = set()
        for pattern, kind, value in KEYWORDS:
            if kind in taken or not pattern.search(span.text):
                continue
            taken.add(kind)
            found.append(scribe.Fact(kind, span.id, value))
    return tuple(found)


def _keys(facts: tuple[scribe.Fact, ...]) -> set[tuple[str, int, str | None]]:
    return {(fact.t, fact.s, fact.v) for fact in facts}


def measure(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """The scored result for one run, from rows of predicted and labeled facts.

    A row is {"id", "after_compaction", "predicted": tuple[Fact],
    "labeled": tuple[Fact]}. Micro-precision counts every predicted fact
    against every label: a predicted fact matches only when type, span and
    value all equal the label's [s6-scribe-eval-protocol.md:285].
    """
    scribe_predicted = 0
    labeled_total = 0
    scribe_matched = 0
    keyword_predicted = 0
    keyword_matched = 0
    compaction = {"lines": 0, "labeled": 0, "scribe_matched": 0, "keyword_matched": 0}
    for row in rows:
        predicted = row["predicted"]
        labeled = row["labeled"]
        keyword = row["keyword"]
        common = _keys(predicted) & _keys(labeled)
        scribe_predicted += len(_keys(predicted))
        labeled_total += len(_keys(labeled))
        scribe_matched += len(common)
        keyword_predicted += len(_keys(keyword))
        keyword_matched += len(_keys(keyword) & _keys(labeled))
        if row.get("after_compaction"):
            compaction["lines"] += 1
            compaction["labeled"] += len(_keys(labeled))
            compaction["scribe_matched"] += len(common)
            compaction["keyword_matched"] += len(_keys(keyword) & _keys(labeled))
    result: dict[str, Any] = {
        "lines": len(rows),
        "fallback_count": sum(1 for row in rows if row.get("fallback")),
        "scribe": {
            "predicted": scribe_predicted,
            "labeled": labeled_total,
            "matched": scribe_matched,
            "precision": _ratio(scribe_matched, scribe_predicted),
            "recall": _ratio(scribe_matched, labeled_total),
        },
        "keyword": {
            "predicted": keyword_predicted,
            "labeled": labeled_total,
            "matched": keyword_matched,
            "precision": _ratio(keyword_matched, keyword_predicted),
            "recall": _ratio(keyword_matched, labeled_total),
        },
        "after_compaction": None,
        "keyword_recall_after_compaction_points": None,
        "verdict": "",
    }
    result["fallback_rate"] = _ratio(result["fallback_count"], len(rows))
    result["precision_delta_points"] = _points(
        result["scribe"]["precision"], result["keyword"]["precision"]
    )
    result["recall_delta_points"] = _points(
        result["scribe"]["recall"], result["keyword"]["recall"]
    )
    if compaction["labeled"]:
        scribe_recall = _ratio(compaction["scribe_matched"], compaction["labeled"])
        keyword_recall = _ratio(compaction["keyword_matched"], compaction["labeled"])
        result["after_compaction"] = {
            "lines": compaction["lines"],
            "labeled": compaction["labeled"],
            "scribe_recall": scribe_recall,
            "keyword_recall": keyword_recall,
            "recall_delta_points": _points(scribe_recall, keyword_recall),
        }
        result["keyword_recall_after_compaction_points"] = (
            round(keyword_recall * 100, 2) if keyword_recall is not None else None
        )
    result["verdict"] = verdict(result)
    return result


def _ratio(part: int, whole: int) -> float | None:
    if whole <= 0:
        return None
    return round(part / whole, 4)


def _points(scribe_value: float | None, keyword_value: float | None) -> float | None:
    if scribe_value is None or keyword_value is None:
        return None
    return round((scribe_value - keyword_value) * 100, 2)


def verdict(result: dict[str, Any]) -> str:
    """kill, draw, pass, or a failed run when nothing was predicted."""
    if not result["scribe"]["predicted"]:
        return "failed run"
    precision = result["scribe"]["precision"]
    if precision is None or precision < PRECISION_FLOOR:
        return "kill"
    subset = result["after_compaction"]
    delta = subset["recall_delta_points"] if subset else result["recall_delta_points"]
    if delta is not None and delta <= DRAW_POINTS:
        return "draw"
    return "pass"


def score_lines(
    lines: list[dict[str, Any]],
    complete: Callable[[str], str],
    fallback_on_error: bool = True,
) -> list[dict[str, Any]]:
    """One row per labeled line: the Scribe's facts, the baseline's, the label."""
    rows: list[dict[str, Any]] = []
    for line in lines:
        turn_spans = spans.segment(line["text"])
        predicted: tuple[scribe.Fact, ...] = ()
        fallback = False
        try:
            reply = complete(scribe.render_prompt(turn_spans))
        except Exception:
            if not fallback_on_error:
                raise
            fallback = True
            reply = ""
        else:
            parsed = scribe.parse_reply(reply, len(turn_spans))
            if parsed is None:
                fallback = True
            else:
                predicted = parsed
        rows.append({
            "id": line["id"],
            "after_compaction": bool(line.get("after_compaction")),
            "predicted": predicted,
            "keyword": keyword_facts(turn_spans),
            "labeled": _label_facts(line["facts"]),
            "fallback": fallback,
        })
    return rows


def _label_facts(raw: list[dict[str, Any]]) -> tuple[scribe.Fact, ...]:
    facts: list[scribe.Fact] = []
    for item in raw:
        value = item.get("v")
        facts.append(
            scribe.Fact(
                str(item["t"]),
                int(item["s"]),
                str(value) if value is not None else None,
            )
        )
    return tuple(facts)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Score the Scribe against its labels.")
    parser.add_argument("--lines", required=True, type=Path)
    parser.add_argument("--url", required=True)
    parser.add_argument("--name", default=entity_config.DEFAULT_NAME)
    parser.add_argument("--key-env", default=None, dest="key_env")
    parser.add_argument("--timeout", type=float, default=30.0)
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    data = json.loads(args.lines.read_text(encoding="utf-8"))
    lines = data["lines"] if isinstance(data, dict) else data

    def complete(prompt: str) -> str:
        return entity_model.chat_complete(
            url=args.url,
            name=args.name,
            prompt=prompt,
            timeout_s=args.timeout,
            api_key=api_key(args.key_env),
        )

    result = measure(score_lines(lines, complete))
    result["reading"] = "recall_after_compaction"
    sys.stdout.write(json.dumps(result, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
