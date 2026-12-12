"""Dragging over a sent paste shown in full copies the text, and the click that clears the selection leaves it open."""

from __future__ import annotations

from e2e.app_server.scenario import Timeline
from e2e.pty.mouse import click, drag
from scenarios.input._long_paste import HANDSHAKE, sent_turn

handshake = HANDSHAKE

_CTRL_X = "\x18"
_UP = "\x1b[A"
_ESC = "\x1b"

# One-based cells: `row 2` on row 10 once the paste shows, then `row 4` on row 12.
_ROW_2 = ((3, 10), (7, 10))
_ROW_4 = (5, 12)

clipboard_contains = ("row 2",)
screen_contains = ("> summarize row 0", "  row 11")
screen_excludes = ("[Pasted 74 characters]",)

# The paste shows in full via navigation mode's Space: in the merged binary a click on
# the placeholder no longer expands it (mouse::dispatch::toggle resolves to cycle_fold,
# which rejects paste keys — upstream v3.2.2 called toggle_fold there).
timeline: Timeline = [
    *sent_turn(),
    _CTRL_X,
    _UP,
    " ",
    _ESC,
    drag(*_ROW_2),
    click(*_ROW_4),
]
