"""The steer record: one JSON line per attempt, and one per grant change.

`<store>/steers.jsonl` carries the time, both session ids, the grant, the step
and the outcome, so the kill line is a filter over this file. It holds no
message text and no path. Grant changes share the file under `kind: grant`, so
one `tail` reads the whole history of the grant and the steers it allowed.
"""

from __future__ import annotations

import calendar
import json
from pathlib import Path
import time
from typing import Any

from grants import Grant
from paths import DIR_MODE, record_path
from steps import Step

JOINED = "joined"
RECORDED_ONLY = "recorded_only"
QUEUED_ONLY = "queued_only"
REFUSED_BEFORE_STEP_2 = "refused_before_step_2"
RATE_LIMITED = "rate_limited"
NO_STEP_COUNTER = "no_step_counter"
OUTCOMES = frozenset({
    JOINED,
    RECORDED_ONLY,
    QUEUED_ONLY,
    REFUSED_BEFORE_STEP_2,
    RATE_LIMITED,
    NO_STEP_COUNTER,
})
STEER = "steer"
GRANT = "grant"
GRANTED = "granted"
REVOKED = "revoked"

WINDOW_MS = 5 * 60 * 1000
HOUR_MS = 60 * 60 * 1000
MAX_PER_WINDOW = 1
MAX_PER_HOUR = 8
READ_LIMIT = 2000


def iso(now_ms: int) -> str:
    """UTC ISO 8601 to the second: readable, sortable, and what jq expects."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now_ms / 1000))


def attempt(
    *,
    now_ms: int,
    holder: str | None,
    target: str | None,
    grant: Grant | None,
    step: Step | None,
    outcome: str,
) -> dict[str, Any]:
    """One line per attempt, with the step the target had reached.

    `step` is null when the target's counter is missing or stale, which is what
    `no_step_counter` names; the app server holds the authoritative counter.
    """
    return {
        "ts": iso(now_ms),
        "kind": STEER,
        "holder_session_id": holder,
        "target_session_id": target,
        "grant_id": grant.grant_id if grant is not None else None,
        "granted": grant is not None,
        "step": step.step if step is not None else None,
        "outcome": outcome,
        "turn_id": step.turn_id if step is not None else None,
    }


def grant_line(*, now_ms: int, grant: Grant, action: str) -> dict[str, Any]:
    """One line per grant and per revoke, in the same file as the steers."""
    return {
        "ts": iso(now_ms),
        "kind": GRANT,
        "action": action,
        "target_session_id": grant.session_id,
        "grant_id": grant.grant_id,
        "expires_ms": grant.expires_ms,
    }


def append(store: Path, line: dict[str, Any]) -> None:
    """Add one line; a record that cannot be written never blocks a call."""
    path = record_path(store)
    try:
        path.parent.mkdir(parents=True, mode=DIR_MODE, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(line) + "\n")
    except OSError:
        return


def read(store: Path, limit: int = READ_LIMIT) -> list[dict[str, Any]]:
    """The newest `limit` lines, oldest first; a broken line is skipped."""
    try:
        lines = record_path(store).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    found: list[dict[str, Any]] = []
    for line in lines[-limit:]:
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict):
            found.append(entry)
    return found


def joins(lines: list[dict[str, Any]], holder: str | None) -> list[int]:
    """The epoch seconds of the joins one holder made, newest last."""
    stamps: list[int] = []
    for line in lines:
        if line.get("kind") != STEER or line.get("outcome") != JOINED:
            continue
        if line.get("holder_session_id") != holder:
            continue
        parsed = _epoch_ms(line.get("ts"))
        if parsed is not None:
            stamps.append(parsed)
    return stamps


def is_rate_limited(
    lines: list[dict[str, Any]], holder: str | None, now_ms: int
) -> bool:
    """One join per five minutes and eight per hour, counted from the record."""
    stamps = joins(lines, holder)
    in_hour = [stamp for stamp in stamps if now_ms - stamp < HOUR_MS]
    in_window = [stamp for stamp in stamps if now_ms - stamp < WINDOW_MS]
    return len(in_hour) >= MAX_PER_HOUR or len(in_window) >= MAX_PER_WINDOW


def _epoch_ms(stamp: object) -> int | None:
    if not isinstance(stamp, str):
        return None
    try:
        return int(calendar.timegm(time.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")) * 1000)
    except ValueError:
        return None
