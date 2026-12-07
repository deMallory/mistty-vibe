"""In-memory retention cap for large tool outputs (MTY-1251).

The harness keeps the full text in the session store; the adapter's in-memory
copy of the history keeps only a head and a tail slice once an effect's text
crosses ``retained_output_chars``, so a long session's app-server memory stays
flat once the cap is reached. Ported from the 2.x
``vibe/app_server/_output_retention.py``, sliced at projection time instead of
per stream chunk: 3.x materializes the projected history through the adapter,
so one slice per entry is the same bound.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from vibe.app_server.models import (
    CompletedEffectState,
    EffectState,
    FailedEffectState,
    PublicEffectEntry,
    PublicHistoryEntry,
    PublicSessionState,
    RunningEffectState,
)
from vibe.core.config.models import OutputRetentionConfig

__all__ = [
    "DEFAULT_OUTPUT_RETENTION_LIMITS",
    "OMISSION_MARKER",
    "OutputRetentionLimits",
    "output_retention_limits",
    "retained_effect_entry",
    "retained_output_slice",
    "with_retained_history",
]

RETAINED_OUTPUT_CHARS: Final = 100_000
RETAINED_HEAD_CHARS: Final = 65_536
RETAINED_TAIL_CHARS: Final = 32_768

OMISSION_MARKER: Final = (
    "\n… [{omitted} characters omitted; the session store keeps the full text] …\n"
)


@dataclass(frozen=True, slots=True)
class OutputRetentionLimits:
    """The caps one projection enforces; defaults reproduce the 2.x caps."""

    retained_output_chars: int = RETAINED_OUTPUT_CHARS
    retained_head_chars: int = RETAINED_HEAD_CHARS
    retained_tail_chars: int = RETAINED_TAIL_CHARS


DEFAULT_OUTPUT_RETENTION_LIMITS: Final = OutputRetentionLimits()


def output_retention_limits(config: OutputRetentionConfig) -> OutputRetentionLimits:
    """The limits the ``[output_retention]`` config section selects."""
    return OutputRetentionLimits(
        retained_output_chars=config.retained_output_chars,
        retained_head_chars=config.retained_head_chars,
        retained_tail_chars=config.retained_tail_chars,
    )


def retained_output_slice(
    text: str,
    *,
    marker: str = OMISSION_MARKER,
    limits: OutputRetentionLimits = DEFAULT_OUTPUT_RETENTION_LIMITS,
) -> tuple[str, bool]:
    """The slice one complete text retains, and whether the cap tripped."""
    if len(text) <= limits.retained_output_chars:
        return text, False
    head = text[: limits.retained_head_chars]
    tail = text[-limits.retained_tail_chars :]
    omitted = max(len(text) - len(head) - len(tail), 0)
    return f"{head}{marker.format(omitted=omitted)}{tail}", True


def retained_effect_entry(
    entry: PublicHistoryEntry,
    limits: OutputRetentionLimits = DEFAULT_OUTPUT_RETENTION_LIMITS,
) -> PublicHistoryEntry:
    """Bound the text an effect entry holds in memory to its retained slice."""
    if not isinstance(entry, PublicEffectEntry):
        return entry
    state = retained_effect_state(entry.state, limits)
    if state is entry.state:
        return entry
    return entry.model_copy(update={"state": state})


def with_retained_history(
    state: PublicSessionState,
    limits: OutputRetentionLimits = DEFAULT_OUTPUT_RETENTION_LIMITS,
) -> PublicSessionState:
    """Cap every history entry's held text; the store keeps the full text."""
    history = state.history
    if not history:
        return state
    retained = [retained_effect_entry(entry, limits) for entry in history]
    if all(new is old for new, old in zip(retained, history, strict=True)):
        return state
    return state.model_copy(update={"history": retained})


def retained_effect_state(
    state: EffectState, limits: OutputRetentionLimits
) -> EffectState:
    match state:
        case CompletedEffectState() | FailedEffectState() | RunningEffectState():
            sliced, capped = retained_output_slice(state.output_text, limits=limits)
            if not capped:
                return state
            return state.model_copy(update={"output_text": sliced})
        case _:
            return state
