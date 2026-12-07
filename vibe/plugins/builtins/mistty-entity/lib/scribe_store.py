"""The entity's own record. Stdlib only.

One JSON state per session under ``<store root>/mistty-entity/sessions/`` and one
JSONL record per turn under ``<store root>/mistty-entity/scribe.jsonl``. The
state is replaced atomically, so a crash mid-write costs nothing; a missing or
corrupt file loads as an empty state. The record holds no turn text and no path
outside the store: it carries what came back and whether it parsed, which is
what the scorer counts.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

DIR_MODE = 0o700
LOG_NAME = "scribe.jsonl"

_SAFE = re.compile(r"[^A-Za-z0-9_.-]")


def empty_state() -> dict[str, Any]:
    return {"off_noticed": False, "fallbacks": 0, "last_turn_id": "", "facts": []}


def state_path(store: Path, session_id: str) -> Path:
    safe = _SAFE.sub("_", session_id) or "session"
    return store / "sessions" / f"{safe}.json"


def load_state(store: Path, session_id: str) -> dict[str, Any]:
    try:
        state = json.loads(state_path(store, session_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return empty_state()
    if not isinstance(state, dict):
        return empty_state()
    state.setdefault("off_noticed", False)
    state.setdefault("fallbacks", 0)
    state.setdefault("last_turn_id", "")
    facts = state.get("facts")
    state["facts"] = facts if isinstance(facts, list) else []
    return state


def save_state(store: Path, session_id: str, state: dict[str, Any]) -> None:
    path = state_path(store, session_id)
    path.parent.mkdir(parents=True, mode=DIR_MODE, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    tmp.replace(path)


def log_path(store: Path) -> Path:
    return store / LOG_NAME


def append_record(store: Path, record: dict[str, Any]) -> None:
    """Add one line; a log that cannot be written never breaks the turn."""
    path = log_path(store)
    try:
        path.parent.mkdir(parents=True, mode=DIR_MODE, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")
    except OSError:
        return
