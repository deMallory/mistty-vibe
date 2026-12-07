"""Asks a watched session one status question when its turn ends uncommitted (MTY-913).

The MTY-1249 flag tells a peer the tree is dirty; this turns it into one
queued question turn, so the watcher gets a report instead of polling. The
server's ports decide whether the session may be asked at all (only from
idle, with an empty queue); this class decides whether it should be asked
again: at most once per uncommitted tree and at most ``MAX_QUESTIONS_PER_HOUR``
per hour.
"""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass
import time

from vibe.app_server._model import ProtocolModel
from vibe.app_server._uncommitted_turn import TreeSnapshot
from vibe.app_server.models import UncommittedTurn
from vibe.app_server.protocol import TurnStartedParams
from vibe.observability.logging import logger

QUESTION = (
    "Your last turn edited files and ended without a commit. Answer in four "
    "lines: what you finished, what is in progress, what comes next, and "
    "either commit the finished work or name what blocks the commit."
)
MAX_QUESTIONS_PER_HOUR = 3
_HOUR_SECONDS = 3600.0


@dataclass(frozen=True, slots=True)
class QueuedQuestion:
    queue_item_id: str
    start: Callable[[], None] | None


type Ask = Callable[[str], Awaitable[QueuedQuestion | None]]
type Drop = Callable[[str, str], Coroutine[object, object, None]]


class StatusQuestion:
    """Queues the question at most once per uncommitted tree."""

    def __init__(
        self, ask: Ask, drop: Drop, *, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._ask = ask
        self._drop = drop
        self._clock = clock
        # asyncio keeps only weak references to tasks.
        self._tasks: set[asyncio.Task[None]] = set()
        self._session_id: str | None = None
        self._enabled = False
        self._asked_tree: TreeSnapshot | None = None
        self._asked_at: deque[float] = deque()
        self._asking = False
        # Turns that started while the enqueue was in flight, by queue item id.
        self._started_while_asking: list[str | None] = []
        self._waiting: str | None = None
        self._answering = False

    def retarget(self, session_id: str, *, enabled: bool) -> None:
        self._cancel()
        self._session_id = session_id
        self._enabled = enabled
        self._asked_tree = None
        self._asked_at.clear()
        self._asking = False
        self._started_while_asking = []
        self._waiting = None
        self._answering = False

    def on_flag(
        self, session_id: str, flag: UncommittedTurn | None, tree: TreeSnapshot | None
    ) -> None:
        if not self._enabled or session_id != self._session_id:
            return
        if flag is None or tree is None or tree == self._asked_tree:
            return
        if self._answering or self._asking or self._waiting is not None:
            return
        now = self._clock()
        while self._asked_at and now - self._asked_at[0] >= _HOUR_SECONDS:
            self._asked_at.popleft()
        if len(self._asked_at) >= MAX_QUESTIONS_PER_HOUR:
            return
        self._asking = True
        self._started_while_asking = []
        self._spawn(self._queue(session_id, tree))

    def observe(
        self, session_id: str, method: str, params: ProtocolModel | None
    ) -> None:
        if session_id != self._session_id or method != "turn/started":
            return
        item = (
            params.turn.queue_item_id if isinstance(params, TurnStartedParams) else None
        )
        if self._asking:
            self._started_while_asking.append(item)
            return
        self._answering = self._waiting is not None and item == self._waiting
        if self._waiting is not None and not self._answering:
            # A user or peer turn went first: the question is dropped, not delayed.
            self._spawn(self._drop(session_id, self._waiting))
        self._waiting = None

    async def stop(self) -> None:
        tasks = list(self._tasks)
        self._cancel()
        self._session_id = None
        self._enabled = False
        if tasks:
            await asyncio.wait(tasks)

    async def _queue(self, session_id: str, tree: TreeSnapshot) -> None:
        try:
            queued = await self._ask(session_id)
        finally:
            self._asking = False
        if queued is None or session_id != self._session_id:
            return
        self._asked_tree = tree
        self._asked_at.append(self._clock())
        started, self._started_while_asking = self._started_while_asking, []
        self._answering = queued.queue_item_id in started
        if not self._answering and not started:
            self._waiting = queued.queue_item_id
        if queued.start is not None:
            queued.start()
        if not self._answering and started:
            await self._drop(session_id, queued.queue_item_id)

    def _cancel(self) -> None:
        for task in self._tasks:
            task.cancel()
        self._tasks.clear()

    def _spawn(self, coro: Coroutine[object, object, None]) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._finished)

    def _finished(self, task: asyncio.Task[None]) -> None:
        self._tasks.discard(task)
        if not task.cancelled() and task.exception() is not None:
            logger.warning("status question failed", exc_info=task.exception())
