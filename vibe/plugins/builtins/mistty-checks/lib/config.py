"""The checks plugin's one switch.

`<home>/mistty-hub/checks/config.json` holds `enabled`, true by default. A false
value leaves every hook point inert: no turn record, no send-back, no output.
The key is a file key only, read once at hook start, so one place turns the
plugin off (ADR 0023). A missing, unreadable or malformed file leaves the
plugin on: a broken config never silences the checks by accident.
"""

from __future__ import annotations

import json
from pathlib import Path

STORE_NAME = "checks"
CONFIG_NAME = "config.json"
DEFAULT_ENABLED = True


def enabled(store: Path) -> bool:
    """The switch; anything but a false `enabled` leaves the plugin on."""
    try:
        loaded = json.loads((store / CONFIG_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return DEFAULT_ENABLED
    if not isinstance(loaded, dict):
        return DEFAULT_ENABLED
    value = loaded.get("enabled", DEFAULT_ENABLED)
    return value if isinstance(value, bool) else DEFAULT_ENABLED
