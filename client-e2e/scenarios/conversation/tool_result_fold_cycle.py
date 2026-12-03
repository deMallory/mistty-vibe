"""A long tool result cycles collapsed, preview, full: a click starts the cycle, Ctrl+L continues it."""

from __future__ import annotations

from e2e.app_server.events import bash, turn_completed, turn_started, user_msg
from e2e.app_server.scenario import Timeline, take_snapshot
from e2e.pty.mouse import click

_PROMPT = "list the files"

# Twenty rows: long enough to earn a preview (5 head + ellipsis + 3 tail).
_OUTPUT = "\n".join(f"line-{i:02d}" for i in range(1, 21))

timeline: Timeline = [
    f"{_PROMPT}\r",
    turn_started(),
    user_msg(_PROMPT),
    bash("ls -1", _OUTPUT, entry_id="bash-1"),
    turn_completed(),
    click(5, 10),  # the tool header row: collapsed -> preview
    take_snapshot(),
    "\x0c",  # Ctrl+L: preview -> full
    take_snapshot(),
    "\x0c",  # Ctrl+L: full -> collapsed
    "\x0c",  # Ctrl+L: collapsed -> preview again
    take_snapshot(),
]

# The last snapshot is the preview: head and tail rows show, the middle is folded.
screen_contains = ("list the files", "line-01", "line-20", "…")

screen_excludes = ("line-10",)
