"""The guard's one switch.

`<store root>/config.json` holds `enabled`, false by default in this builtin:
a new enforcement plugin ships off, so existing sessions do not change
behaviour unannounced (ADR 0023). The key is a file key only, read once at
hook start, so one place turns the plugin on or off without an uninstall. A
missing, unreadable or malformed file leaves the plugin off: a broken config
never arms a guard by accident.
"""

from __future__ import annotations

import json
from pathlib import Path

CONFIG_NAME = "config.json"
DEFAULT_ENABLED = False


def enabled(store: Path) -> bool:
    """The switch; anything but a true `enabled` leaves the plugin off."""
    try:
        loaded = json.loads((store / CONFIG_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return DEFAULT_ENABLED
    if not isinstance(loaded, dict):
        return DEFAULT_ENABLED
    value = loaded.get("enabled", DEFAULT_ENABLED)
    return value if isinstance(value, bool) else DEFAULT_ENABLED
