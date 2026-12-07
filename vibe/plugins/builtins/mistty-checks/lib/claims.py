"""The parsers the turn check reads a final answer with.

Pure functions over text: no event, no clock, no file, so every shape they
read has a row of its own in tests/test_claims.py, and the false-positive
rate C-40 kills the slice on is measured on these rows and not on a live turn.
"""

from __future__ import annotations

from collections.abc import Iterable
import re

# One answer cites a handful of numbers and shas, never hundreds: the cap
# keeps a runaway answer from filling the record it is compared against.
MAX_TOKENS = 200

# A ratio ("42/42") and a thousands count ("1,405") are what an answer cites.
# A plain integer is too common in prose to read as a claim.
RATIO = re.compile(r"(?<![\w/])(\d+/\d+)(?![\w/])")
THOUSANDS = re.compile(r"\b(\d{1,3}(?:,\d{3})+)\b")

# A commit sha: 7 to 40 hex digits with at least one digit and one letter, so
# a bare number and a word are both left alone. The lookarounds, not word
# boundaries, so a longer hex run is not read as its own 40-digit window.
SHA = re.compile(
    r"(?i)(?<![0-9a-f])(?=[0-9a-f]*[0-9])(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}(?![0-9a-f])"
)

MUTATION_KEYS = ("broke", "red", "revert", "green", "diff")
MUTATION_LINE = re.compile(r"(?im)^[ \t]*mutation:[ \t]*(.+)$")
MUTATION_KEY = re.compile(r"(?i)\b(broke|red|revert|green|diff)=")

# A cause an answer gives for how the code behaved. The cause marker alone is
# too common ("I could not run them because the database is down"), so the
# same sentence must also name a behaviour.
CAUSE = re.compile(
    r"""(?ix)\b(?:
        because | caused\s+by | due\s+to | led\s+to
      | results?\s+from | the\s+reason\s+(?:is|was) | which\s+is\s+why
    )\b"""
)
BEHAVIOUR = re.compile(
    r"""(?ix)\b(?:
        fail\w* | pass\w* | error\w* | crash\w* | break\w* | broke
      | work\w* | regression\w* | bug\w* | race\w* | leak\w*
      | timeout\w* | hangs? | hanging | slow\w*
      | dropped | drops | truncat\w*
    )\b"""
)
DENIED_CAUSE = re.compile(r"(?i)\b(?:not|never|cannot|can't|no\s+evidence)\b")
MAX_CAUSE_CHARS = 200

# A claim that a fix is verified, in the shapes a final answer uses. A plain
# "fixed" is not one: the verdict has to say the fix was checked.
FIX_CLAIM = re.compile(
    r"""(?ix)
        \b(?:fix|bug|regression|patch|defect)\b[^.!?\n]{0,80}?(?:verified|proven|confirmed|proves?)\b
      | \b(?:verified|confirmed|proven|proves?)\b[^.!?\n]{0,40}?\b(?:fix|bug|regression|patch)\b
      | \bfix(?:ed)?\s+and\s+(?:verified|proven|confirmed)\b
      | \bfix\s+(?:works|holds)\b"""
)

SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")


def _unique(values: Iterable[str]) -> list[str]:
    """The values in order, each once, under the record's cap."""
    kept: list[str] = []
    for value in values:
        if value not in kept:
            kept.append(value)
    return kept[:MAX_TOKENS]


def numbers(text: str) -> list[str]:
    """The ratios and thousands counts in the text, in the order they appear."""
    hits = [
        (match.start(), match.group(1))
        for pattern in (RATIO, THOUSANDS)
        for match in pattern.finditer(text)
    ]
    return _unique(value for _, value in sorted(hits))


def shas(text: str) -> list[str]:
    """The commit shas in the text, lower case, so a cited sha matches either case."""
    return _unique(match.group(0).lower() for match in SHA.finditer(text))


def claimed(text: str) -> tuple[list[str], list[str]]:
    """The numbers and the shas one final answer cites."""
    return numbers(text), shas(text)


def seen(texts: Iterable[str]) -> tuple[list[str], list[str]]:
    """The numbers and the shas a turn's tool input and output carried."""
    joined = "\n".join(texts)
    return numbers(joined), shas(joined)


def mutation_line(text: str) -> dict[str, str] | None:
    """The five keys of one `mutation:` line, or None when one is missing or empty."""
    match = MUTATION_LINE.search(text)
    if match is None:
        return None
    body = match.group(1)
    marks = list(MUTATION_KEY.finditer(body))
    found: dict[str, str] = {}
    for index, mark in enumerate(marks):
        stop = marks[index + 1].start() if index + 1 < len(marks) else len(body)
        found.setdefault(mark.group(1).lower(), body[mark.end() : stop].strip())
    if any(not found.get(key) for key in MUTATION_KEYS):
        return None
    return {key: found[key] for key in MUTATION_KEYS}


def causal_claim(text: str) -> str | None:
    """The first sentence that explains a behaviour with a cause, or None."""
    for sentence in SENTENCE.split(text):
        line = " ".join(sentence.split())
        cause = CAUSE.search(line)
        if cause is None or BEHAVIOUR.search(line) is None:
            continue
        if DENIED_CAUSE.search(line[max(0, cause.start() - 40) : cause.start()]):
            continue
        return line[:MAX_CAUSE_CHARS]
    return None


def claims_fix(text: str) -> bool:
    """Whether the answer says a fix was verified, not merely made."""
    return FIX_CLAIM.search(text) is not None
