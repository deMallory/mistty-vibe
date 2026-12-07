"""The ledger's state file, read for the card's recap line and the silent count.

The ledger writes `<hub root>/mistty-ledger/sessions/<session>.json` with
`active`, `off_noticed` and `entries`; each entry holds `index`, `turn_id`,
`summary`, `file_paths`, `tool_names` and `tokens`. The watcher reads that file
and never writes it: the ledger's own pre_agent still injects its entries, and
the recap is the one line the watcher adds.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from store_root import safe_token

LEDGER_STORE = "mistty-ledger"
SUMMARY_CHARS = 80


@dataclass(frozen=True)
class LedgerFacts:
    present: bool
    active: bool
    entry_count: int
    last_index: int | None
    last_summary: str


NO_LEDGER = LedgerFacts(False, False, 0, None, "")


def state_path(hub_root: Path, session_id: str) -> Path:
    return hub_root / LEDGER_STORE / "sessions" / f"{safe_token(session_id)}.json"


def _int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def read(hub_root: Path, session_id: str) -> LedgerFacts:
    """The ledger's state, or an all-off reading when there is no file."""
    try:
        raw = json.loads(state_path(hub_root, session_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return NO_LEDGER
    if not isinstance(raw, dict):
        return NO_LEDGER
    entries: list[dict[str, Any]] = [
        entry for entry in raw.get("entries", []) if isinstance(entry, dict)
    ]
    last = entries[-1] if entries else {}
    index = _int(last.get("index"))
    summary = last.get("summary")
    return LedgerFacts(
        present=True,
        active=bool(raw.get("active")),
        entry_count=len(entries),
        last_index=index,
        last_summary=(
            summary.strip()[:SUMMARY_CHARS] if isinstance(summary, str) else ""
        ),
    )


def recap_line(facts: LedgerFacts) -> str:
    """The one recap line the card carries, or "" when there is nothing to recap."""
    if not facts.active or facts.last_index is None:
        return ""
    summary = f' "{facts.last_summary}"' if facts.last_summary else ""
    return f"- recap: entry #{facts.last_index}{summary} [mistty-ledger state]"
