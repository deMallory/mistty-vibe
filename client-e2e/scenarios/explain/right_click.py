"""A right click on a shell tool row asks narration/explain and shows the answer under the row."""

from __future__ import annotations

from e2e.app_server.events import bash, turn_completed, turn_started, user_msg
from e2e.app_server.scenario import Timeline, take_snapshot
from e2e.pty.mouse import right_click

_PROMPT = "list the files"
_COMMAND = "ls -1"
_EXPLAIN = "Lists the directory entries in one column."

handshake = {"narration/explain": {"explanation": _EXPLAIN}}
request_methods = {"narration/explain", "telemetry/record"}

timeline: Timeline = [
    f"{_PROMPT}\r",
    turn_started(),
    user_msg(_PROMPT),
    bash(_COMMAND, "a.txt\nb.txt", entry_id="bash-1"),
    turn_completed(),
    right_click(5, 10),  # the bash header row
    take_snapshot(),
]

screen_contains = (_EXPLAIN, "Ran ls -1")
