"""In-memory retention of large tool outputs (MTY-1251)."""

from __future__ import annotations

from vibe.app_server._effect_models import GenericEffectDetail
from vibe.app_server._output_retention import (
    DEFAULT_OUTPUT_RETENTION_LIMITS,
    OMISSION_MARKER,
    OutputRetentionLimits,
    output_retention_limits,
    retained_effect_entry,
    retained_output_slice,
    with_retained_history,
)
from vibe.app_server.models import (
    CompletedEffectState,
    IdleSessionStatus,
    PublicEffectEntry,
    PublicEntryGenerationStatus,
    PublicMessageEntry,
    PublicSession,
    PublicSessionState,
)
from vibe.core.config.models import OutputRetentionConfig
from vibe.utils.tool_presentation import EffectCallDisplay, EffectResultDisplay

_LIMITS = OutputRetentionLimits(
    retained_output_chars=100, retained_head_chars=40, retained_tail_chars=30
)


def _effect_entry(output_text: str) -> PublicEffectEntry:
    return PublicEffectEntry(
        id="e1",
        session_id="s1",
        created_at=0,
        updated_at=0,
        generation_status=PublicEntryGenerationStatus.COMPLETED,
        title="bash",
        detail=GenericEffectDetail(
            tool_name="bash",
            display=EffectCallDisplay(summary="bash", status_text="Running bash"),
        ),
        state=CompletedEffectState(
            output_text=output_text,
            display=EffectResultDisplay(success=True, message="done"),
        ),
    )


def test_a_text_under_the_cap_is_kept_whole() -> None:
    text, capped = retained_output_slice("short", limits=_LIMITS)
    assert text == "short"
    assert not capped


def test_a_text_past_the_cap_keeps_only_head_and_tail() -> None:
    text = "H" * 40 + "M" * 60 + "T" * 30
    sliced, capped = retained_output_slice(text, limits=_LIMITS)
    assert capped
    assert sliced.startswith("H" * 40)
    assert sliced.endswith("T" * 30)
    assert "M" not in sliced
    assert OMISSION_MARKER.format(omitted=60) in sliced


def test_the_omission_marker_counts_the_dropped_middle() -> None:
    text = "a" * 150
    sliced, _ = retained_output_slice(text, limits=_LIMITS)
    assert "80 characters omitted" in sliced


def test_an_effect_entry_past_the_cap_holds_only_the_slice() -> None:
    entry = _effect_entry("x" * 250)
    retained = retained_effect_entry(entry, _LIMITS)
    assert isinstance(retained, PublicEffectEntry)
    state = retained.state
    assert isinstance(state, CompletedEffectState)
    assert len(state.output_text) < 250
    assert state.output_text.startswith("x" * 40)
    assert state.output_text.endswith("x" * 30)
    # The original entry is untouched.
    assert len(entry.state.output_text) == 250


def test_a_small_effect_entry_is_returned_as_is() -> None:
    entry = _effect_entry("small")
    assert retained_effect_entry(entry, _LIMITS) is entry


def test_with_retained_history_caps_each_entry_and_keeps_the_rest() -> None:
    big = _effect_entry("y" * 250)
    message = PublicMessageEntry(
        id="m1",
        session_id="s1",
        created_at=0,
        updated_at=0,
        generation_status=PublicEntryGenerationStatus.COMPLETED,
        content=[],
        role="assistant",
    )
    state = PublicSessionState(
        event_id=0,
        session=PublicSession(
            id="s1", status=IdleSessionStatus(), created_at=0, updated_at=0
        ),
        history=[message, big],
    )
    retained = with_retained_history(state, _LIMITS)
    assert retained.history[0] is message
    retained_big = retained.history[1]
    assert isinstance(retained_big, PublicEffectEntry)
    assert len(retained_big.state.output_text) < 250
    # An all-small history returns the same state object.
    small = PublicSessionState(
        event_id=0,
        session=PublicSession(
            id="s1", status=IdleSessionStatus(), created_at=0, updated_at=0
        ),
        history=[_effect_entry("tiny")],
    )
    assert with_retained_history(small, _LIMITS) is small


def test_the_config_section_selects_the_limits() -> None:
    config = OutputRetentionConfig(
        retained_output_chars=500, retained_head_chars=200, retained_tail_chars=100
    )
    limits = output_retention_limits(config)
    assert limits.retained_output_chars == 500
    assert limits.retained_head_chars == 200
    assert limits.retained_tail_chars == 100
    assert DEFAULT_OUTPUT_RETENTION_LIMITS.retained_output_chars == 100_000
