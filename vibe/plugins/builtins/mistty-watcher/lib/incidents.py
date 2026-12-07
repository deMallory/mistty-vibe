"""The incident log: one JSON line per notice and per injected recap.

`<store root>/incidents.jsonl` carries the day, the condition, the episode, the
evidence and the phone outcome of every notice, and one line per injected recap,
so the false-alarm count and the recap count are filters over this file. It
holds no prompt text, no message text and no path outside the repository it
describes.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

LOG_NAME = "incidents.jsonl"
RECAP = "recap"
DIR_MODE = 0o700
READ_LIMIT = 2000


def log_path(store: Path) -> Path:
    return store / LOG_NAME


def recap_record(
    at: str, session: str, index: int, entries: int, phone: str
) -> dict[str, Any]:
    """One line per injected recap, with the entry it repeated.

    The line is not a notice, so it never enters the raised map: a recap is
    counted, not raised once, and ten turns without one is a filter here.
    """
    return {
        "at": at,
        "session": session,
        "condition": RECAP,
        "episode": f"{RECAP}:{index}",
        "evidence": {"entries": entries, "index": index},
        "phone": phone,
    }


def append(store: Path, record: dict[str, Any]) -> None:
    """Add one line; a log that cannot be written never breaks the turn."""
    path = log_path(store)
    try:
        path.parent.mkdir(parents=True, mode=DIR_MODE, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")
    except OSError:
        return


def read(store: Path, limit: int = READ_LIMIT) -> list[dict[str, Any]]:
    """The newest `limit` records, oldest first; a broken line is skipped."""
    try:
        lines = log_path(store).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    records: list[dict[str, Any]] = []
    for line in lines[-limit:]:
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if isinstance(record, dict):
            records.append(record)
    return records
