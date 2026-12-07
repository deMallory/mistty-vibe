"""The manifest scan and merged-value accessor for plugin-owned config paths."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from vibe.core.config._plugin_tables import (
    _MISSING,
    manifest_config_tables,
    merged_plugin_tables,
    merged_value_at,
    packaged_builtin_plugin_root,
    plugin_owned_paths,
    scan_plugin_config_tables,
)
from vibe.core.plugins._native import _VibePluginExtension


def write_plugin(root: Path, name: str, config_tables: object) -> Path:
    plugin_dir = root / name
    plugin_dir.mkdir(parents=True)
    extension: dict[str, Any] = {"schemaVersion": 1}
    if config_tables is not None:
        extension["configTables"] = config_tables
    manifest = {
        "$schema": "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json",
        "name": name,
        "extensions": {"ai.mistral.vibe": extension},
    }
    (plugin_dir / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
    return plugin_dir


def test_scan_reads_builtin_and_user_manifests(tmp_path: Path) -> None:
    builtin_root = tmp_path / "builtins"
    write_plugin(builtin_root, "mistty-advisor", ["advisor", "ledger_model"])
    user_root = tmp_path / "plugins"
    write_plugin(user_root, "my-sandbox", ["sandbox"])

    owned = scan_plugin_config_tables([builtin_root], user_root)

    assert owned == {
        "mistty-advisor": ("advisor", "ledger_model"),
        "my-sandbox": ("sandbox",),
    }


def test_scan_without_a_user_root(tmp_path: Path) -> None:
    builtin_root = tmp_path / "builtins"
    write_plugin(builtin_root, "mistty-memory", ["memory"])

    assert scan_plugin_config_tables([builtin_root], None) == {
        "mistty-memory": ("memory",)
    }


def test_scan_tolerates_a_malformed_manifest(tmp_path: Path) -> None:
    builtin_root = tmp_path / "builtins"
    broken = builtin_root / "broken"
    broken.mkdir(parents=True)
    (broken / "plugin.json").write_text("{not json", encoding="utf-8")
    user_root = tmp_path / "plugins"
    write_plugin(user_root, "mistty-advisor", ["advisor"])

    owned = scan_plugin_config_tables([builtin_root], user_root)

    assert owned == {"mistty-advisor": ("advisor",)}


def test_a_manifest_without_config_tables_declares_none(tmp_path: Path) -> None:
    root = tmp_path / "plugins"
    plugin_dir = root / "plain"
    plugin_dir.mkdir(parents=True)
    manifest = {
        "$schema": "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json",
        "name": "plain",
    }
    (plugin_dir / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")

    assert manifest_config_tables(plugin_dir / "plugin.json") == ()
    assert scan_plugin_config_tables([], root) == {}


def test_scan_never_imports_plugin_code(tmp_path: Path) -> None:
    root = tmp_path / "plugins"
    plugin_dir = write_plugin(root, "mistty-advisor", ["advisor"])
    (plugin_dir / "broken.py").write_text(
        "raise RuntimeError('plugin code was imported')", encoding="utf-8"
    )

    assert scan_plugin_config_tables([], root) == {"mistty-advisor": ("advisor",)}


def test_packaged_builtin_root_holds_the_shipped_plugins() -> None:
    root = packaged_builtin_plugin_root()

    assert root is not None
    assert (root / "mistty-advisor" / "plugin.json").is_file()


def test_merged_value_replaces_scalars_with_the_highest_layer() -> None:
    layers = [
        ("user-toml", {"native_governance_enabled": True}),
        ("project-toml", {"native_governance_enabled": False}),
    ]

    assert merged_value_at(layers, "native_governance_enabled") is False


def test_merged_value_deep_merges_tables_across_layers() -> None:
    layers = [
        ("user-toml", {"advisor": {"name": "mistty-advisor", "timeout": 30}}),
        ("project-toml", {"advisor": {"timeout": 60}}),
    ]

    assert merged_value_at(layers, "advisor") == {
        "name": "mistty-advisor",
        "timeout": 60,
    }


def test_merged_value_reads_a_subkey_of_a_declared_table() -> None:
    layers = [
        ("user-toml", {"session_logging": {"search_homes": ["~/.vibe"]}}),
        ("project-toml", {"session_logging": {"generate_titles": False}}),
    ]

    assert merged_value_at(layers, "session_logging.search_homes") == ["~/.vibe"]


def test_merged_value_reports_an_unset_path_as_missing() -> None:
    assert merged_value_at([("user-toml", {})], "advisor") is _MISSING
    assert (
        merged_value_at([("user-toml", {"advisor": {}})], "advisor.model") is _MISSING
    )


def test_merged_plugin_tables_export_what_layers_set() -> None:
    layers = [("user-toml", {"advisor": {"model": "m"}, "memory": {"enabled": True}})]

    exported = merged_plugin_tables(
        layers,
        {
            "mistty-advisor": ("advisor", "ledger_model"),
            "mistty-memory": ("memory.enabled",),
            "mistty-gates": ("native_governance_enabled",),
        },
    )

    assert exported == {
        "mistty-advisor": {"advisor": {"model": "m"}},
        "mistty-memory": {"memory.enabled": True},
    }


def test_extension_parses_config_tables_with_its_alias() -> None:
    extension = _VibePluginExtension.model_validate({
        "schemaVersion": 1,
        "configTables": ["advisor", "memory.enabled"],
    })

    assert extension.config_tables == ["advisor", "memory.enabled"]


def test_extension_refuses_a_malformed_config_table_entry() -> None:
    with pytest.raises(ValueError, match="dotted config paths"):
        _VibePluginExtension.model_validate({
            "schemaVersion": 1,
            "configTables": ["has spaces"],
        })


def test_extension_refuses_duplicate_config_tables() -> None:
    with pytest.raises(ValueError, match="unique"):
        _VibePluginExtension.model_validate({
            "schemaVersion": 1,
            "configTables": ["advisor", "advisor"],
        })


def test_manifest_reader_validates_the_same_shape(tmp_path: Path) -> None:
    plugin_dir = write_plugin(tmp_path, "mistty-advisor", ["advisor", "memory.enabled"])

    assert manifest_config_tables(plugin_dir / "plugin.json") == (
        "advisor",
        "memory.enabled",
    )


def test_plugin_owned_paths_reads_the_user_plugins(config_dir: Path) -> None:
    write_plugin(config_dir / "plugins", "mistty-advisor", ["advisor"])

    assert "advisor" in plugin_owned_paths()
