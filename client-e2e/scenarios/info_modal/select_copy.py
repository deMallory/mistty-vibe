"""A drag over the info modal's rows selects them and copies on release (MTY-1252)."""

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

# The info box is 64 wide and 8 tall, centered: the drag runs across its info rows.
_BOX_LEFT = (COLUMNS - 64) // 2 + 1
_BOX_TOP = (ROWS - 8) // 2 + 1
_DRAG = drag((_BOX_LEFT + 1, _BOX_TOP + 1), (_BOX_LEFT + 31, _BOX_TOP + 6))

clipboard_contains = ("MISTTy", "mistral-medium-3.5", "/help")

timeline: Timeline = ["\x1bg", "i", _DRAG, take_snapshot()]
