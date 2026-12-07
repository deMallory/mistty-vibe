"""The steer record as labels: what G4 wrote, one line per attempt.

`<home>/mistty-hub/mistty-steer/steers.jsonl` carries the time, both session
ids, the grant, the step and the outcome, one steer or grant line at a time
(plugins/python/mistty-steer/lib/record.py:54-90). A steer is delivered only
when its outcome is `joined` or `queued_only`; every other value is a refusal
with its reason, and the pilot's label is that outcome word. A word outside
the closed outcome set is a malformed line, not a refusal.
"""

from __future__ import annotations

import calendar
import json
from pathlib import Path
import time
from typing import Any

from paths import steer_record_path

# The closed set the steer record writes (plugins/python/mistty-steer/lib/record.py:21-38).
# A word outside it is a malformed line, never a delivery and never its own label.
OUTCOMES = frozenset({
    "joined",
    "recorded_only",
    "queued_only",
    "refused_before_step_2",
    "rate_limited",
    "no_step_counter",
})
DELIVERED = frozenset({"joined", "queued_only"})
MALFORMED = "malformed"
STAMP = "%Y-%m-%dT%H:%M:%SZ"
READ_LIMIT = 5000
STEER = "steer"


def epoch_ms(stamp: object) -> int | None:
    """One `ts` as epoch milliseconds, or None when it does not parse."""
    if not isinstance(stamp, str):
        return None
    try:
        return calendar.timegm(time.strptime(stamp, STAMP)) * 1000
    except ValueError:
        return None


def read(home: Path, limit: int = READ_LIMIT) -> list[dict[str, Any]]:
    """The newest `limit` steer lines, oldest first; a broken line is skipped."""
    try:
        lines = steer_record_path(home).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    found: list[dict[str, Any]] = []
    for line in lines[-limit:]:
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict) and entry.get("kind") == STEER:
            found.append(entry)
    return found


def _ts_key(steer: dict[str, Any]) -> int:
    """The steer's moment, for the newest-first order; every entry parses."""
    at = epoch_ms(steer.get("ts"))
    return at if at is not None else 0


def labels(
    lines: list[dict[str, Any]], *, target: str, until_ms: int
) -> list[dict[str, Any]]:
    """Every steer aimed at one session up to the record's moment, newest first.

    The session id is the task window: one pilot task runs in its own session,
    so no steer of another task carries the same target. The order is the
    operator's numbering for `--already-done`, so the newest steer is 1.
    """
    found: list[dict[str, Any]] = []
    for line in lines:
        if line.get("target_session_id") != target:
            continue
        at = epoch_ms(line.get("ts"))
        if at is None or at > until_ms:
            continue
        word = line.get("outcome")
        known = isinstance(word, str) and word in OUTCOMES
        found.append({
            "ts": line.get("ts"),
            "label": str(word) if known else MALFORMED,
            "delivered": known and word in DELIVERED,
            "holder": line.get("holder_session_id"),
            "target": target,
            "turn_id": line.get("turn_id"),
            "step": line.get("step"),
            "granted": line.get("granted") is True,
        })
    found.sort(key=_ts_key, reverse=True)
    return found


def peer_nudges(lines: list[dict[str, Any]], *, target: str, governor: str) -> int:
    """Steers aimed at the task by a holder other than the governor."""
    return sum(
        1
        for line in lines
        if line.get("target_session_id") == target
        and isinstance(line.get("holder_session_id"), str)
        and line["holder_session_id"] != governor
    )


def governance_misses(lines: list[dict[str, Any]], *, target: str) -> int:
    """Steer lines that were attempted without a live grant."""
    return sum(
        1
        for line in lines
        if line.get("target_session_id") == target and line.get("granted") is not True
    )
