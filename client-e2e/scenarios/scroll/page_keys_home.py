"""Home on an empty prompt reaches the conversation's top, and Shift+PageDown pages down from it."""

from __future__ import annotations

from e2e.app_server.scenario import Timeline
from scenarios.scroll._page_keys import HOME, SHIFT_PAGE_DOWN, TURNS

timeline: Timeline = [*TURNS, HOME, SHIFT_PAGE_DOWN]

# The fork's shorter transcript pages one report less: from the top the page lands on
# `a12` and ends on the `> more` header, with `b01` still below.
screen_contains = ("a12", "> more")
screen_excludes = ("a01", "b01")
