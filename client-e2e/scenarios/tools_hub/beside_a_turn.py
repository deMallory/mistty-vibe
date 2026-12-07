"""`/tools` beside a running turn: no pause and no interrupt, and the turn ends (MTY-1253)."""

from __future__ import annotations

from e2e.app_server.events import assistant_msg, turn_completed, turn_started, user_msg
from e2e.app_server.scenario import Timeline, take_snapshot

request_methods = {"internal_tools/read"}
handshake = {"internal_tools/read": {"modules": []}}

timeline: Timeline = [
    "hi\r",
    turn_started(),
    user_msg("hi"),
    assistant_msg("Working on it."),
    {"release": 4},
    "/tools\r",
    take_snapshot(),
    "\x1b",
    turn_completed(),
    take_snapshot(),
]

screen_contains = ("Working on it.",)
