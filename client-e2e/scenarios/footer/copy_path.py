"""The footer's cwd is one button that copies the whole path, ended by a copy icon once shortened: hovering the icon tints the path with it, and a click, even on the cell the glyph overflows, copies the whole path."""

from __future__ import annotations

from e2e.app_server.config import ROWS
from e2e.app_server.scenario import Timeline, resize, take_snapshot

env = {"SSH_TTY": "/dev/pts/0"}

_COLUMNS = 20
_RIGHT = "ctx        0/600k"
screen_rows = {ROWS - 1: _RIGHT}

# SGR mouse coordinates are 1-indexed. The bar's session row (ROWS - 1) paints the
# shortened cwd `…/workdir` and its copy icon in the last column.
_ICON_COL = _COLUMNS
_SESSION_ROW = ROWS - 1
_HOVER = f"\x1b[<35;{_ICON_COL};{_SESSION_ROW}M"
_CLICK = f"\x1b[<0;{_ICON_COL};{_SESSION_ROW}M\x1b[<0;{_ICON_COL};{_SESSION_ROW}m"

expected_clipboard = "/test/workdir"
screen_contains = ("Copied",)

# The full-width frame has no icon; narrowing shortens the cwd and paints it, then hover and click.
timeline: Timeline = [
    resize(ROWS, _COLUMNS),
    take_snapshot(),
    _HOVER,
    take_snapshot(),
    _CLICK,
    take_snapshot(),
]
