"""Every open approval and question this app-server owns, pushed to whoever asked.

The owning client subscribes with ``callback/open/watch``. Nothing is pushed
to a connection that did not ask (ADR 0019).
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping, Sequence

from vibe.app_server._model import ProtocolModel
from vibe.app_server._session_peers import PeerGrantStore, callback_answer_power
from vibe.app_server.models import (
    ApprovalCallbackDetail,
    PublicCallbackEntry,
    UserInputCallbackDetail,
)
from vibe.app_server.protocol import OpenAsk, OpenAskList

OPEN_ASKS_UPDATED = "callback/openUpdated"
MAX_ASKS = 32
# Bound for every flattened text field.
MAX_TEXT = 120

type Send = Callable[[str, ProtocolModel], Awaitable[None]]
type ReadCallbacks = Callable[[], Awaitable[Sequence[PublicCallbackEntry]]]
type ReadRoot = Callable[[], str | None]
type ReadTitle = Callable[[str], Awaitable[str]]
# Blocking: reads the peer grant files, so the feed runs it in a thread.
type ReadClearers = Callable[
    [str | None, Sequence[PublicCallbackEntry]], Mapping[str, list[str]]
]


def no_clearers(
    session_id: str | None, callbacks: Sequence[PublicCallbackEntry]
) -> Mapping[str, list[str]]:
    return {}


def open_ask_clearers(
    store: PeerGrantStore, callbacks: Sequence[PublicCallbackEntry]
) -> dict[str, list[str]]:
    """Who can clear each open ask, by callback id.

    The same check that judges a peer answer runs here read-only: a grant over
    the ask's own session holding the power the callback kind needs.
    """
    clearers: dict[str, list[str]] = {}
    for callback in callbacks:
        power = callback_answer_power(callback.detail.kind)
        if power is None:
            clearers[callback.callback_id] = []
            continue
        clearers[callback.callback_id] = sorted({
            grant.holder_session_id
            for grant in store.grants_for(callback.session_id)
            if power in grant.powers
        })
    return clearers


class _Subscriber:
    """Holds only the latest view. A slow reader skips views, never blocks the feed."""

    def __init__(self, send: Send, drop: Callable[[], None]) -> None:
        self._send = send
        self._drop = drop
        self._latest: OpenAskList | None = None
        self._wake = asyncio.Event()
        self._task = asyncio.create_task(self._pump(), name="open-asks-pump")

    def offer(self, view: OpenAskList) -> None:
        self._latest = view
        self._wake.set()

    def cancel(self) -> asyncio.Task[None]:
        if self._task is not asyncio.current_task():
            self._task.cancel()
        return self._task

    async def _pump(self) -> None:
        while True:
            await self._wake.wait()
            self._wake.clear()
            view = self._latest
            if view is None:
                continue
            try:
                await self._send(OPEN_ASKS_UPDATED, view)
            except asyncio.CancelledError:
                raise
            except Exception:
                self._drop()
                return


class OpenAskFeed:
    """The open asks of the root session and its children, pushed on change.

    Nothing polls. The server calls :meth:`observe` after a callback request
    is delivered: it compares the open callback ids and rebuilds only when
    they moved. :meth:`refresh` rebuilds anyway, for the places where grants
    can move (an answer, a turn end, an attach). With no subscriber both
    return at once.
    """

    def __init__(
        self,
        *,
        callbacks: ReadCallbacks,
        root_id: ReadRoot,
        title: ReadTitle,
        clearers: ReadClearers = no_clearers,
    ) -> None:
        self._callbacks = callbacks
        self._root_id = root_id
        self._title = title
        self._clearers = clearers
        self._lock = asyncio.Lock()
        self._keys: frozenset[tuple[str, str]] | None = None
        self._view = OpenAskList()
        self._subscribers: dict[object, _Subscriber] = {}

    async def watch(self, key: object, send: Send) -> None:
        """Subscribe ``key`` and queue the current view as its first push."""
        async with self._lock:
            if self._keys is None:
                await self._rebuild()
            subscriber = self._subscribers.get(key)
            if subscriber is None:
                subscriber = _Subscriber(send, lambda: self._drop(key, subscriber))
                self._subscribers[key] = subscriber
            subscriber.offer(self._view)

    def unwatch(self, key: object) -> None:
        subscriber = self._subscribers.get(key)
        if subscriber is not None:
            self._drop(key, subscriber)

    def _drop(self, key: object, subscriber: _Subscriber | None) -> None:
        # A failed send drops only its own subscriber, never a newer watch.
        if subscriber is None or self._subscribers.get(key) is not subscriber:
            return
        del self._subscribers[key]
        subscriber.cancel()
        if not self._subscribers:
            self._keys = None

    async def read(self) -> OpenAskList:
        async with self._lock:
            await self._rebuild()
            return self._view

    async def observe(self) -> None:
        if not self._subscribers:
            return
        async with self._lock:
            if self._subscribers and await self._open_keys() != self._keys:
                await self._rebuild()

    async def refresh(self) -> None:
        if not self._subscribers:
            return
        async with self._lock:
            if self._subscribers:
                await self._rebuild()

    async def stop(self) -> None:
        subscribers = list(self._subscribers.values())
        self._subscribers.clear()
        self._keys = None
        tasks = [subscriber.cancel() for subscriber in subscribers]
        for task in tasks:
            if task is not asyncio.current_task():
                try:
                    await task
                except asyncio.CancelledError:
                    pass

    async def _open_keys(self) -> frozenset[tuple[str, str]]:
        return frozenset(
            (callback.session_id, callback.callback_id)
            for callback in await self._callbacks()
        )

    async def _titles(self, callbacks: Sequence[PublicCallbackEntry]) -> dict[str, str]:
        return {
            callback.session_id: await self._title(callback.session_id)
            for callback in callbacks
        }

    async def _rebuild(self) -> None:
        callbacks = list(await self._callbacks())
        root = self._root_id()
        # Grant files and session metadata are blocking reads, off the loop.
        clearers = (
            await asyncio.to_thread(self._clearers, root, callbacks)
            if root is not None and callbacks
            else {}
        )
        titles = await self._titles(callbacks) if callbacks else {}
        callbacks.sort(key=lambda callback: (callback.created_at, callback.id))
        view = OpenAskList(
            asks=[
                _open_ask(
                    callback,
                    titles.get(callback.session_id, ""),
                    clearers.get(callback.callback_id, []),
                )
                for callback in callbacks[:MAX_ASKS]
            ]
        )
        self._keys = frozenset(
            (callback.session_id, callback.callback_id) for callback in callbacks
        )
        if view == self._view:
            return
        self._view = view
        for subscriber in self._subscribers.values():
            subscriber.offer(view)


def _open_ask(
    callback: PublicCallbackEntry, title: str, clearers: list[str]
) -> OpenAsk:
    detail = callback.detail
    ask = OpenAsk(
        session_id=callback.session_id,
        session_title=title[:MAX_TEXT],
        callback_id=callback.callback_id,
        kind=detail.kind,
        opened_at=max(0, callback.created_at),
        clearers=list(clearers),
    )
    match detail:
        case ApprovalCallbackDetail():
            return ask.model_copy(
                update={
                    "tool_name": detail.effect.tool_name[:MAX_TEXT],
                    "reason": (detail.reason or "")[:MAX_TEXT],
                }
            )
        case UserInputCallbackDetail():
            questions = detail.request.questions
            return ask.model_copy(
                update={
                    "question": questions[0].question[:MAX_TEXT] if questions else "",
                    "question_count": len(questions),
                }
            )
    return ask
