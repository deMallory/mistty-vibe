"""A bar click opens the statusline menu, `i` opens the info modal; Esc closes it (MTY-1252)."""

from __future__ import annotations

from e2e.app_server.config import COLUMNS, ROWS
from e2e.app_server.scenario import Timeline, take_snapshot

# SGR mouse coordinates are 1-indexed; a middle bar cell is no link or gauge.
_CLICK = f"\x1b[<0;{COLUMNS // 2};{ROWS}M\x1b[<0;{COLUMNS // 2};{ROWS}m"

timeline: Timeline = [_CLICK, "i", take_snapshot(), "\x1b", take_snapshot()]
