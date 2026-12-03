"""The one store root every hook, MCP server and CLI of this plugin shares.

Hooks run with VIBE_HOME; a plugin MCP server runs with a short env that has
PLUGIN_DATA but never VIBE_HOME; a terminal CLI may have neither. One order
for every surface: VIBE_HOME if set, else the home recovered from PLUGIN_DATA,
else ~/.vibe. The store path stays <home>/mistty-hub/<name> either way.
"""

from __future__ import annotations

import os
from pathlib import Path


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


def vibe_home() -> Path:
    """The Vibe home every surface agrees on: `store_root` minus the hub tail."""
    return store_root("mistty-symbols").parents[1]


def store_root(name: str) -> Path:
    """`<home>/mistty-hub/<name>`: one root for every surface of the plugin."""
    home = os.environ.get("VIBE_HOME")
    base = (
        Path(home).expanduser() if home else _recovered_home() or Path.home() / ".vibe"
    )
    return base / "mistty-hub" / name
