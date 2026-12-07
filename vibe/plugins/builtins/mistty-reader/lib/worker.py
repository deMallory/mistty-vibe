"""The detached reader body: the card, one call, one log line. Stdlib only.

The hook spawns this file and returns, so a turn never waits on it. Everything a
call produces lands in the call log: the outcome, the model, the two token counts,
the dollars, the latency, the risk categories and the digest. A failed call writes
its outcome and no text, which is the fail-open rule: an unreachable endpoint, a
timeout, a body that is not JSON and a reply that fails the schema all mean "no
draft", never an error a turn sees.

The system prompt names no code vocabulary on purpose: a closed list would stop the
reader from raising a risk the hooks had not already raised, and that count is the
kill line.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import time
import traceback
from typing import Any

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from api_key import api_key
import baseline
import calls
import card_view
import config
import model
import schema
from store_root import home_dir, store_root

STORE_NAME = "mistty-reader"

SYSTEM_PROMPT = (
    "You read one session card and draft a second opinion for a human reviewer.\n"
    "The card is your only input. Return one JSON object and nothing else.\n"
    "\n"
    'The object holds schema_version "1", at most five risks, a digest and a '
    "draft_steer.\n"
    "Each risk holds a text of at most 280 characters, an optional category of at "
    "most 40 characters naming the kind of risk, and one to five evidence items. "
    "Each evidence item names a card_field the card contains and that field's "
    "source word, copied from the card's bracket.\n"
    "The digest is at most 500 characters and says what the turn left unsettled.\n"
    "draft_steer is null, or an object with a text of at most 280 characters and a "
    "reason of at most 200 characters.\n"
    "You never answer for the lead and never write final text. A risk with no card "
    "field behind it is useless."
)


def _at(payload: dict[str, Any]) -> str:
    now_ms = payload.get("now_ms")
    return card_view.format_stamp(now_ms if isinstance(now_ms, int) else 0)


def _codes(reply: dict[str, Any]) -> list[str]:
    found: list[str] = []
    for risk in reply.get("risks") or ():
        category = risk.get("category") if isinstance(risk, dict) else None
        if isinstance(category, str) and category.strip():
            found.append(baseline.normalize(category))
    return found


def _record(
    payload: dict[str, Any],
    outcome: str,
    *,
    armed: config.ReaderConfig,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    latency_ms: int = 0,
) -> dict[str, Any]:
    return {
        "at": _at(payload),
        "session": payload.get("session_id") or "",
        "outcome": outcome,
        "model": armed.model,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "cost_usd": config.cost_usd(armed, prompt_tokens, completion_tokens),
        "latency_ms": latency_ms,
        "codes": [],
        "baseline_matched": [],
        "digest": "",
    }


def run(payload: dict[str, Any]) -> None:  # noqa: PLR0914
    """One call: the card G3's store answers, one reply, one log line."""
    store = store_root(STORE_NAME)
    armed = config.load_config(store)
    if armed is None:
        return
    session_id = payload.get("session_id")
    if not isinstance(session_id, str) or not session_id:
        return
    cwd = payload.get("cwd")
    now_ms = payload.get("now_ms")
    home = home_dir()
    card = card_view.render(
        card_view.build(
            card_view.read(home, session_id, cwd if isinstance(cwd, str) else ""),
            session_id,
            now_ms if isinstance(now_ms, int) else 0,
        )
    )
    started = time.monotonic()
    try:
        text, prompt_tokens, completion_tokens = model.chat_complete(
            url=armed.url,
            model=armed.model,
            system=SYSTEM_PROMPT,
            prompt=card,
            timeout_s=armed.timeout_s,
            max_tokens=armed.max_tokens,
            response_format=schema.RESPONSE_FORMAT,
            api_key=api_key(armed.api_key_env_var),
        )
    except model.CallFailed as error:
        elapsed = int((time.monotonic() - started) * 1000)
        calls.append(
            store, _record(payload, error.reason, armed=armed, latency_ms=elapsed)
        )
        return
    elapsed = int((time.monotonic() - started) * 1000)
    reply = schema.validate(text)
    if reply is None or not schema.evidence_holds(reply, card):
        calls.append(
            store,
            _record(
                payload,
                "schema_invalid",
                armed=armed,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                latency_ms=elapsed,
            ),
        )
        return
    raised = baseline.raised_codes(home / "mistty-hub")
    codes = _codes(reply)
    record = _record(
        payload,
        "ok",
        armed=armed,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        latency_ms=elapsed,
    )
    record["codes"] = codes
    record["baseline_matched"] = [code for code in codes if code in raised]
    record["digest"] = reply.get("digest") or ""
    record["risks"] = reply.get("risks") or []
    calls.append(store, record)


def main() -> None:
    """Read one payload from stdin; every error exits 0 with a traceback."""
    try:
        raw = sys.stdin.read() or "{}"
        payload = json.loads(raw)
        if isinstance(payload, dict):
            run(payload)
    except Exception:
        traceback.print_exc()


if __name__ == "__main__":
    main()
