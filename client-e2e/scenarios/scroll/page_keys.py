"""PageUp on an empty prompt pages the conversation, less the rows the pinned prompt covers."""

from __future__ import annotations

from e2e.app_server.scenario import Timeline
from scenarios.scroll._page_keys import PAGE_UP, TURNS

timeline: Timeline = [*TURNS, PAGE_UP]

# One page up in the fork's 3-rows-shorter transcript: `a23` is the first row under
# the pinned prompt and the page ends on `b10`, partly covered by the jump hint.
screen_contains = ("a23", "b10")
screen_excludes = ("a22", "b11")
