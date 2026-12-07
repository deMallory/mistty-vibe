"""A shared class refuses a shell call and names what one yes releases.

The pre_tool hook refuses `git stash -u` in every mode, and its reason reaches
the call as a permission-denied result: the call is skipped, never run. The
events below are the ones a client receives for that refusal, so this scenario
checks that the screen shows the resource the user is releasing by name and the
exact command that releases it. That the gate computes the class and the
wording is the plugin's own row, `fixtures/gate/work-bash-git-stash-asks.json`.
"""

from __future__ import annotations

from e2e.app_server.events import (
    assistant_msg,
    bash_failed,
    hook_completed,
    hook_run_completed,
    hook_run_started,
    turn_completed,
    turn_started,
    user_msg,
)
from e2e.app_server.scenario import Timeline, take_snapshot

_COMMAND = "git stash -u"
_EFFECT_ID = "refused-stash"
# The refusal sits in the collapsed tool group; clicking its header row unfolds it.
_EXPAND_GROUP = "\x1b[<0;1;11M\x1b[<0;1;11m"
_REASON = (
    "Refused: a change to the shared stash stack is shared with other sessions, "
    "so no session's own answer lifts it. Only the user lifts it: "
    "`mistty-gov yes stash` in their own terminal releases one call within 120 "
    "seconds. Never run it yourself."
)

timeline: Timeline = [
    "stash my work\r",
    turn_started(),
    user_msg("stash my work"),
    hook_run_started("pre_tool", _EFFECT_ID),
    hook_completed(
        hook_name="mistty-gates",
        content=_REASON,
        status="error",
        scope="pre_tool",
        tool_call_id=_EFFECT_ID,
    ),
    hook_run_completed("pre_tool", _EFFECT_ID),
    bash_failed(_COMMAND, error=_REASON, entry_id=_EFFECT_ID),
    assistant_msg("The gate refused the stash: only you can release it."),
    turn_completed(),
    _EXPAND_GROUP,
    take_snapshot(),
]

screen_contains = (_COMMAND, "a change to the shared stash stack", "yes stash")
