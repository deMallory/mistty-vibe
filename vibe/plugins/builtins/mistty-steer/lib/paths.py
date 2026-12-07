"""The one home every surface of the steer plugin resolves state from.

A hook runs with VIBE_HOME; a terminal CLI may have neither VIBE_HOME nor
PLUGIN_DATA. One order for both surfaces, the watcher's: VIBE_HOME if set, else
the home recovered from PLUGIN_DATA, else ~/.vibe. The store stays
<home>/mistty-hub/mistty-steer, so it survives a reinstall of the plugin.
"""

from __future__ import annotations

import os
from pathlib import Path

STORE_NAME = "mistty-steer"
GRANTS_NAME = "grants.json"
RECORD_NAME = "steers.jsonl"
STEPS_NAME = "steps"
DIR_MODE = 0o700

SAFE_CHARS = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-"
)


def safe_token(value: str) -> str:
    """One session id as a single file name: every other char is `_`."""
    return "".join(char if char in SAFE_CHARS else "_" for char in value) or "session"


def _recovered_home() -> Path | None:
    """The home PLUGIN_DATA sits under, or None when it cannot be seen.

    PLUGIN_DATA is <home>/logs/.../data/<session>/<plugin>, a convention rather
    than a contract, so the walk takes the first "logs" ancestor's parent.
    """
    data = os.environ.get("PLUGIN_DATA")
    if not data:
        return None
    for parent in Path(data).expanduser().parents:
        if parent.name == "logs":
            return parent.parent
    return None


def home_dir() -> Path:
    """The Vibe home this run belongs to."""
    home = os.environ.get("VIBE_HOME")
    return (
        Path(home).expanduser() if home else _recovered_home() or Path.home() / ".vibe"
    )


def store_root() -> Path:
    """`<home>/mistty-hub/mistty-steer`: one root for the hook and the CLI."""
    return home_dir() / "mistty-hub" / STORE_NAME


def grants_path(store: Path) -> Path:
    return store / GRANTS_NAME


def record_path(store: Path) -> Path:
    return store / RECORD_NAME


def steps_dir(store: Path) -> Path:
    return store / STEPS_NAME


def step_path(store: Path, session_id: str) -> Path:
    return steps_dir(store) / f"{safe_token(session_id)}.json"
