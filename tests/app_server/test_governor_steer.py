"""The governor's steer (MTY-1469): the route, the step gate, the skew.

A steer is a peer send carrying the ``steer`` marker. The served send resolves
the target's running turn and delivers the word over the talk hold (ADR 0033)
instead of enqueueing it. The Core's ``step`` on that turn decides: below two,
nothing is delivered and one line is recorded in the hub's record. A queued
word with a live grant is routed as a steer without a marker on the wire, so a
real ``send_to_session`` reaches the hold (ADR 0014: the tool schema does not
widen).
"""

from __future__ import annotations

from collections.abc import Sequence
import json
from pathlib import Path
import time
from types import SimpleNamespace
from typing import Any, cast

from pydantic import ValidationError, create_model
import pytest

from mistralai_vibe_local_harness.session_api.app_server.session.models import (
    HistoryEntryAddedEvent,
    MessageHistoryEntry,
)
from mistralai_vibe_local_harness.session_protocol import (
    InProgressPublicTurn,
    RunningSessionStatus,
)
from mistralai_vibe_local_harness.vibe._session_api_extensions import StreamBatch
from tests.app_server.test_unified_harness_backend_adapter import (
    _inert_adapter,
    _RecordingSession,
)
from vibe.app_server._input_origin import GOVERNOR_ORIGIN, dispatch_origin
from vibe.app_server._message_source import message_source
from vibe.app_server._model import ProtocolModel
from vibe.app_server._open_sessions import OpenSessions
from vibe.app_server._served_session_peers import ServedSessionPeers
from vibe.app_server._session_api_path import _governed_turns
from vibe.app_server._session_api_projection import ApiHistoryProjection
from vibe.app_server._session_backend_port import ProtocolErrorCode, SessionBackendError
from vibe.app_server._session_hosts import NO_SESSION_HOSTS
from vibe.app_server._session_peer_routing import answer_held_session
from vibe.app_server._session_peers import (
    PeerContext,
    SendToSessionArgs,
    SessionPeerError,
    run_send_to_session,
)
from vibe.app_server.models import (
    IdleSessionStatus,
    PublicSession,
    PublicTurn,
    PublicTurnStatus,
    TextContentBlock,
)
from vibe.app_server.protocol import (
    ClientCapabilities,
    PeerSessionSummary,
    SessionListParams,
    SessionListResponse,
    SessionMessageSender,
    SessionPeerListParams,
    SessionPeerListResponse,
    SessionPeerReadParams,
    SessionPeerReadResponse,
    SessionPeerSendParams,
    SessionPeerSendResponse,
    SessionReadParams,
    TurnTalkMessageParams,
    TurnTalkOpenParams,
    TurnTalkResumeParams,
)

_TARGET = "target"
_CALLER = "caller"
_STARTER = "starter"
_SENDER = SessionMessageSender(session_id=_CALLER)


