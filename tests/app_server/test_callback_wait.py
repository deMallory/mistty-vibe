"""A question or approval notifies once, at ten minutes, and not before (MTY-531)."""

from __future__ import annotations

import asyncio

import pytest

from vibe.app_server._callback_wait import CALLBACK_WAITED, WAIT_SECONDS, CallbackWaits
from vibe.app_server._effect_models import GenericEffectDetail
from vibe.app_server._model import ProtocolModel
from vibe.app_server.models import (
    ApprovalCallbackDetail,
    OpenCallbackState,
    PublicCallbackEntry,
    PublicEntryGenerationStatus,
    UserInputCallbackDetail,
    UserQuestion,
    UserQuestionRequest,
)
from vibe.app_server.protocol import CallbackWaitedParams
from vibe.utils.tool_presentation import EffectCallDisplay


class _AdvanceClock:
    """Sleep advances time, so a wait crosses ten minutes without real waiting."""

    def __init__(self) -> None:
        self.now_s = 0.0

    def now(self) -> float:
        return self.now_s

    async def sleep(self, seconds: float) -> None:
        self.now_s += seconds


class _FrozenClock:
    """Sleep never returns, so a wait never crosses."""

    def now(self) -> float:
        return 0.0

    async def sleep(self, seconds: float) -> None:
        del seconds
        await asyncio.Event().wait()


def _callback(
    callback_id: str = "cb-1", title: str = "May I write that file?"
) -> PublicCallbackEntry:
    effect = GenericEffectDetail(
        tool_name="example",
        input={"value": "ok"},
        display=EffectCallDisplay(summary="example", status_text="Running"),
    )
    return PublicCallbackEntry(
        id=f"callback:{callback_id}",
        session_id="root",
        turn_id="turn-1",
        created_at=1,
        updated_at=1,
        generation_status=PublicEntryGenerationStatus.IN_PROGRESS,
        callback_id=callback_id,
        title=title,
        detail=ApprovalCallbackDetail(effect=effect),
        state=OpenCallbackState(),
    )


def _user_input_callback(callback_id: str = "cb-q") -> PublicCallbackEntry:
    request = UserQuestionRequest(
        questions=[
            UserQuestion(
                question="Commit now?",
                options=[
                    {"label": "Yes", "description": ""},
                    {"label": "No", "description": ""},
                ],
            )
        ]
    )
    entry = _callback(callback_id)
    return entry.model_copy(update={"detail": UserInputCallbackDetail(request=request)})


class _Notes:
    def __init__(self) -> None:
        self.items: list[tuple[str, ProtocolModel]] = []

    async def __call__(self, method: str, params: ProtocolModel) -> None:
        self.items.append((method, params))

    def waited(self) -> list[CallbackWaitedParams]:
        return [
            params
            for method, params in self.items
            if method == CALLBACK_WAITED and isinstance(params, CallbackWaitedParams)
        ]


def _waits(
    notes: _Notes,
    clock: _AdvanceClock | _FrozenClock,
    open_ids: set[tuple[str, str]] | None = None,
) -> CallbackWaits:
    open = open_ids if open_ids is not None else {("root", "cb-1")}

    async def _open() -> set[tuple[str, str]] | None:
        return open

    return CallbackWaits(notes, open_ids=_open, clock=clock, wait_seconds=WAIT_SECONDS)


async def _settle(waits: CallbackWaits) -> None:
    for record in list(waits._pending.values()):
        if record.task is not None and not record.task.done():
            await asyncio.wait([record.task])


@pytest.mark.asyncio
async def test_one_notice_at_ten_minutes_with_the_waited_duration() -> None:
    notes, clock = _Notes(), _AdvanceClock()
    waits = _waits(notes, clock)
    await waits.opened(_callback())
    await _settle(waits)

    (notice,) = notes.waited()
    assert (notice.session_id, notice.callback_id, notice.kind) == (
        "root",
        "cb-1",
        "approval",
    )
    assert notice.waited_ms == int(WAIT_SECONDS * 1000)
    await waits.stop()


@pytest.mark.asyncio
async def test_no_notice_before_ten_minutes() -> None:
    notes, clock = _Notes(), _FrozenClock()
    waits = _waits(notes, clock)
    await waits.opened(_callback())
    await asyncio.sleep(0)

    assert notes.waited() == []
    await waits.stop()


@pytest.mark.asyncio
async def test_an_answered_callback_never_notifies() -> None:
    notes, clock = _Notes(), _AdvanceClock()
    waits = _waits(notes, clock)
    await waits.opened(_callback())
    await waits.close("cb-1")
    await _settle(waits)

    assert notes.waited() == []


@pytest.mark.asyncio
async def test_retain_drops_a_timer_whose_callback_closed() -> None:
    notes, clock = _Notes(), _AdvanceClock()
    waits = _waits(notes, clock, open_ids=set())
    await waits.opened(_callback())
    await waits.retain()
    await _settle(waits)

    assert notes.waited() == []


@pytest.mark.asyncio
async def test_one_timer_per_callback_id() -> None:
    notes, clock = _Notes(), _AdvanceClock()
    waits = _waits(notes, clock)
    await waits.opened(_callback())
    await waits.opened(_callback())
    await _settle(waits)

    assert len(notes.waited()) == 1
    await waits.stop()


@pytest.mark.asyncio
async def test_a_user_input_question_is_noticed_the_same_way() -> None:
    notes, clock = _Notes(), _AdvanceClock()
    waits = _waits(notes, clock, open_ids={("root", "cb-q")})
    await waits.opened(_user_input_callback())
    await _settle(waits)

    (notice,) = notes.waited()
    assert notice.kind == "user_input"
    await waits.stop()


@pytest.mark.asyncio
async def test_the_notice_title_is_bounded() -> None:
    from vibe.app_server._governance_feed import MAX_CHARS

    notes, clock = _Notes(), _AdvanceClock()
    waits = _waits(notes, clock)
    await waits.opened(_callback(title="x" * (MAX_CHARS + 50)))
    await _settle(waits)

    (notice,) = notes.waited()
    assert len(notice.title) == MAX_CHARS
    await waits.stop()
