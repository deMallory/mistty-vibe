"""Session facts for the MISTTY entity.

post_agent reads the finished turn once: it segments the turn into numbered
spans, asks the configured endpoint for the fact array, and records what came
back with whether the strict parse held. Nothing is injected and no decision is
returned: the Scribe fills fields, it never judges a call. With no endpoint
configured the plugin stays off and says so once per session.

A broken entity must never block a turn: every error exits 0, with the
traceback on stderr and no captured reply.
"""

from __future__ import annotations

import os
from pathlib import Path
import sys
import time
import traceback
from typing import Any
import urllib.error

# Vibe digests the installed folder; a __pycache__ written into it breaks the pin.
sys.dont_write_bytecode = True

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_shared"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

from api_key import api_key
import entity_config
import entity_model
import scribe
import scribe_store
import spans
from store_root import store_root
import turn_text
from vibe_hook import parent_session_id, read_event, respond

STORE_NAME = "mistty-entity"

OFF_NOTICE = (
    "entity off: no endpoint configured (set MISTTY_ENTITY_URL or add url to {config})"
)

TEXT_LIMIT_CHARS = 6000
# A refused, refused-by-DNS or timed-out request, and a body that is not a reply.
ASK_ERRORS = (urllib.error.URLError, TimeoutError, ConnectionError, OSError, ValueError)


def ask(config: entity_config.EntityConfig, prompt: str) -> str:
    """One call to the configured endpoint, with its key when it has one."""
    return entity_model.chat_complete(
        url=config.url,
        name=config.name,
        prompt=prompt,
        timeout_s=config.request_timeout_s,
        api_key=api_key(config.api_key_env_var),
    )


def scribe_turn(
    event: dict[str, Any],
    store: Path,
    session_id: str,
    config: entity_config.EntityConfig,
) -> None:
    """Read the turn once, record the facts and whether the parse held."""
    turn_spans = spans.segment(turn_text.turn_text(event, TEXT_LIMIT_CHARS))
    if not turn_spans:
        return
    started = time.monotonic()
    facts: tuple[scribe.Fact, ...] = ()
    parse_ok = False
    try:
        reply = ask(config, scribe.render_prompt(turn_spans))
    except ASK_ERRORS:
        reply = ""
    else:
        parsed = scribe.parse_reply(reply, len(turn_spans))
        if parsed is not None:
            facts = parsed
            parse_ok = True
    elapsed_ms = int((time.monotonic() - started) * 1000)
    state = scribe_store.load_state(store, session_id)
    turn_id = event.get("turn_id")
    state["last_turn_id"] = turn_id if isinstance(turn_id, str) else ""
    state["facts"] = [fact.as_dict() for fact in facts]
    if not parse_ok:
        state["fallbacks"] = int(state.get("fallbacks") or 0) + 1
    scribe_store.save_state(store, session_id, state)
    scribe_store.append_record(
        store,
        {
            "turn_id": state["last_turn_id"],
            "span_count": len(turn_spans),
            "facts": state["facts"],
            "name": config.name,
            "parse_ok": parse_ok,
            "fallback": not parse_ok,
            "ms": elapsed_ms,
        },
    )


def off_notice(store: Path, session_id: str) -> None:
    """Say once per session that the entity is off, then stay silent.

    The notice names only the missing piece and gives the config path relative
    to the store root, never an absolute home path.
    """
    state = scribe_store.load_state(store, session_id)
    if state.get("off_noticed"):
        return
    state["off_noticed"] = True
    scribe_store.save_state(store, session_id, state)
    config_rel = os.path.relpath(store / "config.json", store)
    respond({"system_message": OFF_NOTICE.format(config=config_rel)})


def main() -> None:
    event = read_event()
    if event.get("hook_event_name") != "post_agent" or parent_session_id(event):
        return
    session_id = event.get("session_id")
    if not isinstance(session_id, str) or not session_id:
        return
    store = store_root(STORE_NAME)
    config = entity_config.load_config(store)
    if config is None:
        off_notice(store, session_id)
        return
    scribe_turn(event, store, session_id, config)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc(file=sys.stderr)
