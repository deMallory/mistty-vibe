"""The status question asked on an uncommitted turn end (MTY-1249 slice 2, MTY-913)."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any, cast

import pytest

from vibe.app_server._status_question import (
    MAX_QUESTIONS_PER_HOUR,
    QUESTION,
    QueuedQuestion,
    StatusQuestion,
)
from vibe.app_server._uncommitted_turn import TreeSnapshot
from vibe.app_server.models import PublicTurn, PublicTurnStatus, UncommittedTurn
from vibe.app_server.protocol import (
    TurnEnqueueParams,
    TurnEnqueueResponse,
    TurnQueueRemoveParams,
    TurnStartedParams,
)
from vibe.app_server.server import AppServer

FLAG = UncommittedTurn(modified=1, untracked=0)
DIRTY = TreeSnapshot("a" * 40, frozenset({("notes.md", ".M")}))
DIRTIER = TreeSnapshot("a" * 40, frozenset({("notes.md", ".M"), ("x.py", ".M")}))


def _started(queue_item_id: str | None) -> TurnStartedParams:
    return TurnStartedParams(
        event_id=0,
        emitted_at=0,
        session_id="root",
        turn=PublicTurn(
            id="turn",
            session_id="root",
            status=PublicTurnStatus.IN_PROGRESS,
            started_at=0,
            queue_item_id=queue_item_id,
        ),
    )


class Ports:
    def __init__(self) -> None:
        self.asked = 0
        self.started = 0
        self.dropped: list[str] = []
        self.gate: asyncio.Event | None = None

    async def ask(self, _session_id: str) -> QueuedQuestion | None:
        self.asked += 1
        if self.gate is not None:
            await self.gate.wait()
        return QueuedQuestion(f"q{self.asked}", self._start)

    def _start(self) -> None:
        self.started += 1

    async def drop(self, _session_id: str, queue_item_id: str) -> None:
        self.dropped.append(queue_item_id)


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


async def _settle(question: StatusQuestion) -> None:
    while question._tasks:
        await asyncio.wait(set(question._tasks))


def _question(
    clock: Clock | None = None, *, enabled: bool = True
) -> tuple[StatusQuestion, Ports]:
    ports = Ports()
    question = StatusQuestion(ports.ask, ports.drop, clock=clock or Clock())
    question.retarget("root", enabled=enabled)
    return question, ports


async def _ask_and_answer(question: StatusQuestion, ports: Ports) -> None:
    """A flagged turn end, then the question's own turn starting."""
    question.on_flag("root", FLAG, DIRTY)
    await _settle(question)
    question.observe("root", "turn/started", _started(f"q{ports.asked}"))


@pytest.mark.asyncio
async def test_a_flagged_turn_queues_one_question() -> None:
    question, ports = _question()

    question.on_flag("root", FLAG, DIRTY)
    question.on_flag("root", FLAG, DIRTY)
    await _settle(question)

    assert (ports.asked, ports.started) == (1, 1)
    assert question._waiting == "q1"


@pytest.mark.asyncio
async def test_the_answer_turn_does_not_ask_again() -> None:
    question, ports = _question()
    await _ask_and_answer(question, ports)

    question.on_flag("root", FLAG, DIRTIER)
    await _settle(question)

    assert ports.asked == 1
    assert ports.dropped == []


@pytest.mark.asyncio
async def test_a_tree_already_asked_about_is_not_asked_again() -> None:
    question, ports = _question()
    await _ask_and_answer(question, ports)
    question.observe("root", "turn/started", _started(None))

    question.on_flag("root", FLAG, DIRTY)
    await _settle(question)
    assert ports.asked == 1

    question.on_flag("root", FLAG, DIRTIER)
    await _settle(question)
    assert ports.asked == 2


@pytest.mark.asyncio
async def test_a_user_turn_first_drops_the_waiting_question() -> None:
    question, ports = _question()
    question.on_flag("root", FLAG, DIRTY)
    await _settle(question)

    question.observe("root", "turn/started", _started("user-item"))
    await _settle(question)

    assert ports.dropped == ["q1"]
    assert question._waiting is None


@pytest.mark.asyncio
async def test_a_turn_started_during_the_enqueue_drops_the_question() -> None:
    question, ports = _question()
    ports.gate = asyncio.Event()
    question.on_flag("root", FLAG, DIRTY)
    await asyncio.sleep(0)

    question.observe("root", "turn/started", _started("peer-item"))
    ports.gate.set()
    await _settle(question)

    assert ports.dropped == ["q1"]
    assert question._waiting is None


