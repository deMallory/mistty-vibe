"""Context ledger hooks, ported from the 2.x vibe/core/context_ledger.

post_agent writes one ledger entry for the finished turn through the ledger's
own model (its endpoint and model come from plugin config); pre_agent adds the
entries that match the new request as turn context. Token counts are estimated
from transcript_path. With no ledger endpoint configured the plugin stays off
and says so once per session.

A broken ledger must never block a turn: every error exits 0 with no output.
"""

from __future__ import annotations

import os
from pathlib import Path
import sys
import traceback
from typing import Any
import urllib.error

# Vibe digests the installed folder; a __pycache__ written into it breaks the pin.
sys.dont_write_bytecode = True

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_shared"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

from api_key import api_key
import ledger
import ledger_config
import ledger_model
import ledger_store
from store_root import store_root
import transcript
from vibe_hook import parent_session_id, project_dir, read_event, respond

STORE_NAME = "mistty-ledger"

OFF_NOTICE = (
    "ledger off: no endpoint configured (set MISTTY_LEDGER_URL or add url to {config})"
)

INJECTION_HEADER = "## Session ledger (earlier turns)\n"


def _complete(config: ledger_config.LedgerConfig) -> ledger.CompleteFn:
    def complete(prompt: str) -> str:
        try:
            return ledger_model.chat_complete(
                url=config.url,
                model=config.model,
                prompt=prompt,
                timeout_s=config.request_timeout_s,
                api_key=api_key(config.api_key_env_var),
            )
        # ConnectionError covers a server that hangs up before replying.
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            # An error reply is an answer: only a silent endpoint falls back.
            fallback = config.fallback
            if fallback is None or isinstance(error, urllib.error.HTTPError):
                raise
        return ledger_model.chat_complete(
            url=fallback.url,
            model=fallback.model,
            prompt=prompt,
            timeout_s=config.request_timeout_s,
            api_key=api_key(fallback.api_key_env_var),
        )

    return complete


def _transcript_path(event: dict[str, Any]) -> str:
    path = event.get("transcript_path")
    return path if isinstance(path, str) and path else ""


def _gate(
    state: dict[str, Any], config: ledger_config.LedgerConfig, transcript_path: str
) -> tuple[int, bool]:
    """The estimated history size and whether the ledger just activated.
    Below the threshold nothing runs: no model call, no injection.
    """
    tokens = transcript.estimate_tokens(transcript_path)
    if state.get("active"):
        return tokens, False
    threshold = ledger.effective_threshold(
        threshold_tokens=config.threshold_tokens,
        context_window_fraction=config.context_window_fraction,
        model_context_window=config.model_context_window,
    )
    if tokens <= threshold:
        return tokens, False
    state["active"] = True
    return tokens, True


def _off_notice(store: Path, session_id: str, state: dict[str, Any]) -> None:
    """Say once per session that the ledger is off, then stay silent.

    The notice names only the missing piece and gives the config path relative
    to the store root, never an absolute home path.
    """
    if state.get("off_noticed"):
        return
    state["off_noticed"] = True
    ledger_store.save_state(store, session_id, state)
    config_rel = os.path.relpath(store / "config.json", store)
    respond({"system_message": OFF_NOTICE.format(config=config_rel)})


def pre_agent(
    event: dict[str, Any],
    store: Path,
    session_id: str,
    config: ledger_config.LedgerConfig,
) -> None:
    prompt = event.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        return
    state = ledger_store.load_state(store, session_id)
    _, activated = _gate(state, config, _transcript_path(event))
    if activated:
        ledger_store.save_state(store, session_id, state)
    entries = [entry for entry in state["entries"] if isinstance(entry, dict)]
    if not entries:
        return
    chosen = ledger.select_entries(
        complete=_complete(config), request_text=prompt, entries=entries
    )
    injection = ledger.render_injection(chosen, config.injection_budget_chars)
    if injection:
        respond({
            "hook_specific_output": {"additional_context": INJECTION_HEADER + injection}
        })


def post_agent(
    event: dict[str, Any],
    store: Path,
    session_id: str,
    config: ledger_config.LedgerConfig,
) -> None:
    state = ledger_store.load_state(store, session_id)
    transcript_path = _transcript_path(event)
    tokens, activated = _gate(state, config, transcript_path)
    if not state.get("active"):
        if activated:
            ledger_store.save_state(store, session_id, state)
        return
    response = event.get("response_text")
    text = transcript.turn_transcript(
        transcript_path, response if isinstance(response, str) else ""
    )
    max_bytes = (
        config.model_context_window
        - ledger.REPLY_RESERVE_TOKENS
        - len(ledger.WRITER_HEADER.encode("utf-8"))
    )
    entry = ledger.write_turn_entry(
        complete=_complete(config),
        turn_index=ledger_store.next_index(state),
        turn_id=str(event.get("turn_id") or ""),
        transcript=text,
        working_directory=str(project_dir(event) or ""),
        tokens=tokens,
        max_transcript_bytes=max_bytes,
    )
    if entry is not None:
        state["entries"].append(entry)
    ledger_store.save_state(store, session_id, state)


def main() -> None:
    event = read_event()
    name = event.get("hook_event_name")
    if name not in {"pre_agent", "post_agent"} or parent_session_id(event):
        return
    session_id = event.get("session_id")
    if not isinstance(session_id, str) or not session_id:
        return
    store = store_root(STORE_NAME)
    config = ledger_config.load_config(store)
    if config is None:
        _off_notice(store, session_id, ledger_store.load_state(store, session_id))
        return
    if name == "pre_agent":
        pre_agent(event, store, session_id, config)
    else:
        post_agent(event, store, session_id, config)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc(file=sys.stderr)
