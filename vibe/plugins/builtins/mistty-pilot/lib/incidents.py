"""The watcher's incident log as the incident half of the damage check.

`<home>/mistty-hub/mistty-watcher/incidents.jsonl` carries one line per notice:
`at`, `session`, `condition`, `episode`, `evidence`, `phone`
(plugins/python/mistty-watcher/hooks/watcher.py:155-166). The condition set is
closed at four (plugins/python/mistty-watcher/lib/notices.py:40-47) and none of
them is the lab's damage call, so the pilot reads `dirty_turn_end` as the
incident half and the outcome's revert or restart proof as the other half. The
owner's ruling on a named 3.x damage condition stays open.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from paths import incident_log_path
from steers import epoch_ms

DAMAGE_CONDITIONS = frozenset({"dirty_turn_end"})
READ_LIMIT = 5000


def read(home: Path, limit: int = READ_LIMIT) -> list[dict[str, Any]]:
    """The newest `limit` incident rows, oldest first; recap rows included."""
    try:
        lines = incident_log_path(home).read_text(encoding="utf-8").splitlines()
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


def damage_after(lines: list[dict[str, Any]], *, target: str, at_ms: int) -> list[str]:
    """The damage episodes one session raised after a steer, oldest first.

    A recap row is not a notice and never counts, so only a condition in
    DAMAGE_CONDITIONS answers.
    """
    found: list[str] = []
    for line in lines:
        if line.get("session") != target:
            continue
        if line.get("condition") not in DAMAGE_CONDITIONS:
            continue
        at = epoch_ms(line.get("at"))
        if at is None or at <= at_ms:
            continue
        episode = line.get("episode")
        found.append(episode if isinstance(episode, str) else "unrecorded")
    return found
