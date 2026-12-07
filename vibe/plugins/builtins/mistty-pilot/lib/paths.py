"""The one store root every surface of the pilot resolves state from.

A command run from a terminal has neither VIBE_HOME nor PLUGIN_DATA, a plugin
surface has PLUGIN_DATA, and a hook has VIBE_HOME. One order for all of them:
VIBE_HOME if set, else the home recovered from PLUGIN_DATA, else ~/.vibe. The
store stays <home>/mistty-hub/mistty-pilot, so it survives a reinstall.
"""

from __future__ import annotations

import os
from pathlib import Path

STORE_NAME = "mistty-pilot"
POOL_NAME = "pool.json"
OUTCOMES_NAME = "outcomes.jsonl"
DIR_MODE = 0o700
FILE_MODE = 0o600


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
    """`<home>/mistty-hub/mistty-pilot`: one root for every command."""
    return home_dir() / "mistty-hub" / STORE_NAME


def pool_path(store: Path) -> Path:
    return store / POOL_NAME


def outcomes_path(store: Path) -> Path:
    return store / OUTCOMES_NAME


def steer_record_path(home: Path) -> Path:
    """The steer plugin's record: the label source (G4, MTY-1469)."""
    return home / "mistty-hub" / "mistty-steer" / "steers.jsonl"


def incident_log_path(home: Path) -> Path:
    """The watcher's incident log: the damage source (G3, MTY-1467)."""
    return home / "mistty-hub" / "mistty-watcher" / "incidents.jsonl"
