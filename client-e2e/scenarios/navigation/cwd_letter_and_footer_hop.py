"""`m` copies the cwd and leaves the cursor on the model it jumped from; ←→ hop between the cwd and the context gauge though the bar stacks them, and Enter on the gauge opens `/context`."""

from __future__ import annotations

from e2e.app_server.context import handshake
from e2e.app_server.scenario import Timeline, take_snapshot

_CTRL_X = "\x18"
_RIGHT = "\x1b[C"
_LEFT = "\x1b[D"
_DOWN = "\x1b[B"

handshake = handshake()
request_methods = {"session/context/read", "telemetry/record"}
timeline: Timeline = [
    _CTRL_X,
    "m",
    take_snapshot("copied"),
    _DOWN,
    _RIGHT,
    # The gauge, one bar line under the cwd: its hint opens.
    take_snapshot("context"),
    _LEFT,
    # Back on the cwd: its hint copies.
    take_snapshot("cwd"),
    _RIGHT,
    "\r",
]
screen_contains = ("auto-compact at",)