@pytest.mark.asyncio
async def test_its_own_turn_started_during_the_enqueue_is_the_answer() -> None:
    question, ports = _question()
    ports.gate = asyncio.Event()
    question.on_flag("root", FLAG, DIRTY)
    await asyncio.sleep(0)

    question.observe("root", "turn/started", _started("q1"))
    ports.gate.set()
    await _settle(question)
    question.on_flag("root", FLAG, DIRTIER)
    await _settle(question)

    assert ports.dropped == []
    assert ports.asked == 1


@pytest.mark.asyncio
async def test_the_hourly_cap_holds_then_resets() -> None:
    clock = Clock()
    question, ports = _question(clock)
    trees = [
        TreeSnapshot("a" * 40, frozenset({(f"f{index}", ".M")})) for index in range(5)
    ]
    for tree in trees[: MAX_QUESTIONS_PER_HOUR + 1]:
        question.on_flag("root", FLAG, tree)
        await _settle(question)
        question.observe("root", "turn/started", _started(f"q{ports.asked}"))
        question.observe("root", "turn/started", _started(None))
    assert ports.asked == MAX_QUESTIONS_PER_HOUR

    clock.now = 3600.0
    question.on_flag("root", FLAG, trees[-1])
    await _settle(question)
    assert ports.asked == MAX_QUESTIONS_PER_HOUR + 1


@pytest.mark.asyncio
async def test_disabled_or_cleared_flag_never_asks() -> None:
    question, ports = _question(enabled=False)
    question.on_flag("root", FLAG, DIRTY)
    enabled, enabled_ports = _question()
    enabled.on_flag("root", None, DIRTY)
    enabled.on_flag("other", FLAG, DIRTY)
    await _settle(question)
    await _settle(enabled)

    assert (ports.asked, enabled_ports.asked) == (0, 0)


@pytest.mark.asyncio
async def test_retarget_clears_the_asked_state() -> None:
    question, ports = _question()
    await _ask_and_answer(question, ports)

    question.retarget("other", enabled=True)
    question.on_flag("other", FLAG, DIRTY)
    await _settle(question)

    assert ports.asked == 2


class _FakeRoot:
    """The ports `_ask_status_question` and `_drop_status_question` use."""

    def __init__(self, *, waits: bool) -> None:
        self.waits = waits
        self.enqueued: list[TurnEnqueueParams] = []
        self.removed: list[str] = []
        self.drains = 0

    async def enqueue_turn(self, params: TurnEnqueueParams) -> Any:
        self.enqueued.append(params)
        return SimpleNamespace(
            response=TurnEnqueueResponse(
                queue_item_id="q1", waits=self.waits, turn_id=None
            ),
            after_response=self._drain,
        )

    def _drain(self) -> None:
        self.drains += 1

    async def remove_queued_turn(self, params: TurnQueueRemoveParams) -> Any:
        self.removed.append(params.queue_item_id)
        return SimpleNamespace(after_response=None)


def _server_with_root(root: _FakeRoot) -> Any:
    return SimpleNamespace(_root=root)


@pytest.mark.asyncio
async def test_ask_enqueues_the_question_text_when_idle() -> None:
    root = _FakeRoot(waits=False)
    queued = await AppServer._ask_status_question(
        cast(Any, _server_with_root(root)), "root"
    )

    assert queued is not None and queued.queue_item_id == "q1"
    (params,) = root.enqueued
    assert params.session_id == "root"
    block = params.entries[0].content[0]
    assert getattr(block, "text", None) == QUESTION
    assert root.removed == []


@pytest.mark.asyncio
async def test_the_asked_question_starts_by_draining_the_queue() -> None:
    root = _FakeRoot(waits=False)
    queued = await AppServer._ask_status_question(
        cast(Any, _server_with_root(root)), "root"
    )

    # An idle session ends no turn, so nothing else would drain the queue.
    assert queued is not None and queued.start is not None
    queued.start()
    assert root.drains == 1


@pytest.mark.asyncio
async def test_ask_drops_instead_of_queueing_behind_a_running_turn() -> None:
    root = _FakeRoot(waits=True)
    queued = await AppServer._ask_status_question(
        cast(Any, _server_with_root(root)), "root"
    )

    assert queued is None
    assert root.removed == ["q1"]


@pytest.mark.asyncio
async def test_drop_removes_the_queued_question() -> None:
    root = _FakeRoot(waits=False)
    await AppServer._drop_status_question(
        cast(Any, _server_with_root(root)), "root", "q9"
    )

    assert root.removed == ["q9"]
