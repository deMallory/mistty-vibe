"""At a narrow width the git row drops segments from the right, keeping the branch."""

from __future__ import annotations

from e2e.app_server.config import ROWS
from e2e.app_server.events import git_status_updated, turn_started, user_msg
from e2e.app_server.scenario import Timeline, resize, take_snapshot

handshake = {"workspace/git/status/watch": {}}

request_methods = {"workspace/git/status/watch"}

_COLUMNS = 24

timeline: Timeline = [
    "hi\r",
    turn_started(),
    user_msg("hi"),
    git_status_updated(
        branch="demo-1256", pull_request=58, insertions=12, deletions=3, unstaged=True
    ),
    {"release": 4},
    resize(ROWS, _COLUMNS),
    take_snapshot(),
]

screen_contains = ("⎇ demo-1256", "PR #58")
screen_excludes = ("(+12,-3)",)
