"""The watcher's config: empty by default, no channel of its own.

`<store root>/config.json` holds `phone_command` (an argv list, so no shell),
`phone_timeout_s`, `waiting_minutes`, `silent_ledger_turns` and
`phone_budget_per_hour`. An empty `phone_command` means record only: the phone
half stays off until someone names a channel. No default host and no default
command are ever assumed, in code, tests or docs.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

DEFAULT_WAITING_MINUTES = 10
DEFAULT_SILENT_LEDGER_TURNS = 2
DEFAULT_PHONE_TIMEOUT_S = 5.0
DEFAULT_PHONE_BUDGET_PER_HOUR = 8

DEFAULTS: dict[str, Any] = {
    "waiting_minutes": DEFAULT_WAITING_MINUTES,
    "silent_ledger_turns": DEFAULT_SILENT_LEDGER_TURNS,
    "phone_timeout_s": DEFAULT_PHONE_TIMEOUT_S,
    "phone_budget_per_hour": DEFAULT_PHONE_BUDGET_PER_HOUR,
}


@dataclass(frozen=True)
class WatcherConfig:
    """One resolved config. Every value has a default; none needs a channel."""

    phone_command: tuple[str, ...] = ()
    phone_timeout_s: float = DEFAULT_PHONE_TIMEOUT_S
    waiting_minutes: int = DEFAULT_WAITING_MINUTES
    silent_ledger_turns: int = DEFAULT_SILENT_LEDGER_TURNS
    phone_budget_per_hour: int = DEFAULT_PHONE_BUDGET_PER_HOUR
    enabled: bool = True

    @property
    def waiting_ms(self) -> int:
        return self.waiting_minutes * 60_000


def _number(raw: dict[str, Any], key: str) -> float:
    value = raw.get(key, DEFAULTS[key])
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return float(DEFAULTS[key])
    return float(value)


def _positive(raw: dict[str, Any], key: str) -> int:
    value = int(_number(raw, key))
    return value if value > 0 else int(DEFAULTS[key])


def _command(raw: Any) -> tuple[str, ...]:
    """The phone command as an argv list; anything else runs nothing."""
    if not isinstance(raw, list):
        return ()
    words = tuple(word for word in raw if isinstance(word, str) and word)
    return words if len(words) == len(raw) else ()


def _switch(value: object) -> bool:
    """The plugin switch; anything but a false `enabled` leaves the watcher on."""
    return value if isinstance(value, bool) else True


def load_config(store: Path) -> WatcherConfig:
    """The resolved config; a missing or unreadable file is the empty config."""
    raw: dict[str, Any] = {}
    try:
        loaded = json.loads((store / "config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        loaded = {}
    if isinstance(loaded, dict):
        raw = loaded
    return WatcherConfig(
        phone_command=_command(raw.get("phone_command")),
        phone_timeout_s=_number(raw, "phone_timeout_s"),
        waiting_minutes=_positive(raw, "waiting_minutes"),
        silent_ledger_turns=_positive(raw, "silent_ledger_turns"),
        phone_budget_per_hour=_positive(raw, "phone_budget_per_hour"),
        enabled=_switch(raw.get("enabled")),
    )
