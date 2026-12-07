"""The one home every surface of this plugin resolves state from.

Hooks run with VIBE_HOME; a plugin MCP server runs with a short env that has
PLUGIN_DATA but never VIBE_HOME; a terminal CLI may have neither. One order for
every surface: VIBE_HOME if set, else the home recovered from PLUGIN_DATA, else
~/.vibe. The store stays <home>/mistty-hub/<name>, the session store the card
reads stays <home>/logs/session/unified.
"""

from __future__ import annotations

import os
from pathlib import Path

SAFE_CHARS = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-"
)


def safe_token(value: str) -> str:
    """One session id as a single file or folder name: every other char is `_`.

    The id comes from the host event and names a path in three readers, so they
    all take it through this one function.
    """
    return "".join(char if char in SAFE_CHARS else "_" for char in value) or "session"


def _recovered_home() -> Path | None:
    """The home PLUGIN_DATA sits under, or None when it cannot be seen.

    PLUGIN_DATA is <home>/logs/.../data/<session>/<plugin>, a convention of
    Vibe 3.1.4 rather than a contract, so the walk looks for the first "logs"
    ancestor and takes its parent. A miss falls back to ~/.vibe.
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


def store_root(name: str) -> Path:
    """`<home>/mistty-hub/<name>`: one root for every surface of the plugin."""
    return home_dir() / "mistty-hub" / name
