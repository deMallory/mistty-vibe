"""Progress cadence (MTY-1250 slice 2): interval, cap, pause, wire shape."""

from __future__ import annotations

import pytest

from vibe.app_server import _step_templates
from vibe.app_server._progress_cadence import (
    MAX_PROGRESS_REPORTS,
    PROGRESS_INTERVAL_SECONDS,
    ProgressCadence,
)
from vibe.app_server._step_narration import progress_entry
from vibe.app_server.models import (
    PublicEntryGenerationStatus,
    TextContentBlock,
    validate_history_entry,
)


class FakeClock:
    """A deterministic clock: every sleep advances time by its duration."""

    def __init__(self) -> None:
        self.now = 0.0

    def monotonic(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.now += seconds


def _cadence(
    emitted: list[tuple[int, int]],
    clock: FakeClock,
    *,
    interval_seconds: int = PROGRESS_INTERVAL_SECONDS,
    max_reports: int = MAX_PROGRESS_REPORTS,
) -> ProgressCadence:
    return ProgressCadence(
        emit=lambda tool_calls, seconds: emitted.append((tool_calls, seconds)),
        interval_seconds=interval_seconds,
        max_reports=max_reports,
        sleep=clock.sleep,
        monotonic=clock.monotonic,
    )


def test_progress_text_is_one_line_with_numbers() -> None:
    assert _step_templates.progress_text(7, 130) == "Turn running: 7 tool calls, 2 min"
    assert _step_templates.progress_text(0, 0) == "Turn running: 0 tool calls, 0 min"


def test_progress_entry_wire_shape_round_trips() -> None:
    entry = progress_entry(
        "session-1", "turn-1", 3, "Turn running: 7 tool calls, 2 min"
    )
    assert entry.id == "step:turn-1:progress:3"
    assert entry.role == "step"
    assert entry.source == "harness"
    assert entry.step_kind == "progress"
    assert entry.generation_status is PublicEntryGenerationStatus.COMPLETED
    block = entry.content[0]
    assert isinstance(block, TextContentBlock)
    assert block.text == "Turn running: 7 tool calls, 2 min"
    assert validate_history_entry(entry.model_dump(mode="json")) == entry


def test_progress_entry_clips_the_line_at_the_bound() -> None:
    entry = progress_entry("session-1", "turn-1", 1, "x" * 500)
    block = entry.content[0]
    assert isinstance(block, TextContentBlock)
    assert len(block.text) == 200


@pytest.mark.asyncio
async def test_reports_fire_at_the_interval_until_the_cap() -> None:
    clock = FakeClock()
    emitted: list[tuple[int, int]] = []
    cadence = _cadence(emitted, clock, interval_seconds=120, max_reports=3)
    cadence.arm("turn-1")
    cadence.note_tool_call()
    cadence.note_tool_call()
    cadence.start()
    assert cadence._task is not None
    await cadence._task
    assert emitted == [(2, 120), (2, 240), (2, 360)]
    assert cadence.reports == 3


@pytest.mark.asyncio
async def test_cancel_stops_the_timer() -> None:
    clock = FakeClock()
    emitted: list[tuple[int, int]] = []
    cadence = _cadence(emitted, clock, interval_seconds=120, max_reports=5)
    cadence.arm("turn-1")
    cadence.start()
    cadence.cancel()
    assert cadence.turn_id is None
    await clock.sleep(1000)
    assert emitted == []


@pytest.mark.asyncio
async def test_an_open_callback_suppresses_the_report() -> None:
    clock = FakeClock()
    emitted: list[tuple[int, int]] = []
    cadence = _cadence(emitted, clock, interval_seconds=120, max_reports=5)
    cadence.arm("turn-1")
    cadence.start()
    await clock.sleep(30)
    cadence.pause()
    await clock.sleep(1000)
    assert emitted == []
    cadence.resume()
    assert cadence.deadline == clock.now + 90
    cadence.cancel()


def test_pause_freezes_and_resume_rearms_the_deadline() -> None:
    clock = FakeClock()
    cadence = _cadence([], clock, interval_seconds=120)
    cadence.arm("turn-1")
    assert cadence.deadline == 120
    clock.now = 30
    cadence.pause()
    clock.now = 1000
    assert cadence.deadline == 120
    cadence.resume()
    assert cadence.deadline == 1090
    cadence.pause()
    cadence.pause()
    cadence.resume()
    clock.now = 2000
    cadence.resume()
    assert cadence.deadline == 2090
