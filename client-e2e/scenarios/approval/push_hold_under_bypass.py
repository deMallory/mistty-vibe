"""A held lease push under auto-approve still asks, and the screen offers no memo.

The choices and the guard gate below are the ones the gate publishes for a
non-remembering hold, fed as the event a client would receive: this scenario
checks that the screen renders them and nothing else. That the gate computes
them is a server-side row in tests/app_server/approvals/test_gate.py.
"""

from __future__ import annotations

from e2e.app_server.events import (
    tool_approval,
    tool_approval_added,
    turn_started,
    user_msg,
)
from e2e.app_server.scenario import AppServerEvent, Timeline, take_snapshot

client_args = ("--yolo",)
env = {"VIBE_INPUT_GRACE_PERIOD_MS": "0", "VIBE_TYPING_GRACE_PERIOD_MS": "0"}
handshake = {"callback/result": {"accepted": True}}

_CALLBACK = "callback-lease-push"
_ARGS = {"command": "git push --force-with-lease origin feature"}
_REASON = "Force-pushes with lease to feature are asked about."
# The choices the gate publishes for a non-remembering hold: allow once and deny,
# plus the key that cancels the turn. Fed here, asserted on screen, not derived.
_CHOICES = ["approve", "deny", "cancel_turn"]


def _held_approval() -> AppServerEvent:
    """The call a held lease push sends: its reason, its guard gate, and no remembering answer."""
    event = tool_approval(
        "bash", "shell", _ARGS, callback_id=_CALLBACK, choices=_CHOICES
    )
    event["params"]["callback"]["detail"]["reason"] = _REASON
    event["params"]["callback"]["detail"]["gate"] = "guard"
    return event


timeline: Timeline = [
    "push it\r",
    turn_started(),
    user_msg("push it"),
    tool_approval_added("bash", "shell", _ARGS, callback_id=_CALLBACK),
    _held_approval(),
    {"release": 5},
    take_snapshot("held"),
]

screen_contains = ("1. Allow once", "2. Deny")
screen_excludes = ("Allow for remainder of this session", "Always allow")
