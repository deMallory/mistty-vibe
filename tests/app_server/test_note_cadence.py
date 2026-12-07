"""The progress cadence reads only the events that carry a payload (MTY-1257)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

import pytest

from mistralai_vibe_local_harness.session_api.app_server.session.models import (
    Event,
    TurnStartedEvent,
    TurnState,
    TurnTerminatedEvent,
)
from mistralai_vibe_local_harness.vibe._session_api_extensions import (
    StreamBatch,
    VibeExtensionEvent,
)
from vibe.app_server._session_api_path import SessionApiPath
from vibe.app_server._session_api_session import AppliedBatch
from vibe.app_server._session_api_streams import SessionBatch

SESSION_ID = "session-1"


def _path() -> SessionApiPath:
    """A path with no adapter: the cadence loop needs nothing else."""
    return SessionApiPath(
        cast(Any, object()), cast(Any, SimpleNamespace(approvals=None))
    )


def _event(payload: Any, event_id: str) -> Event:
    return Event(eventId=event_id, emittedAt=1, sessionId=SESSION_ID, payload=payload)


def _payloadless(event_id: str) -> VibeExtensionEvent:
    """The external runtime's `vibe.*` item, which has no `payload` attribute."""
    return VibeExtensionEvent(
        event_id=event_id,
        emitted_at=1,
        session_id=SESSION_ID,
        type="vibe.notice",
        data={},
    )


def _turn_state() -> TurnState:
    return TurnState(id="turn-1", status="running", started_at=1)


def _batch(*events: Any) -> SessionBatch:
    return SessionBatch(SESSION_ID, StreamBatch(events=events))


@pytest.mark.asyncio
async def test_a_payloadless_event_before_a_turn_start_still_arms_the_timer() -> None:
    path = _path()
    batch = _batch(
        _payloadless("test:1"), _event(TurnStartedEvent(turn=_turn_state()), "test:2")
    )

    path._note_cadence(batch, AppliedBatch())

    assert path._progress.turn_id == "turn-1"
    path._progress.cancel()


@pytest.mark.asyncio
async def test_a_payloadless_event_before_a_turn_end_still_cancels_the_timer() -> None:
    path = _path()
    path._note_cadence(
        _batch(
            _payloadless("test:1"),
            _event(TurnStartedEvent(turn=_turn_state()), "test:2"),
        ),
        AppliedBatch(),
    )
    assert path._progress.turn_id == "turn-1"

    path._note_cadence(
        _batch(
            _payloadless("test:3"),
            _event(TurnTerminatedEvent(turn=_turn_state()), "test:4"),
        ),
        AppliedBatch(),
    )

    assert path._progress.turn_id is None
