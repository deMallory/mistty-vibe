"""Dragging the status bar then Cmd+C copies its path with autocopy off."""

from __future__ import annotations

from e2e.app_server.scenario import Timeline

env = {"SSH_TTY": "/dev/pts/0"}


handshake = {
    "config/read": {"config": {"autocopyToClipboard": False}},
    "runtime/read": {"runtime": {"config": {"autocopyToClipboard": False}}},
}

# Without a git feed the bar is 3 rows, so the session row is terminal
# row 39; under replay it reads "MISTTy · /test/workdir", path in columns 10-22.
_ROW = 39
_PRESS = f"\x1b[<0;10;{_ROW}M"
_DRAG = f"\x1b[<32;22;{_ROW}M"
_RELEASE = f"\x1b[<0;22;{_ROW}m"
_COMMAND_C = "\x1b[99;9u"

clipboard_contains = ("/test/workdir",)

timeline: Timeline = [_PRESS + _DRAG + _RELEASE, _COMMAND_C]
