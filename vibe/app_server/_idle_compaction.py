"""Compact a main session that sits idle near its compaction threshold.

Automatic compaction runs only before a model call, so a session that ends a
turn just under its threshold compacts in the middle of its next task. Once a
turn completes and ``IDLE_COMPACTION_DELAY_S`` passes with the session unused,
this compacts it once when its context has reached ``idle_compaction_fraction``
of the threshold, so the next turn starts small.

It runs at most once per idle period: compaction is not a turn, so it never
re-arms itself, and a failed one waits for the next turn to compact in-turn.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
import logging

logger = logging.getLogger(__name__)

IDLE_COMPACTION_DELAY_S = 60.0
BUSY_RECHECK_S = 30.0


class IdleCompaction:
    def __init__(
        self,
        *,
        fraction: Callable[[], Awaitable[float | None]],
        idle: Callable[[], Awaitable[bool]],
        fill: Callable[[], Awaitable[float | None]],
        compact: Callable[[], Awaitable[None]],
        received: Callable[[], object],
    ) -> None:
        """``fraction`` is None when the setting is off; ``fill`` is the share of
        the compaction threshold the context holds, None when unmeasured.
        """
        self._fraction = fraction
        self._idle = idle
        self._fill = fill
        self._compact = compact
        self._received = received
        self._timer: asyncio.Task[None] | None = None
        self._compacting = False

    @property
    def armed(self) -> bool:
        return self._timer is not None

    def turn_completed(self) -> None:
        if not self._compacting:
            self._arm()

    def requested(self, method: str) -> None:
        # A request restarts the idle period; viewing a session does not use it.
        # A running compaction is left to finish: the prompt queue waits for it.
        if (
            self._timer is not None
            and not self._compacting
            and method != "session/view"
        ):
            self._arm()

    def stop(self) -> None:
        self._cancel()

    def _arm(self) -> None:
        self._cancel()
        self._timer = asyncio.create_task(self._compact_once_idle())

    def _cancel(self) -> None:
        timer = self._timer
        self._timer = None
        self._compacting = False
        if timer is not None and timer is not asyncio.current_task():
            timer.cancel()

    async def _compact_once_idle(self) -> None:
        try:
            await asyncio.sleep(IDLE_COMPACTION_DELAY_S)
            fraction = await self._fraction()
            if fraction is None:
                return
            while True:
                # A request received during the checks may not have run yet.
                seen = self._received()
                if await self._idle():
                    fill = await self._fill()
                    if fill is None or fill < fraction:
                        return
                    if self._received() == seen:
                        break
                await asyncio.sleep(BUSY_RECHECK_S)
            if self._timer is not asyncio.current_task():
                return
            logger.info(
                "Compacting an idle session at %.0f%% of its threshold", fill * 100
            )
            self._compacting = True
            await self._compact()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("Could not compact an idle session", exc_info=True)
        finally:
            if self._timer is asyncio.current_task():
                self._timer = None
                self._compacting = False
