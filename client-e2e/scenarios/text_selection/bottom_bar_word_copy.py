"""Double-clicking a status bar word then Cmd+C copies it with autocopy off."""

from __future__ import annotations

from e2e.app_server.scenario import Timeline

env = {"SSH_TTY": "/dev/pts/0"}

handshake = {
    "config/read": {"config": {"autocopyToClipboard": False}},
    "runtime/read": {"runtime": {"config": {"autocopyToClipboard": False}}},
}

# Without a git feed the bar is 3 rows, so the session row is terminal row 39;
# it reads "MISTTy · ← sessions · /test/workdir", so "workdir" spans columns 29-35.
_ROW = 39
_CLICK = f"\x1b[<0;31;{_ROW}M\x1b[<0;31;{_ROW}m"
_DOUBLE_CLICK = _CLICK * 2
_COMMAND_C = "\x1b[99;9u"

clipboard_contains = ("workdir",)
clipboard_excludes = ("/test",)

timeline: Timeline = [_DOUBLE_CLICK, _COMMAND_C]
