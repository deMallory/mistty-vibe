"""Process memory census served by ``diagnostics/memory/snapshot`` (MTY-1251)."""

from __future__ import annotations

import sys
import tracemalloc

import pytest

from vibe.app_server._effect_models import GenericEffectDetail
from vibe.app_server._memory_snapshot import memory_snapshot, session_history_memory
from vibe.app_server._model import validate_wire
from vibe.app_server.models import (
    CompletedEffectState,
    PublicEffectEntry,
    PublicEntryGenerationStatus,
    PublicMessageEntry,
)
from vibe.app_server.protocol import (
    DiagnosticsMemorySnapshotParams,
    DiagnosticsMemorySnapshotResponse,
)
from vibe.utils.tool_presentation import EffectCallDisplay, EffectResultDisplay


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


def _message_entry() -> PublicMessageEntry:
    return PublicMessageEntry(
        id="m1",
        session_id="s1",
        created_at=0,
        updated_at=0,
        generation_status=PublicEntryGenerationStatus.COMPLETED,
        role="user",
        content=[],
    )


def _allocate_block() -> bytearray:
    return bytearray(1024 * 1024)


def test_the_census_counts_objects_by_type() -> None:
    snapshot = memory_snapshot(start_tracemalloc=False)

    assert snapshot.object_count > 0
    assert snapshot.peak_rss_bytes > 0
    assert len(snapshot.gc_counts) == 3
    assert len(snapshot.gc_collections) == 3
    assert snapshot.tracemalloc_running is False
    assert snapshot.tracemalloc_top == []


def test_the_census_orders_types_by_bytes() -> None:
    snapshot = memory_snapshot(start_tracemalloc=False)

    bytes_seen = [entry.bytes for entry in snapshot.type_census]
    assert bytes_seen == sorted(bytes_seen, reverse=True)
    assert sum(entry.count for entry in snapshot.type_census) <= snapshot.object_count


def test_a_default_call_never_starts_tracemalloc() -> None:
    if tracemalloc.is_tracing():
        tracemalloc.stop()

    snapshot = memory_snapshot(start_tracemalloc=False)

    assert tracemalloc.is_tracing() is False
    assert snapshot.tracemalloc_running is False
    assert snapshot.tracemalloc_top == []


@pytest.mark.timeout(60)
def test_start_tracemalloc_starts_tracing_and_leaves_it_on() -> None:
    try:
        snapshot = memory_snapshot(start_tracemalloc=True)

        assert snapshot.tracemalloc_running is True
        assert tracemalloc.is_tracing() is True
    finally:
        tracemalloc.stop()


@pytest.mark.timeout(60)
def test_allocations_between_calls_show_in_the_next_top() -> None:
    # Fails if a call starts and stops tracing inside itself: the second call
    # would then report an empty top instead of the block allocated below.
    try:
        memory_snapshot(start_tracemalloc=True)
        block = _allocate_block()
        again = memory_snapshot(start_tracemalloc=False)

        allocation_line = _allocate_block.__code__.co_firstlineno + 1
        assert len(block) == 1024 * 1024
        assert any(
            site.file == __file__
            and site.line == allocation_line
            and site.bytes >= 1024 * 1024
            for site in again.tracemalloc_top
        )
    finally:
        tracemalloc.stop()


@pytest.mark.timeout(60)
def test_stop_tracemalloc_stops_tracing() -> None:
    memory_snapshot(start_tracemalloc=True)
    assert tracemalloc.is_tracing() is True

    snapshot = memory_snapshot(start_tracemalloc=False, stop_tracemalloc=True)

    assert tracemalloc.is_tracing() is False
    assert snapshot.tracemalloc_running is False


def test_the_wire_params_default_both_tracemalloc_flags() -> None:
    params = validate_wire(DiagnosticsMemorySnapshotParams, {"sessionId": "session-1"})

    assert params.tracemalloc is False
    assert params.stop_tracemalloc is False
    assert params.session_id == "session-1"


def test_the_response_survives_its_wire_round_trip() -> None:
    snapshot = memory_snapshot(start_tracemalloc=False)

    over_the_wire = validate_wire(
        DiagnosticsMemorySnapshotResponse, snapshot.model_dump(by_alias=True)
    )

    assert over_the_wire == snapshot


def test_session_history_memory_counts_entries_and_retained_chars() -> None:
    history = [_effect_entry("a" * 10), _effect_entry("b" * 20), _message_entry()]

    assert session_history_memory(history) == (3, 30)


def test_session_history_memory_handles_empty_history() -> None:
    assert session_history_memory(None) == (0, 0)
    assert session_history_memory([]) == (0, 0)


def test_snapshot_reports_zero_rss_where_the_resource_module_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Windows has no resource module; a None entry makes the import raise.
    monkeypatch.setitem(sys.modules, "resource", None)

    snapshot = memory_snapshot(False)

    assert snapshot.rss_bytes == 0
    assert snapshot.peak_rss_bytes == 0
