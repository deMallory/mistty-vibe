"""pre_agent hook: add the rules that match the user's message as turn context.

The prompt's rules come from BM25 retrieval over the corpus shipped inside
the plugin; the always-on block rides the first message of a session only,
tracked in one state file per session under the plugin's store folder. Main
sessions only: a subagent inherits its parent's context.

A broken recall must never block a turn: every error exits 0 with no output.
"""

from __future__ import annotations

from pathlib import Path
import sys
import traceback

# Vibe digests the installed folder; a __pycache__ written into it breaks the pin.
sys.dont_write_bytecode = True

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_shared"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

from injection import RuleInjectionState, record_corpus, session_state_path
from retrieval import always_on_rule_context, prompt_rule_context
from store_root import store_root
from vibe_hook import parent_session_id, read_event, respond


def main() -> None:
    event = read_event()
    if event.get("hook_event_name") != "pre_agent":
        return
    session = event.get("session_id")
    if isinstance(session, str) and session:
        record_corpus(store_root("rules"), session)
    if parent_session_id(event):
        return
    prompt = event.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        return
    block = prompt_rule_context(prompt)
    session = event.get("session_id")
    if not (isinstance(session, str) and session):
        if block is None:
            return
        respond({"hook_specific_output": {"additional_context": block}})
        return
    state = RuleInjectionState(session_state_path(store_root("rules"), session))
    blocks = [] if block is None else [block]
    if not state.always_on_spent:
        always_on = always_on_rule_context()
        if always_on:
            blocks.append(always_on)
        state.always_on_spent = True
        state.save()
    if not blocks:
        return
    respond(
        {"hook_specific_output": {"additional_context": "\n\n".join(blocks)}}
    )


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc(file=sys.stderr)
