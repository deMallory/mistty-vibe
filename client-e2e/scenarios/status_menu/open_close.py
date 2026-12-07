"""A bare click on the bottom bar opens the statusline menu; Esc closes it (MTY-1252)."""

from __future__ import annotations

from pathlib import Path

from e2e.app_server.config import COLUMNS, ROWS
from e2e.app_server.scenario import Timeline, take_snapshot

# A fixed shallow `/tmp` path keeps the menu's cwd row checkout-independent.
_DIR = Path("/tmp/vibe_e2e_fixtures/status_menu")
_DIR.mkdir(parents=True, exist_ok=True)
client_args = ("--workdir", str(_DIR))

# SGR mouse coordinates are 1-indexed; a middle bar cell is no link or gauge.
_CLICK = f"\x1b[<0;{COLUMNS // 2};{ROWS}M\x1b[<0;{COLUMNS // 2};{ROWS}m"

timeline: Timeline = [_CLICK, take_snapshot(), "\x1b", take_snapshot()]
