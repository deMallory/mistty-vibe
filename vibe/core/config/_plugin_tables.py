"""Config.toml keys a plugin owns, and the raw values it reads from them.

A plugin's manifest can declare, in its ``ai.mistral.vibe`` extension, the
``configTables`` key: dotted key paths from the config root that the plugin
owns. Three shapes work, because an entry is a path, not a table name: a
top-level table (``advisor``), a top-level scalar
(``native_governance_enabled``), and a sub-key of a table Vibe itself owns
(``session_logging.search_homes``).

Two consumers share this module:

- The unknown-key check (``find_unused_keys``) skips the owned paths, so a
  setting a plugin reads is not reported as one Vibe ignores.
- ``vibe.app_server._plugin_config_tables`` exports the merged raw values of
  the owned paths to the plugin's store root (``<home>/mistty-hub/<plugin>/
  config-tables.json``), because plugin hooks and MCP servers are separate
  stdlib-only processes that cannot import ``vibe.core``.

The manifest scan here parses manifests as JSON and never imports plugin
code: plugin enablement depends on the config, so loading plugins from here
would cycle. A manifest that cannot be read or parsed is skipped; the plugin
loader reports it in its own diagnostics.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
import importlib
import json
from pathlib import Path
from typing import Any

from vibe.utils.io import read_safe

_VIBE_EXTENSION_KEY = "ai.mistral.vibe"
_MANIFEST_NAME = "plugin.json"
_BUILTIN_PLUGINS_PACKAGE = "vibe.plugins.builtins"

# Not exported: callers match on identity (`is _MISSING`).
_MISSING = object()


def packaged_builtin_plugin_root() -> Path | None:
    """The shipped builtins' directory, found through the installed package.

    ``None`` when the package is absent (a harness stripped of its builtins):
    the scan then sees user plugins only.
    """
    try:
        package = importlib.import_module(_BUILTIN_PLUGINS_PACKAGE)
    except ImportError:
        return None
    module_file = getattr(package, "__file__", None)
    return Path(module_file).parent if module_file else None


def user_plugin_root(home: Path) -> Path:
    """Where a user installs plugins: ``<home>/plugins``."""
    return home / "plugins"


def manifest_config_tables(manifest_path: Path) -> tuple[str, ...]:
    """The ``configTables`` a plugin manifest declares, validated, as a tuple.

    A manifest that cannot be read or parsed, or a ``configTables`` that is
    not a list of valid dotted paths, yields an empty tuple: the plugin
    loader's own diagnostics report such a manifest, and a broken manifest
    must not break config load.
    """
    try:
        document = json.loads(read_safe(manifest_path, raise_on_error=True).text)
    except (OSError, ValueError):
        return ()
    if not isinstance(document, Mapping):
        return ()
    extensions = document.get("extensions")
    extension = (
        extensions.get(_VIBE_EXTENSION_KEY) if isinstance(extensions, Mapping) else None
    )
    tables = extension.get("configTables") if isinstance(extension, Mapping) else None
    if not isinstance(tables, list):
        return ()
    return tuple(
        path for path in tables if isinstance(path, str) and _valid_dotted_path(path)
    )


def scan_plugin_config_tables(
    builtin_roots: Iterable[Path], user_root: Path | None
) -> dict[str, tuple[str, ...]]:
    """Each installed plugin with the config paths its manifest declares.

    Builtin manifests sit under the shipped builtins root; a user plugin is
    ``<user_root>/<name>/plugin.json``. The first plugin to declare a path
    owns it.
    """
    owned: dict[str, tuple[str, ...]] = {}
    for root in (*builtin_roots, *([user_root] if user_root is not None else ())):
        for manifest_path in sorted(root.glob(f"*/{_MANIFEST_NAME}")):
            tables = manifest_config_tables(manifest_path)
            if tables:
                owned.setdefault(manifest_path.parent.name, tables)
    return owned


def plugin_owned_paths() -> frozenset[str]:
    """Every config path any installed plugin owns: builtins and user plugins."""
    builtin_root = packaged_builtin_plugin_root()
    from vibe.core.paths._vibe_home import VIBE_HOME

    owned = scan_plugin_config_tables(
        [builtin_root] if builtin_root is not None else [],
        user_plugin_root(VIBE_HOME.path),
    )
    return frozenset(path for tables in owned.values() for path in tables)


def merged_value_at(
    layers: Sequence[tuple[str, Mapping[str, Any]]], dotted_path: str
) -> Any:
    """The raw value ``dotted_path`` holds once the layers merge.

    ``layers`` runs lowest to highest priority. A scalar or list is replaced
    by the highest layer that sets it; mappings merge key by key, a later
    layer's leaf winning, so a table may be split across layers. The path set
    by no layer is reported as missing (compare with ``_MISSING``).
    """
    merged: Any = _MISSING
    segments = dotted_path.split(".")
    for _, data in layers:
        value: Any = data
        for segment in segments:
            if not isinstance(value, Mapping) or segment not in value:
                break
            value = value[segment]
        else:
            merged = _merge_leaf(merged, value)
    return merged


def merged_plugin_tables(
    layers: Sequence[tuple[str, Mapping[str, Any]]], owned: Mapping[str, Sequence[str]]
) -> dict[str, dict[str, Any]]:
    """Each plugin with the merged raw values of the config paths it owns.

    A path no layer sets is absent from the plugin's mapping.
    """
    exported: dict[str, dict[str, Any]] = {}
    for plugin, paths in owned.items():
        values = {
            path: merged
            for path in paths
            if (merged := merged_value_at(layers, path)) is not _MISSING
        }
        if values:
            exported[plugin] = values
    return exported


def _merge_leaf(existing: Any, value: Any) -> Any:
    if not isinstance(existing, Mapping) or not isinstance(value, Mapping):
        return value
    merged = dict(existing)
    for key, leaf in value.items():
        merged[key] = _merge_leaf(merged.get(key), leaf)
    return merged


def _valid_dotted_path(path: str) -> bool:
    segments = path.split(".")
    return all(segment and segment.strip() == segment for segment in segments)
