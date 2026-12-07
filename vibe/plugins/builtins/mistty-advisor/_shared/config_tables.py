"""The config.toml values a plugin owns, as the app server exports them.

A manifest declares the config paths its plugin reads in the ``ai.mistral.vibe``
extension's ``configTables``. The app server writes the person's own values for
them to ``<home>/mistty-hub/<plugin>/config-tables.json`` once per session,
because hooks and MCP servers are separate processes that cannot import
``vibe.core``. This module is how they read that file. Stdlib only: hooks run
under bare system python3.

An absent file, a damaged one, or one caught mid-replace is no table. The caller
then falls back to its own config file, so a person with no ``configTables``
values keeps exactly the behavior they had.
"""

from __future__ import annotations

import json
from typing import Any

from store_root import store_root

# Beside the plugin's other store files: <home>/mistty-hub/<plugin>/.
EXPORT_FILE_NAME = "config-tables.json"


def _exported(plugin: str) -> dict[str, Any]:
    """The whole export for one plugin, or an empty mapping."""
    path = store_root(plugin) / EXPORT_FILE_NAME
    for _ in range(2):
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            return {}
        try:
            data = json.loads(text)
        except ValueError:
            # A write caught in flight: one retry, then no table at all.
            continue
        return data if isinstance(data, dict) else {}
    return {}


def config_table(plugin: str, path: str) -> dict[str, Any]:
    """One config.toml table the plugin owns, or an empty mapping."""
    value = _exported(plugin).get(path)
    return value if isinstance(value, dict) else {}


def config_value(plugin: str, path: str) -> Any:
    """One config.toml scalar or list the plugin owns, or ``None``."""
    return _exported(plugin).get(path)
