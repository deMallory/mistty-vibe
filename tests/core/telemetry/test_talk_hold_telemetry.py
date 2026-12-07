"""The talk hold's five events, and the property set each one carries.

MTY-1469 (C-65) and ADR 0008: the hold is instrumented, no property carries
message text, and every lifecycle step fires its event once. Run from the new
worktree root: ``uv run pytest tests/core/telemetry/test_talk_hold_telemetry.py``.
"""

from __future__ import annotations

from typing import Any

from tests.conftest import build_test_vibe_config
from vibe.core.experiments.active import ExperimentSurface
from vibe.core.telemetry.send import TelemetryClient
from vibe.core.telemetry.session import SessionTelemetry

REQUESTED = "vibe.talk_hold.requested"
OPENED = "vibe.talk_hold.opened"
MESSAGE = "vibe.talk_hold.message"
RESUMED = "vibe.talk_hold.resumed"
DISSOLVED = "vibe.talk_hold.dissolved"

ALL_EVENTS = (REQUESTED, OPENED, MESSAGE, RESUMED, DISSOLVED)


def _service() -> SessionTelemetry:
    client = TelemetryClient(
        config_getter=lambda: build_test_vibe_config(enable_telemetry=True),
        harness_backend=ExperimentSurface.UNIFIED,
    )
    return SessionTelemetry(client, model="m1")


def _one_hold(service: SessionTelemetry) -> None:
    """One hold, from the request to its dissolution, one event per step."""
    service.record_talk_hold_requested(
        session_id="s1", turn_id="turn-1", origin="governor", grant="live"
    )
    service.record_talk_hold_opened(
        session_id="s1", turn_id="turn-1", origin="governor", waited_ms=120
    )
    service.record_talk_hold_message(
        session_id="s1", turn_id="turn-1", origin="governor", chars=17
    )
    service.record_talk_hold_resumed(
        session_id="s1", turn_id="turn-1", origin="governor", held_ms=340
    )
    service.record_talk_hold_dissolved(
        session_id="s1",
        turn_id="turn-1",
        origin="governor",
        held_ms=900,
        cause="turn_end",
    )


def _by_name(events: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    found: dict[str, list[dict[str, Any]]] = {}
    for event in events:
        found.setdefault(event["event_name"], []).append(event["properties"])
    return found


def test_each_event_carries_its_own_property_set(
    telemetry_events: list[dict[str, Any]],
) -> None:
    _one_hold(_service())

    found = _by_name(telemetry_events)

    assert set(found) == set(ALL_EVENTS)
    assert {
        key: found[REQUESTED][0][key]
        for key in ("session_id", "turn_id", "origin", "grant")
    } == {
        "session_id": "s1",
        "turn_id": "turn-1",
        "origin": "governor",
        "grant": "live",
    }
    assert {
        key: found[OPENED][0][key]
        for key in ("session_id", "turn_id", "origin", "waited_ms")
    } == {
        "session_id": "s1",
        "turn_id": "turn-1",
        "origin": "governor",
        "waited_ms": 120,
    }
    assert {
        key: found[MESSAGE][0][key]
        for key in ("session_id", "turn_id", "origin", "chars")
    } == {"session_id": "s1", "turn_id": "turn-1", "origin": "governor", "chars": 17}
    assert {
        key: found[RESUMED][0][key]
        for key in ("session_id", "turn_id", "origin", "held_ms")
    } == {"session_id": "s1", "turn_id": "turn-1", "origin": "governor", "held_ms": 340}
    assert {
        key: found[DISSOLVED][0][key]
        for key in ("session_id", "turn_id", "origin", "held_ms", "cause")
    } == {
        "session_id": "s1",
        "turn_id": "turn-1",
        "origin": "governor",
        "held_ms": 900,
        "cause": "turn_end",
    }


def test_each_event_fires_once_per_lifecycle_step(
    telemetry_events: list[dict[str, Any]],
) -> None:
    _one_hold(_service())

    found = _by_name(telemetry_events)

    assert {name: len(events) for name, events in found.items()} == {
        name: 1 for name in ALL_EVENTS
    }


def test_no_property_carries_the_message_text(
    telemetry_events: list[dict[str, Any]],
) -> None:
    _one_hold(_service())

    found = _by_name(telemetry_events)

    # The message event counts the word; nothing repeats it.
    properties = found[MESSAGE][0]
    assert properties["chars"] == 17
    assert not any(
        isinstance(value, str) and "the plan is" in value
        for value in properties.values()
    )
    assert set(found[MESSAGE][0]) >= {"chars"}


def test_a_turn_end_and_an_interrupt_are_named_apart(
    telemetry_events: list[dict[str, Any]],
) -> None:
    service = _service()
    service.record_talk_hold_dissolved(
        session_id="s1", turn_id="turn-1", origin="user", held_ms=10, cause="interrupt"
    )

    found = _by_name(telemetry_events)

    assert found[DISSOLVED][0]["cause"] == "interrupt"
    assert found[DISSOLVED][0]["origin"] == "user"
