"""The open-ask feed: every open approval and question, pushed to whoever asked (MTY-1255)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from typing import Any, cast

import pytest

from vibe.app_server._effect_models import GenericEffectDetail
from vibe.app_server._host import HostRequestHandler
from vibe.app_server._model import ProtocolModel, validate_wire
from vibe.app_server._open_asks import (
    MAX_ASKS,
    MAX_TEXT,
    OPEN_ASKS_UPDATED,
    OpenAskFeed,
    open_ask_clearers,
)
from vibe.app_server._process_services import ProcessServices
from vibe.app_server._session_backend_port import (
    SessionBackendEvent,
    SessionBackendHost,
)
from vibe.app_server._session_hosts import NO_SESSION_HOSTS
from vibe.app_server._session_peers import PeerGrantStore
from vibe.app_server._time import now_ms
from vibe.app_server.events import CallbackRequested, SessionUpdated
from vibe.app_server.models import (
    ApprovalCallbackDetail,
    EffectCallDisplay,
    IdleSessionStatus,
    OpenCallbackState,
    PublicCallbackEntry,
    PublicEntryGenerationStatus,
    PublicSession,
    UserInputCallbackDetail,
)
from vibe.app_server.protocol import (
    EXPERIMENTAL_SERVER_METHODS,
    SERVER_METHODS,
    ClientCapabilities,
    OpenAskList,
    OpenAskReadParams,
    OpenAskWatchParams,
    SessionUpdatedParams,
)
from vibe.app_server.server import AppServer
from vibe.app_server.transport import memory_transport_pair
from vibe.core.config.harness_files import HarnessFilesManager
from vibe.questions import QuestionChoice, UserQuestion, UserQuestionRequest

# An epoch-millisecond stamp, the unit the session entries write (now_ms).
_OPENED_AT = 1_793_000_000_000


def _approval(
    callback_id: str = "cb-1",
    *,
    session_id: str = "root",
    reason: str | None = None,
    created_at: int = _OPENED_AT,
) -> PublicCallbackEntry:
    effect = GenericEffectDetail(
        tool_name="bash",
        input={"command": "git push"},
        display=EffectCallDisplay(summary="git push", status_text="Running"),
    )
    return PublicCallbackEntry(
        id=f"callback:{callback_id}",
        session_id=session_id,
        turn_id="turn-1",
        created_at=created_at,
        updated_at=created_at,
        generation_status=PublicEntryGenerationStatus.IN_PROGRESS,
        callback_id=callback_id,
        title="May I push?",
        detail=ApprovalCallbackDetail(effect=effect, reason=reason),
        state=OpenCallbackState(),
    )


def _question(
    callback_id: str = "q-1", *, session_id: str = "root"
) -> PublicCallbackEntry:
    options = [QuestionChoice(label="Yes"), QuestionChoice(label="No")]
    request = UserQuestionRequest(
        questions=[
            UserQuestion(question="Ship it?", options=options),
            UserQuestion(question="Tag it?", options=options),
        ]
    )
    return PublicCallbackEntry(
        id=f"callback:{callback_id}",
        session_id=session_id,
        turn_id="turn-1",
        created_at=_OPENED_AT + 1,
        updated_at=_OPENED_AT + 1,
        generation_status=PublicEntryGenerationStatus.IN_PROGRESS,
        callback_id=callback_id,
        title="A question",
        detail=UserInputCallbackDetail(request=request),
        state=OpenCallbackState(),
    )


class _Source:
    """The open callbacks and a counter of how often each read ran."""

    def __init__(self) -> None:
        self.callbacks: list[PublicCallbackEntry] = []
        self.clearer_reads: list[tuple[str | None, list[str]]] = []
        self.clear: dict[str, list[str]] = {}

    async def read(self) -> list[PublicCallbackEntry]:
        return list(self.callbacks)

    def clearers(
        self, session_id: str | None, callbacks: Sequence[PublicCallbackEntry]
    ) -> dict[str, list[str]]:
        self.clearer_reads.append((
            session_id,
            [callback.callback_id for callback in callbacks],
        ))
        return self.clear

    def feed(self) -> OpenAskFeed:
        async def title(session_id: str) -> str:
            return {"root": "Root work", "child": "Child"}.get(session_id, "")

        return OpenAskFeed(
            callbacks=self.read,
            root_id=lambda: "root",
            title=title,
            clearers=self.clearers,
        )


class _Pushes:
    def __init__(self) -> None:
        self.items: list[OpenAskList] = []

    async def __call__(self, method: str, params: ProtocolModel) -> None:
        assert method == OPEN_ASKS_UPDATED
        assert isinstance(params, OpenAskList)
        self.items.append(params)

    def ids(self) -> list[list[str]]:
        return [[ask.callback_id for ask in view.asks] for view in self.items]


async def _settle() -> None:
    for _ in range(5):
        await asyncio.sleep(0)


class TestOpenAskFeed:
    def test_the_read_and_the_watch_are_server_methods(self) -> None:
        assert "callback/open/read" in SERVER_METHODS
        assert "callback/open/watch" in SERVER_METHODS
        assert "callback/open/read" in EXPERIMENTAL_SERVER_METHODS
        assert "callback/open/watch" in EXPERIMENTAL_SERVER_METHODS
        validate_wire(OpenAskWatchParams, {})
        validate_wire(OpenAskReadParams, {})

    @pytest.mark.asyncio
    async def test_a_watch_pushes_on_open_and_close_with_no_read(self) -> None:
        source = _Source()
        feed = source.feed()
        pushes = _Pushes()
        await feed.watch("owner", pushes)
        await _settle()

        source.callbacks = [_approval()]
        await feed.observe()
        await _settle()
        source.callbacks = []
        await feed.observe()
        await _settle()
        await feed.stop()

        assert pushes.ids() == [[], ["cb-1"], []]

    @pytest.mark.asyncio
    async def test_nothing_is_pushed_or_read_without_a_watch(self) -> None:
        source = _Source()
        reads = 0

        async def counted() -> list[PublicCallbackEntry]:
            nonlocal reads
            reads += 1
            return await source.read()

        async def no_title(_session_id: str) -> str:
            return ""

        feed = OpenAskFeed(callbacks=counted, root_id=lambda: "root", title=no_title)
        source.callbacks = [_approval()]
        await feed.observe()
        await feed.refresh()

        assert reads == 0

    @pytest.mark.asyncio
    async def test_an_unchanged_open_set_skips_the_grant_read(self) -> None:
        source = _Source()
        source.callbacks = [_approval()]
        feed = source.feed()
        pushes = _Pushes()
        await feed.watch("owner", pushes)

        await feed.observe()
        await feed.observe()
        assert len(source.clearer_reads) == 1

        await feed.refresh()
        await feed.stop()
        assert len(source.clearer_reads) == 2

    @pytest.mark.asyncio
    async def test_a_grant_change_reaches_the_watch_on_refresh(self) -> None:
        source = _Source()
        source.callbacks = [_approval()]
        feed = source.feed()
        pushes = _Pushes()
        await feed.watch("owner", pushes)
        await _settle()

        source.clear = {"cb-1": ["peer-1"]}
        await feed.refresh()
        await _settle()
        await feed.stop()

        assert [view.asks[0].clearers for view in pushes.items] == [[], ["peer-1"]]

    @pytest.mark.asyncio
    async def test_each_entry_flattens_its_ask(self) -> None:
        source = _Source()
        source.callbacks = [_approval(reason="risky push"), _question()]
        source.clear = {"cb-1": ["peer-1"]}
        feed = source.feed()

        view = await feed.read()

        approval, question = view.asks
        assert approval.model_dump(by_alias=True) == {
            "sessionId": "root",
            "sessionTitle": "Root work",
            "callbackId": "cb-1",
            "kind": "approval",
            "toolName": "bash",
            "question": "",
            "questionCount": 0,
            "reason": "risky push",
            "openedAt": _OPENED_AT,
            "clearers": ["peer-1"],
        }
        assert (question.kind, question.question, question.question_count) == (
            "user_input",
            "Ship it?",
            2,
        )

    @pytest.mark.asyncio
    async def test_opened_at_is_the_entry_stamp_in_epoch_milliseconds(self) -> None:
        before = now_ms()
        source = _Source()
        source.callbacks = [_approval(created_at=now_ms())]

        (ask,) = (await source.feed().read()).asks

        # Seconds would sit near 1.7e9 and fail this bound by three digits.
        assert before <= ask.opened_at <= now_ms()
        assert ask.opened_at == source.callbacks[0].created_at

    @pytest.mark.asyncio
    async def test_the_feed_is_bounded(self) -> None:
        source = _Source()
        source.callbacks = [
            _approval(f"cb-{index}", reason="x" * 1000, created_at=_OPENED_AT + index)
            for index in range(MAX_ASKS + 5)
        ]

        view = await source.feed().read()

        assert len(view.asks) == MAX_ASKS
        assert view.asks[0].callback_id == "cb-0"
        assert len(view.asks[0].reason) == MAX_TEXT

    @pytest.mark.asyncio
    async def test_a_stuck_reader_never_blocks_the_feed(self) -> None:
        source = _Source()
        feed = source.feed()
        stuck = asyncio.Event()
        sent: list[OpenAskList] = []

        async def blocked(method: str, params: ProtocolModel) -> None:
            assert isinstance(params, OpenAskList)
            sent.append(params)
            await stuck.wait()

        await feed.watch("peer", blocked)
        await _settle()
        for index in range(3):
            source.callbacks = [_approval(f"cb-{index}")]
            async with asyncio.timeout(1):
                await feed.observe()
        stuck.set()
        await _settle()
        await feed.stop()

        # The first view was in flight; the two in between were skipped.
        assert [[ask.callback_id for ask in view.asks] for view in sent] == [
            [],
            ["cb-2"],
        ]

    @pytest.mark.asyncio
    async def test_a_failed_send_drops_the_subscriber(self) -> None:
        source = _Source()
        feed = source.feed()
        calls = 0

        async def broken(method: str, params: ProtocolModel) -> None:
            nonlocal calls
            calls += 1
            raise ConnectionError("gone")

        await feed.watch("peer", broken)
        await _settle()
        source.callbacks = [_approval()]
        await feed.observe()
        await _settle()

        assert calls == 1
        assert source.clearer_reads == []
        assert feed._subscribers == {}

    @pytest.mark.asyncio
    async def test_unwatch_stops_the_pushes(self) -> None:
        source = _Source()
        feed = source.feed()
        pushes = _Pushes()
        await feed.watch("owner", pushes)
        await _settle()
        feed.unwatch("owner")
        source.callbacks = [_approval()]
        await feed.observe()
        await _settle()

        assert pushes.ids() == [[]]


class TestOpenAskClearers:
    def test_clearers_come_from_the_peer_grant_check(self, tmp_path: Path) -> None:
        store = PeerGrantStore(root=tmp_path)
        store.grant("s2", "root", ["answer_question"])
        store.grant("s3", "root", ["approve"])
        store.grant("s4", "other", ["approve"])

        clearers = open_ask_clearers(store, [_approval("cb-2"), _question("q-2")])

        # An approval needs approve; a question needs answer_question; grants
        # over other sessions count for nothing.
        assert clearers == {"cb-2": ["s3"], "q-2": ["s2"]}


def _attached_server(
    process_services: ProcessServices,
) -> tuple[AppServer, AsyncIterator[dict[str, Any]]]:
    client_transport, server_transport = memory_transport_pair()
    server = AppServer(
        server_transport,
        session_backend_host_factory=lambda _: cast(SessionBackendHost, object()),
        host_handler=HostRequestHandler(
            HarnessFilesManager(sources=("user", "project")),
            org_config=process_services.org_config,
            worktrees=process_services.worktrees,
            experiments=process_services.experiments,
            model_catalog=process_services.model_catalog,
            session_configs=process_services.session_configs,
        ),
        oidc_tenants=process_services.oidc_tenants,
        platform_credential_lenders=process_services.platform_credential_lenders,
        session_hosts=NO_SESSION_HOSTS,
    )
    # A session is attached and its client finished the handshake.
    server._client_capabilities = ClientCapabilities(
        callback_kinds=["approval", "user_input"], child_session_events=True
    )
    server._connection_attached = True
    return server, client_transport.messages()


def _session_updated(session_id: str) -> SessionBackendEvent:
    session = PublicSession(
        id=session_id, status=IdleSessionStatus(), created_at=1, updated_at=1
    )
    return SessionBackendEvent(
        event=SessionUpdated(previous=session, session=session, patch=[]),
        method="session/updated",
        params=SessionUpdatedParams(
            event_id=1, session_id=session_id, emitted_at=1, patch=[]
        ),
        session_id=session_id,
        event_id=1,
    )


class TestServerOpenAskTriggers:
    @pytest.mark.asyncio
    async def test_only_a_delivered_callback_reads_the_open_callbacks(
        self, process_services: ProcessServices
    ) -> None:
        server, _messages = _attached_server(process_services)
        reads = 0

        async def counted() -> list[PublicCallbackEntry]:
            nonlocal reads
            reads += 1
            return []

        async def no_title(_session_id: str) -> str:
            return ""

        server._open_asks = OpenAskFeed(
            callbacks=counted, root_id=lambda: "root", title=no_title
        )
        await server._open_asks.watch("owner", _Pushes())
        # The watch's first view reads the callbacks once.
        assert reads == 1

        # A stream of non-callback events reads them zero times.
        for _ in range(3):
            await server._forward_backend_event(_session_updated("root"))
        assert reads == 1

        await server._forward_backend_event(
            SessionBackendEvent(
                event=CallbackRequested(callback=_approval()),
                session_id="root",
                event_id=2,
            )
        )
        assert reads == 2
        await server._open_asks.stop()
