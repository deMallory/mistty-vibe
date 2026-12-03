"""A null git push hides the git row: the bar keeps model, session and context."""

from __future__ import annotations

from e2e.app_server.events import SESSION_ID, git_status_updated, turn_started, user_msg
from e2e.app_server.scenario import Timeline, take_snapshot

handshake = {"workspace/git/status/watch": {}}

request_methods = {"workspace/git/status/watch"}

_STATS = {
    "method": "session/statsUpdated",
    "params": {
        "sessionId": SESSION_ID,
        "emittedAt": 1_787_593_260_000,
        "stats": {
            "steps": 3,
            "contextTokens": 42_300,
            "sessionPromptTokens": 10_000,
            "sessionCompletionTokens": 2_000,
            "inputPricePerMillion": 3.0,
            "outputPricePerMillion": 15.0,
        },
        "contextWindow": 600_000,
    },
}

timeline: Timeline = [
    "hi\r",
    turn_started(),
    user_msg("hi"),
    _STATS,
    git_status_updated(repo=False),
    {"release": 5},
    take_snapshot(),
]

screen_contains = ("ctx", "cost $0.06")
screen_excludes = ("⎇",)
