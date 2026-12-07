"""The codes the hooks already raised, and how a category is matched to one.

The watcher's incident log holds one line per notice with the `condition` word the
code seat raised, so the codes the hooks raised are the conditions in that file.
Its state carries the same four words. The log is read when it is there and the
set is empty when it is not, so the reader works with no other plugin installed.

A category the model returns is compared after normalizing both sides: lower case,
every run outside a letter or digit turned into one `_`. The match is recorded per
call and never filters a risk, because no score gates anything.
"""

from __future__ import annotations

import json
from pathlib import Path
import re

WATCHER_STORE = "mistty-watcher"
LOG_NAME = "incidents.jsonl"
READ_LIMIT = 2000
_OTHER = re.compile(r"[^a-z0-9]+")


def normalize(word: str) -> str:
    """One category or condition as the form both sides are compared in."""
    return _OTHER.sub("_", word.strip().lower()).strip("_")


def raised_codes(hub_root: Path) -> frozenset[str]:
    """Every condition the watcher's incident log holds, normalized."""
    path = hub_root / WATCHER_STORE / LOG_NAME
    try:
        lines = path.read_text(encoding="utf-8").splitlines()[-READ_LIMIT:]
    except OSError:
        return frozenset()
    codes: set[str] = set()
    for line in lines:
        try:
            record = json.loads(line)
        except ValueError:
            continue
        condition = record.get("condition") if isinstance(record, dict) else None
        if isinstance(condition, str) and condition:
            codes.add(normalize(condition))
    return frozenset(codes)
