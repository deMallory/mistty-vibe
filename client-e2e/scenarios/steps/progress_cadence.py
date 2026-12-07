"""A long turn posts periodic progress rows between step rows (MTY-1250 slice 2)."""

from __future__ import annotations

from e2e.app_server.events import (
    _added,
    _entry,
    turn_completed,
    turn_started,
    user_msg,
)
from e2e.app_server.scenario import Timeline, take_snapshot

env = {"VIBE_INPUT_GRACE_PERIOD_MS": "0", "VIBE_TYPING_GRACE_PERIOD_MS": "0"}


def _step(entry_id: str, kind: str, text: str, *, in_progress: bool = False) -> dict:
    return _entry(
        "message",
        entry_id=entry_id,
        generation_status="in_progress" if in_progress else "completed",
        role="step",
        source="harness",
        stepKind=kind,
        content=[{"type": "text", "text": text}],
        userDisplayContent=None,
    )


timeline: Timeline = [
    "watch the long turn\r",
    turn_started(),
    user_msg("watch the long turn"),
    _added(
        _step(
            "step-t1-plan",
            "plan",
            "1. Read the schema\n2. Write the migration",
        )
    ),
    _added(_step("step-t1-1", "step", "Reading the schema", in_progress=True)),
    _added(_step("step-t1-progress-1", "progress", "Turn running: 3 tool calls, 2 min")),
    _added(_step("step-t1-progress-2", "progress", "Turn running: 5 tool calls, 4 min")),
    _added(_step("step-t1-2", "step", "Writing the migration", in_progress=True)),
    _added(
        _step(
            "step-t1-recap",
            "recap",
            "1 of 2 items done\nWhat changed:\n- Read the schema\nWhat is next:\n- Write the migration",
        )
    ),
    turn_completed(),
    take_snapshot(),
]

screen_contains = (
    "1. Read the schema",
    "Reading the schema",
    "Turn running: 3 tool calls, 2 min",
    "Turn running: 5 tool calls, 4 min",
    "Writing the migration",
    "1 of 2 items done",
)
