"""A drag over the statusline menu's rows selects them and copies on release (MTY-1252)."""

from __future__ import annotations

from pathlib import Path

from e2e.app_server.config import COLUMNS, ROWS
from e2e.app_server.scenario import Timeline, take_snapshot
from e2e.pty.mouse import drag

env = {"SSH_TTY": "/dev/pts/0"}

# A fixed shallow `/tmp` path keeps the menu's cwd row checkout-independent.
_DIR = Path("/tmp/vibe_e2e_fixtures/select_copy")
_DIR.mkdir(parents=True, exist_ok=True)
client_args = ("--workdir", str(_DIR))

# The menu box is 52 wide and 12 tall, centered: the drag runs from its label column's top to the pid row's right edge.
_BOX_LEFT = (COLUMNS - 52) // 2 + 1
_BOX_TOP = (ROWS - 12) // 2 + 1
_DRAG = drag((_BOX_LEFT + 2, _BOX_TOP + 1), (_BOX_LEFT + 45, _BOX_TOP + 10))

# The cwd row's realpath prefix varies by host and the row is ellipsized, so assert the fixture dir name, which survives both.
clipboard_contains = (
    "agent",
    "model",
    "cwd",
    "vibe_e2e_fixtures",
    "session",
    "cost",
    "context",
    "pid",
)

timeline: Timeline = ["\x1bg", _DRAG, take_snapshot()]