class _HeldTarget:
    """The target, held here, running ``turn-1`` at ``step`` or no turn at all.

    A ``turn/talk/open`` records the request; the hold reaches the turn at its
    next tool boundary, which ``held_after`` reads imitate. A message sent
    before the hold is reported is refused the way Core refuses it.
    """

    caller_session_id = _CALLER

    def __init__(self, *, running: bool, step: int = 2, held_after: int = 1) -> None:
        self.running = running
        self.step = step
        self.held_after = held_after
        self.reads_after_open = 0
        self.hold_requested = False
        self.held_reported = False
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def account(self) -> None:
        return None

    def projects(self) -> Sequence[Any]:
        return []

    async def changed(self, session_id: str) -> None:
        return None

    async def successors_of(self, session_ids: Sequence[str]) -> dict[str, list[str]]:
        return {session_id: [session_id] for session_id in session_ids}

    async def list(self, params: SessionListParams) -> SessionListResponse:
        return SessionListResponse(
            items=[
                PublicSession(
                    id=_TARGET,
                    status=IdleSessionStatus(),
                    created_at=1,
                    updated_at=1,
                    started_by_session_id=_STARTER,
                )
            ]
        )

    async def held(
        self, session_id: str, method: str, params: dict[str, Any]
    ) -> dict[str, Any] | None:
        self.calls.append((method, params))
        if method == "session/read":
            if self.hold_requested:
                self.reads_after_open += 1
                if self.reads_after_open >= self.held_after:
                    self.held_reported = True
            return {"state": self.state(session_id)}
        if method == "session/turn/enqueue":
            return {"queueItemId": "q-1", "waits": False}
        if method == "turn/talk/open":
            self.hold_requested = True
            return {"accepted": True, "lastEventId": 0}
        if method == "turn/talk/message" and not self.held_reported:
            # Core refuses a message unless the turn is in talk with the hold
            # active, which happens only at a step end.
            raise SessionBackendError(
                ProtocolErrorCode.INVALID_PARAMS, "the turn is not held"
            )
        return {"accepted": True, "lastEventId": 0}

    async def stored(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        return await self.held(_TARGET, method, params) or {}

    async def open_and_request(
        self, session_id: str, method: str, params: dict[str, Any]
    ) -> dict[str, Any] | None:
        return await self.held(session_id, method, params)

    def state(self, session_id: str) -> dict[str, Any]:
        status = (
            {"type": "running", "activeTurnId": "turn-1"}
            if self.running
            else {"type": "idle"}
        )
        turn: dict[str, Any] = {
            "id": "turn-1",
            "sessionId": session_id,
            "status": "in_progress",
            "startedAt": 1,
            "step": self.step,
        }
        if self.held_reported:
            turn["held"] = True
        turns = [turn] if self.running else []
        return {
            "eventId": 1,
            "session": {
                "id": session_id,
                "status": status,
                "createdAt": 1,
                "updatedAt": 1,
            },
            "turns": turns,
        }

    def methods(self) -> list[str]:
        return [method for method, _ in self.calls]


def steer() -> SessionPeerSendParams:
    return SessionPeerSendParams(
        target_session_id=_TARGET,
        text="the hold is on turn-b, not turn-a",
        idempotency_key="k-1",
        sender=_SENDER,
        delivery="queue",
        steer=True,
    )


def grant_file(home: Path, *, session_id: str = _TARGET, expires_in_ms: int) -> None:
    """One live grant, in the shape the hub plugin writes."""
    folder = home / "mistty-hub" / "mistty-steer"
    folder.mkdir(parents=True, exist_ok=True)
    now_ms = int(time.time() * 1000)
    (folder / "grants.json").write_text(
        json.dumps({
            "schema": 1,
            "grants": {
                session_id: {
                    "grant_id": "g" * 16,
                    "granted_ms": now_ms,
                    "expires_ms": now_ms + expires_in_ms,
                }
            },
        }),
        encoding="utf-8",
    )


def record_lines(tmp_path: Path) -> list[dict[str, Any]]:
    path = tmp_path / "mistty-hub" / "mistty-steer" / "steers.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines()]


@pytest.mark.asyncio
async def test_a_steer_joins_a_waiting_turn(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VIBE_HOME", "/tmp/never-written")
    routing = _HeldTarget(running=True, step=2)

    answer = await ServedSessionPeers(routing).send(steer())

    assert routing.methods() == [
        "session/read",
        "turn/talk/open",
        "session/read",
        "turn/talk/message",
        "turn/talk/resume",
    ]
    assert "session/turn/enqueue" not in routing.methods()
    message = dict(routing.calls[3][1])
    assert message["expectedTurnId"] == "turn-1"
    assert message["message"] == [
        {"type": "text", "text": "the hold is on turn-b, not turn-a"}
    ]
    assert answer.session_id == _TARGET


@pytest.mark.asyncio
async def test_the_word_waits_for_the_hold_to_be_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Core opens the hold at a step end, so the message goes after it does."""
    monkeypatch.setenv("VIBE_HOME", "/tmp/never-written")
    routing = _HeldTarget(running=True, step=2, held_after=2)

    await ServedSessionPeers(routing).send(steer())

    assert routing.methods() == [
        "session/read",
        "turn/talk/open",
        "session/read",
        "session/read",
        "turn/talk/message",
        "turn/talk/resume",
    ]


@pytest.mark.asyncio
async def test_a_steer_waits_for_the_tool_call_and_never_cancels_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A steer into a turn running a bash call joins at the next boundary and
    never interrupts the call: no `turn/interrupt`, no enqueue, the same turn.
    """
    monkeypatch.setenv("VIBE_HOME", "/tmp/never-written")
    routing = _HeldTarget(running=True, step=2)

    answer = await ServedSessionPeers(routing).send(steer())

    called = routing.methods()
    assert "turn/interrupt" not in called
    assert "session/turn/enqueue" not in called
    assert called.index("turn/talk/message") > called.index("session/read", 1)
    assert routing.calls[3][1]["expectedTurnId"] == "turn-1"
    assert answer.queued is False


@pytest.mark.asyncio
async def test_a_steer_before_step_two_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("VIBE_HOME", str(tmp_path))
    routing = _HeldTarget(running=True, step=1)

    with pytest.raises(SessionPeerError) as refused:
        await ServedSessionPeers(routing).send(steer())

    assert "at step 1" in str(refused.value)
    assert routing.methods() == ["session/read"]
    lines = record_lines(tmp_path)
    assert [line["outcome"] for line in lines] == ["refused_before_step_2"]
    assert lines[0]["step"] == 1
    assert lines[0]["turn_id"] == "turn-1"
    assert lines[0]["target_session_id"] == _TARGET


@pytest.mark.asyncio
async def test_the_record_names_the_sender_and_the_grant(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The holder is the session that sent the steer, not the target's starter,
    and `granted` is a boolean with the grant case beside it.
    """
    monkeypatch.setenv("VIBE_HOME", str(tmp_path))
    grant_file(tmp_path, expires_in_ms=8 * 60 * 60 * 1000)
    routing = _HeldTarget(running=True, step=1)

    with pytest.raises(SessionPeerError):
        await ServedSessionPeers(routing).send(steer())

    line = record_lines(tmp_path)[0]
    assert line["holder_session_id"] == _CALLER
    assert line["holder_session_id"] != _STARTER
    assert line["granted"] is True
    assert line["grant_reason"] == "live"


@pytest.mark.asyncio
async def test_a_marked_steer_without_a_grant_says_so(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("VIBE_HOME", str(tmp_path))
    routing = _HeldTarget(running=True, step=1)

    with pytest.raises(SessionPeerError):
        await ServedSessionPeers(routing).send(steer())

    line = record_lines(tmp_path)[0]
    assert line["granted"] is False
    assert line["grant_reason"] == "no_grant"


@pytest.mark.asyncio
async def test_a_steer_whose_step_is_unreadable_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("VIBE_HOME", str(tmp_path))
    routing = _HeldTarget(running=True, step=0)

    with pytest.raises(SessionPeerError) as refused:
        await ServedSessionPeers(routing).send(steer())

    assert "reports no step" in str(refused.value)
    assert routing.methods() == ["session/read"]
    assert [line["outcome"] for line in record_lines(tmp_path)] == ["no_step_counter"]


@pytest.mark.asyncio
async def test_a_steer_with_no_running_turn_takes_the_queue(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("VIBE_HOME", "/tmp/never-written")
    routing = _HeldTarget(running=False)

    await ServedSessionPeers(routing).send(steer())

    assert routing.methods() == ["session/read", "session/turn/enqueue"]
    assert "turn/talk/open" not in routing.methods()


@pytest.mark.asyncio
async def test_a_send_without_the_marker_still_enqueues(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No grant for the target, so a queued word is an ordinary send."""
    monkeypatch.setenv("VIBE_HOME", "/tmp/never-written")
    routing = _HeldTarget(running=True, step=2)
    unmarked = SessionPeerSendParams(
        target_session_id=_TARGET,
        text="a plain word",
        idempotency_key="k-2",
        sender=_SENDER,
        delivery="queue",
    )

    await ServedSessionPeers(routing).send(unmarked)

    assert routing.methods() == ["session/turn/enqueue"]


class _ToolPathPeers:
    """The peer layer as the tool sees it: one send, handed to the served route.

    ``SessionPeers`` is what ``run_send_to_session`` reaches, so this is the
    seam a real tool call crosses; the served route behind it is the real one.
    """

    def __init__(self, served: ServedSessionPeers) -> None:
        self.served = served
        self.sends: list[SessionPeerSendParams] = []

    def client_capabilities(self) -> ClientCapabilities:
        return ClientCapabilities(session_peers=True)

    async def list_peer_sessions(
        self, params: SessionPeerListParams
    ) -> SessionPeerListResponse:
        return SessionPeerListResponse(
            sessions=[PeerSessionSummary(session_id=_TARGET, status="working")]
        )

    async def read_peer_session(
        self, params: SessionPeerReadParams
    ) -> SessionPeerReadResponse:
        return SessionPeerReadResponse(
            session_id=_TARGET, status="working", messages=[]
        )

    async def send_to_peer_session(
        self, params: SessionPeerSendParams
    ) -> SessionPeerSendResponse:
        self.sends.append(params)
        return await self.served.send(params)


@pytest.mark.asyncio
async def test_the_tool_path_reaches_the_hold_on_a_live_grant(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """F1: a real `send_to_session(delivery="queue")` reaches the four calls,
    with no marker on the wire and no widening of the tool schema (ADR 0014).
    """
    monkeypatch.setenv("VIBE_HOME", str(tmp_path))
    grant_file(tmp_path, expires_in_ms=8 * 60 * 60 * 1000)
    routing = _HeldTarget(running=True, step=2)
    peers = _ToolPathPeers(ServedSessionPeers(routing))
    peer = PeerContext(hops_of=lambda session_id: 0, hosts=NO_SESSION_HOSTS)

    answer = await run_send_to_session(
        SendToSessionArgs(session_id=_TARGET, message="steer here", delivery="queue"),
        session_id=_CALLER,
        invocation_id="inv-1",
        peers=cast(Any, peers),
        peer=peer,
    )

    assert peers.sends[0].steer is False
    assert peers.sends[0].delivery == "queue"
    assert peers.sends[0].report is False
    assert routing.methods() == [
        "session/read",
        "turn/talk/open",
        "session/read",
        "turn/talk/message",
        "turn/talk/resume",
    ]
    assert answer.session_id == _TARGET


class _HolderChannel:
    """The channel that holds the target, as a peer route reaches it."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, str]] = []

    async def answer_held(
        self,
        session_id: str,
        method: str,
        params: dict[str, Any],
        *,
        claimed: Any = None,
        owner: Any = None,
    ) -> dict[str, Any]:
        self.asked.append((session_id, method))
        return {"accepted": True, "lastEventId": 0}


async def _no_lease(session_id: str) -> tuple[bool, int | None]:
    return False, None


@pytest.mark.asyncio
async def test_a_peer_turn_talk_open_reaches_the_holder_unchanged() -> None:
    """Open question 1 of the plan: the router has no method allow list, so a
    peer's talk RPC reaches the channel that holds the target, which is where
    the step gate and the hold live. The refusal a peer gets there today comes
    from the backend's root check, not from the route.
    """
    channel = _HolderChannel()

    answer = await answer_held_session(
        _TARGET,
        "turn/talk/open",
        {"sessionId": _TARGET, "expectedTurnId": "turn-1"},
        open_sessions=cast(OpenSessions, channel),
        process_peers=None,
        lease_holder=_no_lease,
    )

    assert answer == {"accepted": True, "lastEventId": 0}
    assert channel.asked == [(_TARGET, "turn/talk/open")]


class _PreSteerSendParams(ProtocolModel):
    """The send params as a server before MTY-1469 has them: strict, three fields."""

    target_session_id: str
    text: str
    idempotency_key: str
    sender: SessionMessageSender


def test_an_older_server_refuses_the_steer_marker() -> None:
    """ADR 0014 version skew: a newer client's marker is an unknown field to an
    older server, which answers invalidParams and delivers nothing.
    """
    wire = steer().model_dump(mode="json", by_alias=True)

    assert wire["steer"] is True
    with pytest.raises(ValidationError):
        _PreSteerSendParams.model_validate(wire)


def test_the_marker_is_absent_from_an_ordinary_send() -> None:
    wire = SessionPeerSendParams(
        target_session_id=_TARGET,
        text="a plain word",
        idempotency_key="k-3",
        sender=_SENDER,
    ).model_dump(mode="json", by_alias=True)

    assert "steer" not in wire


def _pre_step_turn() -> Any:
    """`PublicTurn` as a client before MTY-1469 has it: every field but `step`."""
    build = cast(Any, create_model)
    return build(
        "_PreStepTurn",
        __base__=ProtocolModel,
        **{
            name: (field.annotation, field)
            for name, field in PublicTurn.model_fields.items()
            if name != "step"
        },
    )


def test_an_older_client_refuses_the_step_field() -> None:
    """ADR 0014 version skew for `PublicTurn.step`: the app server and the
    runtime ship together, so the skew window is the client, the same window as
    the send marker. The field is additive with a default of zero and omitted
    while zero, and an older client's strict turn refuses a state carrying it.
    """
    turn = PublicTurn(
        id="turn-1",
        session_id="session-1",
        status=PublicTurnStatus.IN_PROGRESS,
        started_at=1,
        step=1,
    )
    wire = turn.model_dump(mode="json", by_alias=True)

    assert wire["step"] == 1
    with pytest.raises(ValidationError) as refused:
        _pre_step_turn().model_validate(wire)
    assert "step" in str(refused.value)
    older = _pre_step_turn().model_validate({
        key: value for key, value in wire.items() if key != "step"
    })
    assert PublicTurn.model_validate(older.model_dump()).step == 0


def _governed_entry() -> MessageHistoryEntry:
    """One user word of Turn ``turn-1``, the Turn a granted steer joined."""
    return MessageHistoryEntry(
        id="entry-1",
        index=1,
        turn_id="turn-1",
        generation_status="complete",
        created_at=1,
        updated_at=1,
        role="user",
    )


def test_a_word_from_a_runtime_projects_as_governor() -> None:
    """The display half: `message_source` answers a runtime's word with the
    governor source when the caller knows the entry's origin, and the projection
    now stamps that origin on the entry (plan 3.3, step C).
    """
    entry = MessageHistoryEntry(
        id="entry-1",
        index=1,
        turn_id="turn-1",
        generation_status="complete",
        created_at=1,
        updated_at=1,
        role="user",
    )

    assert message_source(entry, None, GOVERNOR_ORIGIN) == "governor"
    assert message_source(entry, None) is None


def test_a_governed_turn_puts_its_origin_on_the_entry() -> None:
    """MTY-1469 step C: the word a granted steer puts in the held Turn carries
    the governor's origin, so the projection answers `governor` for it.
    """
    projection = ApiHistoryProjection("session-1", ())
    projection.note_governed_turn("turn-1")

    projection.apply(HistoryEntryAddedEvent(entry=_governed_entry()))

    assert projection.raw_entries[-1]["source"] == "governor"


def test_an_ungoverned_turn_reads_as_before() -> None:
    """The stamp is the steer's alone: the same entry, in a Turn no steer
    joined, keeps the source the projection already gave it.
    """
    projection = ApiHistoryProjection("session-1", ())

    projection.apply(HistoryEntryAddedEvent(entry=_governed_entry()))

    assert projection.raw_entries[-1]["source"] == "turn_start"


def test_a_read_of_the_same_entry_still_names_the_governor() -> None:
    """A read shows the word again: the projection keeps the Turn a steer
    joined, so the entry carries the origin after a reset too.
    """
    projection = ApiHistoryProjection("session-1", ())
    projection.note_governed_turn("turn-1")

    projection.reset([_governed_entry()])

    assert projection.raw_entries[-1]["source"] == "governor"


def test_a_batch_names_the_turn_a_governor_holds() -> None:
    """The path asks the adapter which Turns a granted steer holds, once per
    batch, and hands them to the projection.
    """
    batch = StreamBatch(
        events=(cast(Any, HistoryEntryAddedEvent(entry=_governed_entry())),)
    )

    assert _governed_turns(batch, lambda turn_id: turn_id == "turn-1") == ["turn-1"]
    assert _governed_turns(batch, lambda turn_id: False) == []


@pytest.mark.asyncio
async def test_only_a_governed_hold_names_a_steered_turn(tmp_path: Path) -> None:
    """The predicate the projection is fed answers for the talk calls a
    governor's steer opened, and for no other hold.
    """
    adapter = _inert_adapter(_RecordingSession(), None, str(tmp_path))
    adapter._commands = _TalkCommands()

    await adapter.talk_open(
        TurnTalkOpenParams(session_id=adapter.session_id, expected_turn_id="turn-1")
    )
    assert adapter.steered_by_governor("turn-1") is False

    with dispatch_origin(GOVERNOR_ORIGIN):
        await adapter.talk_open(
            TurnTalkOpenParams(session_id=adapter.session_id, expected_turn_id="turn-2")
        )
    assert adapter.steered_by_governor("turn-2") is True


@pytest.mark.asyncio
async def test_a_batch_after_the_resume_still_names_the_governor(
    tmp_path: Path,
) -> None:
    """N1: the word's batch can land after `talk_resume` popped the hold, so the
    Turn is remembered from the message and its entry still projects governor.
    """
    adapter = _inert_adapter(_RecordingSession(), None, str(tmp_path))
    adapter._commands = _TalkCommands()

    with dispatch_origin(GOVERNOR_ORIGIN):
        await adapter.talk_open(
            TurnTalkOpenParams(session_id=adapter.session_id, expected_turn_id="turn-1")
        )
        await adapter.talk_message(
            TurnTalkMessageParams(
                session_id=adapter.session_id,
                expected_turn_id="turn-1",
                message=[TextContentBlock(text="ship it")],
            )
        )
    await adapter.talk_resume(
        TurnTalkResumeParams(session_id=adapter.session_id, expected_turn_id="turn-1")
    )

    batch = StreamBatch(
        events=(cast(Any, HistoryEntryAddedEvent(entry=_governed_entry())),)
    )
    projection = ApiHistoryProjection("session-1", ())
    for turn_id in _governed_turns(batch, adapter.steered_by_governor):
        projection.note_governed_turn(turn_id)
    projection.apply(cast(Any, batch.events[0]))

    assert projection.raw_entries[-1]["source"] == "governor"


def test_the_public_entry_keeps_the_origin_off_the_wire() -> None:
    """N2: the stamp rides the entry's annotations, which the public entry model
    does not carry, so a client sees the source and never the annotation.
    """
    projection = ApiHistoryProjection("session-1", ())
    projection.note_governed_turn("turn-1")

    projection.apply(HistoryEntryAddedEvent(entry=_governed_entry()))
    public = projection.history[-1].model_dump(mode="json", by_alias=True)

    assert public["source"] == "governor"
    assert "annotations" not in public
    assert "vibe.origin" not in json.dumps(public)


class _TalkCommands:
    """The adapter's talk commands, recorded; the hold lifecycle is the subject."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def talk_open(self, params: TurnTalkOpenParams) -> Any:
        self.calls.append("open")
        return SimpleNamespace(
            response=SimpleNamespace(last_event_id=0), after_response=None
        )

    async def talk_message(self, params: TurnTalkMessageParams) -> Any:
        self.calls.append("message")
        return SimpleNamespace(
            response=SimpleNamespace(last_event_id=0), after_response=None
        )

    async def talk_resume(self, params: TurnTalkResumeParams) -> Any:
        self.calls.append("resume")
        return SimpleNamespace(
            response=SimpleNamespace(last_event_id=0), after_response=None
        )


def _turn_named(turn_id: str, *, held: bool, status: str) -> Any:
    """The state item the adapter reads a hold's opening and ending from."""
    return SimpleNamespace(
        latest_turn=SimpleNamespace(id=turn_id, status=status, held=held)
    )


@pytest.mark.asyncio
async def test_the_adapter_emits_one_event_per_lifecycle_step(
    tmp_path: Path, telemetry_events: list[dict[str, Any]]
) -> None:
    """F7: a client's own hold is instrumented too, with origin `user` and no
    grant, and each of the five events fires once per lifecycle step.
    """
    adapter = _inert_adapter(_RecordingSession(), None, str(tmp_path))
    adapter._commands = _TalkCommands()
    resumed, ended = "turn-1", "turn-2"

    await adapter.talk_open(
        TurnTalkOpenParams(session_id=adapter.session_id, expected_turn_id=resumed)
    )
    adapter._record_talk_hold_state(
        cast(Any, _turn_named(resumed, held=True, status="in_progress"))
    )
    await adapter.talk_message(
        TurnTalkMessageParams(
            session_id=adapter.session_id,
            expected_turn_id=resumed,
            message=[TextContentBlock(text="steer here")],
        )
    )
    await adapter.talk_resume(
        TurnTalkResumeParams(session_id=adapter.session_id, expected_turn_id=resumed)
    )
    await adapter.talk_open(
        TurnTalkOpenParams(session_id=adapter.session_id, expected_turn_id=ended)
    )
    adapter._record_talk_hold_state(
        cast(Any, _turn_named(ended, held=True, status="in_progress"))
    )
    adapter._record_talk_hold_state(
        cast(Any, _turn_named(ended, held=False, status="completed"))
    )

    names = [event["event_name"] for event in telemetry_events]
    assert names == [
        "vibe.talk_hold.requested",
        "vibe.talk_hold.opened",
        "vibe.talk_hold.message",
        "vibe.talk_hold.resumed",
        "vibe.talk_hold.requested",
        "vibe.talk_hold.opened",
        "vibe.talk_hold.dissolved",
    ]
    properties = [event["properties"] for event in telemetry_events]
    assert {event["origin"] for event in properties} == {"user"}
    requested = [event for event in properties if "grant" in event]
    assert len(requested) == 2
    assert {event["grant"] for event in requested} == {"none"}
    assert properties[0]["session_id"] == adapter.session_id
    assert properties[2]["chars"] == len("steer here")
    assert properties[6]["cause"] == "turn_end"


class _SteppedSession(_RecordingSession):
    """The runtime state reports one running turn at step one, as Core does."""

    async def read(self, params: Any) -> Any:
        result = await super().read(params)
        # The wire shape the runtime sends: camelCase, and `step` present only
        # once the turn has crossed a tool boundary (MTY-1469).
        turn = InProgressPublicTurn.model_validate({
            "id": "turn-1",
            "sessionId": self.session_id,
            "status": "in_progress",
            "startedAt": 1,
            "step": 1,
        })
        state = result.snapshot.state
        state = state.model_copy(
            update={
                "session": state.session.model_copy(
                    update={"status": RunningSessionStatus(active_turn_id="turn-1")}
                ),
                "latest_turn": turn,
            }
        )
        return SimpleNamespace(
            snapshot=result.snapshot.model_copy(update={"state": state})
        )


def _runtime_turn(**overrides: Any) -> InProgressPublicTurn:
    """One running turn as the runtime's wire carries it."""
    fields: dict[str, Any] = {
        "id": "turn-1",
        "sessionId": "session-1",
        "status": "in_progress",
        "startedAt": 1,
    }
    fields.update(overrides)
    return InProgressPublicTurn.model_validate(fields)


def test_a_runtime_turn_carries_its_step_and_leaves_zero_off_the_wire() -> None:
    """MTY-1469 on the runtime model: `step` parses, dumps when set, stays off
    the wire while zero, and an unknown field is still refused (ADR 0014).
    """
    stepped = _runtime_turn(step=1)
    assert stepped.model_dump(mode="json", by_alias=True)["step"] == 1

    zero = _runtime_turn()
    assert "step" not in zero.model_dump(mode="json", by_alias=True)

    with pytest.raises(ValidationError):
        _runtime_turn(stepNumber=1)


@pytest.mark.asyncio
async def test_the_adapter_read_reports_the_core_step(tmp_path: Path) -> None:
    """F10: `PublicTurn.step` over the adapter's own read, from a state the
    runtime can parse and send. The projection copies the step into the public
    turn.
    """
    adapter = _inert_adapter(_SteppedSession(), None, str(tmp_path))

    answer = await adapter.read(SessionReadParams(session_id=adapter.session_id))

    turn = answer.state.turns[0]
    assert turn.step == 1
    assert turn.id == "turn-1"
