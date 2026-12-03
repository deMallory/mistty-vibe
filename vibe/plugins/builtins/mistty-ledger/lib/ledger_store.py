"""The per-session ledger state. Stdlib only.

One JSON file per session under <store root>/mistty-ledger/sessions/. The
store is replaced atomically, so a crash mid-write costs nothing; a missing
or corrupt file loads as an empty state, so a resume never fails because the
ledger is gone.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

DIR_MODE = 0o700

_SAFE = re.compile(r"[^A-Za-z0-9_.-]")


def empty_state() -> dict[str, Any]:
    return {"active": False, "off_noticed": False, "entries": []}


def state_path(store: Path, session_id: str) -> Path:
    safe = _SAFE.sub("_", session_id)
    if not safe:
        safe = "session"
    return store / "sessions" / f"{safe}.json"


def load_state(store: Path, session_id: str) -> dict[str, Any]:
    try:
        state = json.loads(state_path(store, session_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return empty_state()
    if not isinstance(state, dict):
        return empty_state()
    state.setdefault("active", False)
    state.setdefault("off_noticed", False)
    entries = state.get("entries")
    state["entries"] = entries if isinstance(entries, list) else []
    return state


def save_state(store: Path, session_id: str, state: dict[str, Any]) -> None:
    path = state_path(store, session_id)
    path.parent.mkdir(parents=True, mode=DIR_MODE, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    tmp.replace(path)


def next_index(state: dict[str, Any]) -> int:
    indexes = [
        entry.get("index")
        for entry in state["entries"]
        if isinstance(entry, dict) and isinstance(entry.get("index"), int)
    ]
    return (max(indexes) + 1) if indexes else 1
