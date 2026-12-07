"""Dragging the status bar then Cmd+C copies its path with autocopy off."""

from __future__ import annotations

from e2e.app_server.scenario import Timeline

env = {"SSH_TTY": "/dev/pts/0"}


handshake = {
    "config/read": {"config": {"autocopyToClipboard": False}},
    "runtime/read": {"runtime": {"config": {"autocopyToClipboard": False}}},
}

# Without a git feed the bar is 3 rows, so the session row is terminal row 39;
# under replay it reads "MISTTy · ← sessions · /test/workdir", path in columns 23-35.
_ROW = 39
_PRESS = f"\x1b[<0;23;{_ROW}M"
_DRAG = f"\x1b[<32;35;{_ROW}M"
_RELEASE = f"\x1b[<0;35;{_ROW}m"
_COMMAND_C = "\x1b[99;9u"

clipboard_contains = ("/test/workdir",)

timeline: Timeline = [_PRESS + _DRAG + _RELEASE, _COMMAND_C]
