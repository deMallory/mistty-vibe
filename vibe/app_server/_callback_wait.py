"""One timer per open approval or question. At ten minutes, one notice (MTY-531).

The clock is injected so a test can cross ten minutes without sleeping. Each
callback id gets one timer; firing it sends one session-scoped
``callback/waited`` notice. Nothing here polls.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal, Protocol

from vibe.app_server._governance_feed import MAX_CHARS
from vibe.app_server._model import ProtocolModel
from vibe.app_server.models import PublicCallbackEntry
from vibe.app_server.protocol import CallbackWaitedParams

CALLBACK_WAITED = "callback/waited"
WAIT_SECONDS = 10 * 60

type Notify = Callable[[str, ProtocolModel], Awaitable[None]]
type OpenIds = Callable[[], Awaitable[set[tuple[str, str]] | None]]
type WaitKind = Literal["approval", "user_input"]


class WaitClock(Protocol):
    def now(self) -> float: ...

    async def sleep(self, seconds: float) -> None: ...


class MonotonicClock:
    def now(self) -> float:
        return asyncio.get_running_loop().time()

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(seconds)


@dataclass(slots=True)
class _Pending:
    session_id: str
    callback_id: str
    kind: WaitKind
    title: str
    opened_at: float
    sent: bool = False
    task: asyncio.Task[None] | None = None


class CallbackWaits:
    """Starts at callback publish. Cancels on an answer or when the callback closes."""

    def __init__(
        self,
        notify: Notify,
        *,
        open_ids: OpenIds,
        clock: WaitClock | None = None,
        wait_seconds: float = WAIT_SECONDS,
    ) -> None:
        self._notify = notify
        self._open_ids = open_ids
        self._clock = clock or MonotonicClock()
        self._wait_seconds = wait_seconds
        self._pending: dict[tuple[str, str], _Pending] = {}
        self._lock = asyncio.Lock()

    async def opened(self, callback: PublicCallbackEntry) -> None:
        match callback.detail.kind:
            case "approval" | "user_input" as kind:
                pass
            case _:
                return
        key = (callback.session_id, callback.callback_id)
        async with self._lock:
            if key in self._pending:
                return
            record = _Pending(
                session_id=callback.session_id,
                callback_id=callback.callback_id,
                kind=kind,
                title=callback.title[:MAX_CHARS],
                opened_at=self._clock.now(),
            )
            self._pending[key] = record
            record.task = asyncio.create_task(self._wait(key), name="callback-wait")

    async def close(self, callback_id: str) -> None:
        """The callback was answered: its timer stops, no notice goes out."""
        async with self._lock:
            keys = [key for key in self._pending if key[1] == callback_id]
            for key in keys:
                self._cancel(key)

    async def retain(self) -> None:
        """Drop timers whose callback is no longer in the open set."""
        open_ids = await self._open_ids()
        async with self._lock:
            if open_ids is None:
                return
            for key in [key for key in self._pending if key not in open_ids]:
                self._cancel(key)

    async def stop(self) -> None:
        async with self._lock:
            tasks = [record.task for record in self._pending.values()]
            self._pending.clear()
        for task in tasks:
            if task is not None and task is not asyncio.current_task():
                task.cancel()
        pending = [task for task in tasks if task is not None]
        if pending:
            await asyncio.wait(pending)

    async def _wait(self, key: tuple[str, str]) -> None:
        try:
            await self._clock.sleep(self._wait_seconds)
            async with self._lock:
                await self._fire(key)
        except asyncio.CancelledError:
            return

    async def _fire(self, key: tuple[str, str]) -> None:
        record = self._pending.get(key)
        if record is None or record.sent:
            return
        open_ids = await self._open_ids()
        if open_ids is not None and key not in open_ids:
            self._cancel(key)
            return
        record.sent = True
        await self._notify(
            CALLBACK_WAITED,
            CallbackWaitedParams(
                session_id=record.session_id,
                callback_id=record.callback_id,
                kind=record.kind,
                title=record.title,
                waited_ms=self._elapsed_ms(record),
            ),
        )

    def _cancel(self, key: tuple[str, str]) -> None:
        record = self._pending.pop(key, None)
        if record is None:
            return
        task = record.task
        if task is not None and task is not asyncio.current_task():
            task.cancel()

    def _elapsed_ms(self, record: _Pending) -> int:
        return max(0, int((self._clock.now() - record.opened_at) * 1000))
