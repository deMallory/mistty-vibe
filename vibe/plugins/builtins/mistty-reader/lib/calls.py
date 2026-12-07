"""The reader's call log: one JSON line per call, read by the kill lines.

`<store root>/mistty-reader/calls.jsonl` carries the outcome, the model, the two
token counts, the dollars, the latency, the risk categories and the digest of
every call. A line for a failed call carries its outcome and no risks, no digest
and no draft steer, so "no text on a failed call" is a filter over this file.

The log is the only record the plugin keeps, and a log that cannot be written
never breaks a turn.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

LOG_NAME = "calls.jsonl"
DIR_MODE = 0o700
READ_LIMIT = 2000
DAY_CHARS = 10
KILL_USD = 3.0


def log_path(store: Path) -> Path:
    return store / LOG_NAME


def append(store: Path, record: dict[str, Any]) -> None:
    """Add one line; a log that cannot be written never breaks the turn."""
    path = log_path(store)
    try:
        path.parent.mkdir(parents=True, mode=DIR_MODE, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")
    except OSError:
        return


def day_spend(rows: list[dict[str, Any]]) -> dict[str, float]:
    """The dollars per UTC day, keyed by the date the `at` stamp carries."""
    spend: dict[str, float] = {}
    for row in rows:
        at = row.get("at")
        cost = row.get("cost_usd")
        if not isinstance(at, str) or len(at) < DAY_CHARS:
            continue
        if isinstance(cost, bool) or not isinstance(cost, (int, float)):
            continue
        day = at[:DAY_CHARS]
        spend[day] = spend.get(day, 0.0) + float(cost)
    return spend


def worst_day(rows: list[dict[str, Any]]) -> float:
    """The highest day of spend in the file, which the kill line compares."""
    return max(day_spend(rows).values(), default=0.0)


def over_kill_line(rows: list[dict[str, Any]], kill_usd: float = KILL_USD) -> bool:
    """Whether any day of the window is over the kill line's dollars."""
    return worst_day(rows) > kill_usd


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
