"""post_tool hook: add the rules that match a file the turn just touched.

Reads and writes both inject: the query is the file's name relative to the
project root plus its first lines, never the absolute path, and it feeds
the same BM25 retrieval as the prompt (MTY-1215). One block per path per
session, tracked in the session's state file, so a file the turn revisits
does not repeat its rules.

A broken check must never block a tool: every error exits 0 with no output.
"""

from __future__ import annotations

from pathlib import Path
import sys
import traceback

# Vibe digests the installed folder; a __pycache__ written into it breaks the pin.
sys.dont_write_bytecode = True

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_shared"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

from injection import (
    RuleInjectionState,
    file_rule_path,
    record_corpus,
    session_state_path,
)
from retrieval import file_rule_context
from store_root import store_root
from vibe_hook import leaf_tool_name, read_event, respond


def main() -> None:
    event = read_event()
    if event.get("hook_event_name") != "post_tool":
        return
    session = event.get("session_id")
    if isinstance(session, str) and session:
        record_corpus(store_root("rules"), session)
    tool = leaf_tool_name(event)
    path = file_rule_path(tool, event.get("tool_input")) if tool else None
    if path is None:
        return
    cwd = event.get("cwd")
    root = cwd if isinstance(cwd, str) and cwd else None
    if not (isinstance(session, str) and session):
        return
    state = RuleInjectionState(session_state_path(store_root("rules"), session))
    if not state.path_pending(path):
        return
    block = file_rule_context(path, root=root)
    state.mark_path(path)
    state.save()
    if block is None:
        return
    respond({"hook_specific_output": {"additional_context": block}})


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc(file=sys.stderr)
