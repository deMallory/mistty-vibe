"""pre_agent: map a child to its parent, and hand a root its pending undos.

In a child session the hook records child to parent, so the child's
`decision_log` server writes into the root's store. It prints nothing there.
In a root session it returns the undo prompt of every line the user reversed
since the last turn, as context after the user's message, once each: a plugin
cannot start a turn of its own, so the undo rides on the next prompt.

A broken hook must never block a turn: every error exits 0 with no output.
"""

from __future__ import annotations

from pathlib import Path
import sys
import traceback

# Vibe digests the installed folder; a __pycache__ written into it breaks the pin.
sys.dont_write_bytecode = True

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_shared"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

from decision_store import note_parent, root_of, take_undo_prompts
from vibe_hook import parent_session_id, read_event, respond


def main() -> None:
    event = read_event()
    session = event.get("session_id")
    if (
        event.get("hook_event_name") != "pre_agent"
        or not isinstance(session, str)
        or not session
    ):
        return
    if parent := parent_session_id(event):
        note_parent(session, parent)
        return
    prompts = take_undo_prompts(root_of(session))
    if prompts:
        respond({"hook_specific_output": {"additional_context": "\n".join(prompts)}})


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc(file=sys.stderr)
