"""Hovering an approval option row tints it with the faint hover background, then moving away clears it."""

from __future__ import annotations

from e2e.app_server.events import (
    tool_approval,
    tool_approval_added,
    turn_started,
    user_msg,
)
from e2e.app_server.scenario import Timeline, take_snapshot

env = {
    "VIBE_INPUT_GRACE_PERIOD_MS": "0",
    "VIBE_TYPING_GRACE_PERIOD_MS": "0",
    "SSH_TTY": "/dev/pts/0",
}
handshake = {"callback/result": {"accepted": True}}

_COMMAND = {"command": "echo hello"}

# Hover the second option row, then move to an empty transcript row (1-based SGR coordinates).
_HOVER_OPTION = "\x1b[<35;10;32M"
_HOVER_AWAY = "\x1b[<35;10;5M"

timeline: Timeline = [
    "run the command\r",
    turn_started(),
    user_msg("run the command"),
    tool_approval_added("bash", "shell", _COMMAND),
    tool_approval("bash", "shell", _COMMAND),
    {"release": 5},
    _HOVER_OPTION,
    take_snapshot("hover"),
    _HOVER_AWAY,
    take_snapshot("away"),
]

screen_contains = ("2. Allow for remainder of this session",)
