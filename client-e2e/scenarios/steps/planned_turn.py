"""A planned turn renders its plan, live step row, settle and recap (MTY-1250 slice 1)."""

from __future__ import annotations

from e2e.app_server.events import (
    _added,
    _entry,
    _updated,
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
    "migrate the store\r",
    turn_started(),
    user_msg("migrate the store"),
    _added(
        _step(
            "step-t1-plan",
            "plan",
            "1. Read the schema\n2. Write the migration\n3. Drop the old table",
        )
    ),
    _added(_step("step-t1-1", "step", "Reading the schema", in_progress=True)),
    _updated(
        "step-t1-1",
        [{"op": "replace", "path": "/generationStatus", "value": "completed"}],
    ),
    _added(_step("step-t1-2", "step", "Writing the migration", in_progress=True)),
    _added(
        _step(
            "step-t1-recap",
            "recap",
            "1 of 3 items done\nWhat changed:\n- Read the schema\nWhat is next:\n- Write the migration\n- Drop the old table",
        )
    ),
    turn_completed(),
    take_snapshot(),
]

screen_contains = (
    "1. Read the schema",
    "2. Write the migration",
    "Reading the schema",
    "Writing the migration",
    "1 of 3 items done",
)
