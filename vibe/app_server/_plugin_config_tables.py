"""Export each loaded plugin's owned config values to its store root.

Plugin hooks and MCP servers are separate stdlib-only processes: they cannot
import ``vibe.core`` to read the merged config. After a session's plugins
resolve, every loaded plugin whose manifest declares ``configTables`` gets
``<home>/mistty-hub/<plugin>/config-tables.json`` with the merged raw values
of the dotted paths it owns (see ``vibe.core.config._plugin_tables``).

The export file mirrors the current person-level config: a table the user
removed disappears from it, and when the plugin's owned paths are all
unset the file is deleted, so a plugin never acts on a stale export.

Only the person-level layers (``user-toml``, ``user-supplied``) are
exported: the file is one per home and shared by every project's sessions,
so a project layer's values — a widened ``writable_paths``, say — must not
leak into other projects' sessions. A plugin that needs per-project values
needs a per-session export, which is a separate design.

The plugin's other store files are never touched: this file name is the
export's own, and each write is atomic, so a reader always sees one
complete document. Concurrent sessions write the same path; the last
export wins — the trade the plugins' own store files already make.
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from vibe.core.config._plugin_tables import merged_plugin_tables
from vibe.core.paths import VIBE_HOME

if TYPE_CHECKING:
    from vibe.core.config.orchestrator import ConfigOrchestrator
    from vibe.core.config.vibe_schema import VibeConfigSchema
    from vibe.core.plugins import ResolvedPluginSet

_EXPORT_FILE_NAME = "config-tables.json"
# The store root is one per home and shared by every project's sessions, so
# only the layers a person writes are exported; project and session layers
# stay per-session.
_PERSON_LAYERS = frozenset({"user-toml", "user-supplied"})


async def export_plugin_config_tables(
    resolution: ResolvedPluginSet,
    config_orchestrator: ConfigOrchestrator[VibeConfigSchema] | None,
) -> list[Path]:
    """Write each loaded plugin's owned config values, and return the paths.

    Without an orchestrator (a resolve with no config) nothing is written:
    the merged layers are what the export carries. Plugins whose manifests
    declare no ``configTables`` export nothing.
    """
    owned = {
        plugin.name: plugin.config_tables
        for plugin in resolution.plugins
        if plugin.config_tables
    }
    if not owned or config_orchestrator is None:
        return []
    layers = [
        (layer.name, (await layer.load()).model_dump())
        for layer in config_orchestrator.layers
        if layer.name in _PERSON_LAYERS
    ]
    exported = merged_plugin_tables(layers, owned)
    return await asyncio.to_thread(
        _write_exports, owned, exported, VIBE_HOME.path / "mistty-hub"
    )


def _write_exports(
    owned: dict[str, tuple[str, ...]],
    exported: dict[str, dict[str, Any]],
    store_root: Path,
) -> list[Path]:
    written: list[Path] = []
    for plugin in sorted(owned):
        directory = store_root / plugin
        path = directory / _EXPORT_FILE_NAME
        values = exported.get(plugin)
        if not values:
            # Every owned path is unset now: the last export would leave the
            # plugin acting on a table the person removed.
            path.unlink(missing_ok=True)
            continue
        directory.mkdir(parents=True, exist_ok=True)
        document = json.dumps(values, indent=2, sort_keys=True)
        if path.is_file() and path.read_text(encoding="utf-8") == document:
            continue
        # A unique staging name per write: two sessions writing at once must
        # not interleave on one tmp file.
        staging = path.with_name(f"{path.name}.{os.getpid()}.{uuid4().hex}.tmp")
        staging.write_text(document, encoding="utf-8")
        staging.replace(path)
        written.append(path)
    return written
