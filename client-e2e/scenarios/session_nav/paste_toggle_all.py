"""On a prompt with both pastes shown, navigation mode's Space collapses them all."""

from __future__ import annotations

from e2e.app_server.scenario import Timeline
from scenarios.input._long_paste import TWO_HANDSHAKE, two_pastes_turn

handshake = TWO_HANDSHAKE
_CTRL_X = "\x18"
_UP = "\x1b[A"

# Both pastes start collapsed (a placeholder click cannot open one in the merged
# binary, see long_paste_select_keeps_open), so Space opens both and the second
# Space collapses them again.
timeline: Timeline = [*two_pastes_turn(), _CTRL_X, _UP, " ", " "]
screen_contains = ("> compare [Pasted 73 characters] with [Pasted 85 characters]",)
screen_excludes = ("line 5", "row 5")
