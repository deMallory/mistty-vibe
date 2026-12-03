"""`/usage` commits the session usage block; with no calls yet it is one line."""

from __future__ import annotations

from e2e.app_server.events import (
    SESSION_ID,
    assistant_msg,
    turn_completed,
    turn_started,
    user_msg,
)
from e2e.app_server.scenario import Timeline, take_snapshot

_STATS = {
    "method": "session/statsUpdated",
    "params": {
        "sessionId": SESSION_ID,
        "emittedAt": 1_787_593_260_000,
        "stats": {
            "contextTokens": 42_300,
            "sessionPromptTokens": 1_234_567,
            "sessionCompletionTokens": 89_012,
            "sessionCachedTokens": 1_000_000,
            "modelCalls": 3,
            "inputPricePerMillion": 3.0,
            "outputPricePerMillion": 15.0,
            "cachedInputPricePerMillion": 0.3,
        },
        "contextWindow": 200_000,
    },
}

# A slash-command step sends no enqueue, so only a prompt's turn drains the
# stats batch; a short turn between the two `/usage` runs carries it.
timeline: Timeline = [
    "/usage\r",
    "hi\r",
    _STATS,
    turn_started(),
    user_msg("hi"),
    assistant_msg("ok"),
    turn_completed(),
    "/usage\r",
    take_snapshot(),
]

screen_contains = (
    "No model calls yet.",
    "Session usage:",
    "Input tokens:",
    "Model calls:",
    "Cost:           $2.3389",
)
