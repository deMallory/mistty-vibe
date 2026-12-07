"""The turn split into numbered spans. Stdlib only.

The Scribe returns facts that address the turn by span id, never by quoting
it, so the segmentation is the contract between the prompt, the strict parser
and the keyword baseline. Lines define the boundaries: blank lines are
dropped, each line keeps its own id, and a turn longer than MAX_SPANS keeps the
first spans and merges the rest into the last one, so every id in a reply is
checkable against the spans that were sent. Ids start at 1, so 0 is never a
valid label.
"""

from __future__ import annotations

from dataclasses import dataclass

MAX_SPANS = 40
MAX_SPAN_CHARS = 600
CUT = "..."


@dataclass(frozen=True)
class Span:
    """One numbered line of the turn."""

    id: int
    text: str


def _cut(line: str) -> str:
    return (
        line if len(line) <= MAX_SPAN_CHARS else line[: MAX_SPAN_CHARS - len(CUT)] + CUT
    )


def segment(text: str, max_spans: int = MAX_SPANS) -> tuple[Span, ...]:
    """The turn's spans, 1-based, blank lines dropped, the tail merged."""
    if max_spans < 1:
        return ()
    lines = [_cut(line.strip()) for line in text.splitlines()]
    kept = [line for line in lines if line]
    if not kept:
        return ()
    if len(kept) > max_spans:
        head = kept[: max_spans - 1]
        tail = _cut(" ".join(kept[max_spans - 1 :]))
        kept = [*head, tail]
    return tuple(Span(index, line) for index, line in enumerate(kept, start=1))
