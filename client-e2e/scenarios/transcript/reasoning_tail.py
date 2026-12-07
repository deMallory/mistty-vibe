"""While a turn thinks with reasoning rows hidden, the loading line shows the reasoning tail's last line (MTY-1252)."""

from __future__ import annotations

from e2e.app_server.events import _added, _entry, _updated, turn_started, user_msg
from e2e.app_server.scenario import Timeline, take_snapshot

env = {"VIBE_INPUT_GRACE_PERIOD_MS": "0", "VIBE_TYPING_GRACE_PERIOD_MS": "0"}

# showThinkingNodes stays off, so the reasoning row stays folded while the turn runs.
handshake = {
    "config/read": {"config": {"showThinkingNodes": False}},
    "runtime/read": {"runtime": {"config": {"showThinkingNodes": False}}},
}


def _reasoning(entry_id: str, text: str) -> dict:
    return _entry(
        "reasoning", entry_id=entry_id, generation_status="in_progress", text=text
    )


timeline: Timeline = [
    "think hard\r",
    turn_started(),
    user_msg("think hard"),
    _added(_reasoning("reasoning-1", "First line of thought.\nSecond line of thought")),
    _updated(
        "reasoning-1",
        [
            {
                "op": "replace",
                "path": "/text",
                "value": "First line.\nSecond line.\nThird line is the live tail",
            }
        ],
    ),
    take_snapshot(),
]

screen_contains = ("Thinking", "Third line is the live tail")
screen_excludes = ("First line of thought", "Second line of thought")
