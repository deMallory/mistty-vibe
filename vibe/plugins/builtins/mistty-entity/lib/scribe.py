"""The Scribe job: one prompt, one strict parse. Stdlib only.

The prompt renders the turn's spans with their ids and asks for one JSON array
of facts and nothing else: ``t`` one of claim, test, risk, wait, ``s`` the span
id the fact comes from and ``v`` ok or bad, with no value for a risk. A risk
that arrives with a value is accepted and the value dropped, because the
grammar this shape comes from admits a value on every fact.

The reply is bound by the strict parser, not by the endpoint. Anything that is
not exactly that array is a grammar fallback: it scores as no facts and is
recorded as one. Whether the configured endpoint also binds decoding is
provider-side and is not assumed here.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any

TYPES = ("claim", "test", "risk", "wait")
VALUES = ("ok", "bad")
NO_VALUE = "risk"

PROMPT_HEADER = """\
You read one finished agent turn and return the facts it evidences.
Reply with one JSON array and nothing else, no prose and no keys beyond these.
Each fact is an object with "t", "s" and, except for a risk, "v".
"t" is one of claim, test, risk, wait. "s" is the number of the span the fact
comes from. "v" is ok or bad: a claim with bad is a claim the span does not
evidence, a test with bad is a failing record, a wait with bad is unresolved, a
risk carries no value. Return [] when the turn evidences nothing.
## Spans
"""


@dataclass(frozen=True)
class Fact:
    """One typed fact, addressed by span id, never by quoted text."""

    t: str
    s: int
    v: str | None = None

    def as_dict(self) -> dict[str, Any]:
        """The record's shape: the grammar's own keys, no extras."""
        fact: dict[str, Any] = {"t": self.t, "s": self.s}
        if self.v is not None:
            fact["v"] = self.v
        return fact


def render_prompt(turn_spans: tuple[Any, ...]) -> str:
    """The prompt for one turn: the header, then every span with its id."""
    lines = [PROMPT_HEADER.rstrip("\n")]
    lines.extend(f"[{span.id}] {span.text}" for span in turn_spans)
    return "\n".join(lines) + "\n"


def _fact(item: object, span_count: int) -> Fact | None:  # noqa: PLR0911
    """One parsed fact, or None when the item breaks the grammar."""
    if not isinstance(item, dict):
        return None
    kind = item.get("t")
    index = item.get("s")
    if kind not in TYPES:
        return None
    if not isinstance(index, int) or isinstance(index, bool):
        return None
    if not 1 <= index <= span_count:
        return None
    if kind == NO_VALUE:
        # The cited grammar admits a value on every fact, so a risk may carry
        # one: drop it rather than count the reply as a grammar fallback.
        if set(item) not in ({"t", "s"}, {"t", "s", "v"}):
            return None
        if "v" in item and item["v"] not in VALUES:
            return None
        return Fact(kind, index)
    value = item.get("v")
    if set(item) != {"t", "s", "v"} or value not in VALUES:
        return None
    return Fact(kind, index, value)


def parse_reply(text: str, span_count: int) -> tuple[Fact, ...] | None:
    """The reply's facts, or None when it is not exactly the grammar's array.

    None is the grammar fallback: no facts, one recorded fallback, never a
    raised error. A repeated (type, span) pair is a broken array.
    """
    stripped = text.strip()
    if not stripped.startswith("[") or not stripped.endswith("]"):
        return None
    try:
        raw = json.loads(stripped)
    except ValueError:
        return None
    if not isinstance(raw, list):
        return None
    facts: list[Fact] = []
    seen: set[tuple[str, int]] = set()
    for item in raw:
        fact = _fact(item, span_count)
        if fact is None:
            return None
        key = (fact.t, fact.s)
        if key in seen:
            return None
        seen.add(key)
        facts.append(fact)
    return tuple(facts)
