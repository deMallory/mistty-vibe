"""A question result longer than the fold preview still folds on the first click: questions toggle, they never preview."""

from __future__ import annotations

from e2e.app_server.events import (
    ask_user_questions_effect,
    assistant_msg,
    turn_completed,
    turn_started,
    user_msg,
)
from e2e.app_server.scenario import Timeline

_ANSWERED = [
    (f"Topic {n}", f"Question {n}?", f"Answer {n}", False) for n in range(1, 10)
]

screen_contains = ("⏵ Answered 9 questions",)
screen_excludes = ("Answer 1",)

timeline: Timeline = [
    "ask me\r",
    turn_started(),
    user_msg("ask me"),
    ask_user_questions_effect(_ANSWERED),
    assistant_msg("Thanks."),
    turn_completed(),
    "\x1b[<0;10;11M\x1b[<0;10;11m",
]
