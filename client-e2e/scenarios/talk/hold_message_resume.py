"""`/talk` holds the busy turn, prompts talk into it, and `/talk resume` releases it."""

from __future__ import annotations

from e2e.app_server.events import assistant_msg, held_snapshot, turn_started, user_msg
from e2e.app_server.scenario import Timeline, take_snapshot

request_methods = {"turn/talk/open", "turn/talk/message", "turn/talk/resume"}
handshake = {
    "turn/talk/open": {"accepted": True, "lastEventId": 5},
    "turn/talk/message": {"accepted": True, "lastEventId": 6},
    "turn/talk/resume": {"accepted": True, "lastEventId": 7},
}

_work = user_msg("refactor the parser", entry_id="work")
_progress = assistant_msg("Mapping the call sites.", entry_id="progress")
_reply = assistant_msg("Understood, skipping the vendored copy.", entry_id="reply")

on_request = {
    "turn/talk/open": [held_snapshot()],
    "turn/talk/message": [_reply],
    "turn/talk/resume": [held_snapshot(held=False)],
}

# The first release counts the three events below plus the queue update the
# harness adds after `turn/started`.
timeline: Timeline = [
    "refactor the parser\r",
    turn_started(),
    _work,
    _progress,
    {"release": 4},
    "/talk\r",
    take_snapshot(),
    "skip the vendored copy\r",
    take_snapshot(),
    "/talk resume\r",
    take_snapshot(),
]

# The held label is pinned by the first snapshot; the hold is gone at the end.
screen_contains = ("Understood, skipping the vendored copy.",)
screen_excludes = ("Held for a talk",)
