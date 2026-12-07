"""The periodic in-turn progress report (MTY-1250, slice 2).

The app server owns the timer in 3.x: the external runtime has no cadence
middleware, so one asyncio task per root turn fires the report at a fixed
interval. The wording is a pure function of the turn's facts
(``_step_templates.progress_text``); no model call participates.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
import time
from typing import Final

PROGRESS_INTERVAL_SECONDS: Final = 120
MAX_PROGRESS_REPORTS: Final = 20

_Emit = Callable[[int, int], None]


class ProgressCadence:
    """One root session's per-turn progress timer.

    ``arm`` opens a turn's window, ``cancel`` closes it, ``start`` runs the
    timer task. While a callback is open the clock pauses: ``pause`` freezes
    the remaining time, ``resume`` re-arms it. The ``emit`` callback receives
    the tool-call count and the elapsed seconds of each report.
    """

    def __init__(
        self,
        emit: _Emit,
        *,
        interval_seconds: int = PROGRESS_INTERVAL_SECONDS,
        max_reports: int = MAX_PROGRESS_REPORTS,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._emit = emit
        self._interval = interval_seconds
        self._max_reports = max_reports
        self._sleep = sleep
        self._monotonic = monotonic
        self.turn_id: str | None = None
        self.reports = 0
        self.deadline = 0.0
        self._tool_calls = 0
        self._waits = 0
        self._remaining = 0.0
        self._started = 0.0
        self._task: asyncio.Task[None] | None = None

    def arm(self, turn_id: str) -> None:
        """Open a new turn's window; any previous window is closed."""
        self.turn_id = turn_id
        self.reports = 0
        self._tool_calls = 0
        self._waits = 0
        self._started = self._monotonic()
        self.deadline = self._started + self._interval

    def start(self) -> None:
        """Run the timer task for the armed turn."""
        self._cancel_task()
        self._task = asyncio.create_task(self._run())

    def cancel(self) -> None:
        """Close the window and stop the task."""
        self.turn_id = None
        self._cancel_task()

    def _cancel_task(self) -> None:
        if self._task is not None:
            self._task.cancel()
            self._task = None

    def note_tool_call(self) -> None:
        """Count one effect the turn applied, for the next report's line."""
        self._tool_calls += 1

    def pause(self) -> None:
        """Freeze the clock while a callback is open."""
        self._waits += 1
        if self._waits == 1:
            self._remaining = max(0.0, self.deadline - self._monotonic())

    def resume(self) -> None:
        """Re-arm the frozen clock when the last callback resolves."""
        self._waits = max(0, self._waits - 1)
        if self._waits == 0 and self.turn_id is not None:
            self.deadline = self._monotonic() + self._remaining

    async def _run(self) -> None:
        while self.turn_id is not None:
            now = self._monotonic()
            if self._waits > 0:
                await self._sleep(1.0)
                continue
            remaining = self.deadline - now
            if remaining > 0:
                await self._sleep(remaining)
                continue
            if self.reports >= self._max_reports:
                return
            self.reports += 1
            self._emit(self._tool_calls, int(now - self._started))
            self.deadline = now + self._interval


__all__ = ["MAX_PROGRESS_REPORTS", "PROGRESS_INTERVAL_SECONDS", "ProgressCadence"]
