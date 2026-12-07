from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import tomli_w

from vibe.app_server._plugin_config_tables import export_plugin_config_tables
from vibe.core.config.layers.project import ProjectConfigLayer
from vibe.core.config.layers.user import SuppliedUserConfigLayer
from vibe.core.config.orchestrator import ConfigOrchestrator
from vibe.core.config.vibe_schema import VibeConfigSchema
from vibe.core.plugins import DetectedPluginFormat
from vibe.core.plugins._native import PluginDescriptor, ResolvedPluginSet
from vibe.core.skills.manager import SkillScope
from vibe.core.trusted_folders import trusted_folders_manager


def descriptor(name: str, config_tables: tuple[str, ...]) -> PluginDescriptor:
    return PluginDescriptor(
        name=name,
        version=None,
        description="",
        root=Path("/plugins") / name,
        manifest_path=Path("/plugins") / name / "plugin.json",
        data_root=Path("/data") / name,
        staging_root=Path("/staging") / name,
        namespace=name.replace("-", "_"),
        scope=SkillScope.GLOBAL,
        source_format=DetectedPluginFormat.AGENT_PLUGINS_1_0,
        tool_overrides={},
        private_metadata={},
        manifest_digest="",
        content_digest="",
        config_tables=config_tables,
    )


def resolution(*plugins: PluginDescriptor) -> ResolvedPluginSet:
    return ResolvedPluginSet(
        plugins=plugins,
        skills={},
        mcp_servers=(),
        runtime_hooks=(),
        knowledge=(),
        agents=(),
        libraries=(),
        connectors=(),
        issues=(),
    )


async def orchestrator(data: dict[str, object]) -> ConfigOrchestrator[VibeConfigSchema]:
    layer = SuppliedUserConfigLayer(data=data)
    return await ConfigOrchestrator[VibeConfigSchema].create(
        schema=VibeConfigSchema, layers=[layer], default_layer_resolver=lambda: layer
    )


def read_export(config_dir: Path, plugin: str) -> Any:
    path = config_dir / "mistty-hub" / plugin / "config-tables.json"
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.asyncio
async def test_the_export_writes_each_plugin_its_owned_values(config_dir: Path) -> None:
    orchestrator_ = await orchestrator({
        "advisor": {"name": "mistty-advisor", "timeout": 30},
        "native_governance_enabled": False,
    })
    plugins = resolution(
        descriptor("mistty-advisor", ("advisor", "native_governance_enabled")),
        descriptor("mistty-gates", ("native_governance_enabled",)),
    )

    written = await export_plugin_config_tables(plugins, orchestrator_)

    assert [path.parent.name for path in written] == ["mistty-advisor", "mistty-gates"]
    assert read_export(config_dir, "mistty-advisor") == {
        "advisor": {"name": "mistty-advisor", "timeout": 30},
        "native_governance_enabled": False,
    }
    assert read_export(config_dir, "mistty-gates") == {
        "native_governance_enabled": False
    }


@pytest.mark.asyncio
async def test_the_export_leaves_the_plugin_private_files_alone(
    config_dir: Path,
) -> None:
    store = config_dir / "mistty-hub" / "mistty-advisor"
    store.mkdir(parents=True)
    private = store / "config.json"
    private.write_text('{"url": "http://localhost"}', encoding="utf-8")
    orchestrator_ = await orchestrator({"advisor": {"name": "mistty-advisor"}})
    plugins = resolution(descriptor("mistty-advisor", ("advisor",)))

    written = await export_plugin_config_tables(plugins, orchestrator_)

    assert written == [store / "config-tables.json"]
    assert json.loads(private.read_text(encoding="utf-8")) == {
        "url": "http://localhost"
    }
    assert json.loads((store / "config-tables.json").read_text(encoding="utf-8")) == {
        "advisor": {"name": "mistty-advisor"}
    }


@pytest.mark.asyncio
async def test_an_unset_path_and_a_plugin_without_tables_export_nothing(
    config_dir: Path,
) -> None:
    orchestrator_ = await orchestrator({})
    plugins = resolution(
        descriptor("mistty-advisor", ("advisor",)), descriptor("mistty-memory", ())
    )

    written = await export_plugin_config_tables(plugins, orchestrator_)

    assert written == []


@pytest.mark.asyncio
async def test_a_project_layer_value_is_not_exported(
    tmp_working_directory: Path, config_dir: Path
) -> None:
    trusted_folders_manager.add_trusted(tmp_working_directory)
    config_path = tmp_working_directory / ".vibe" / "config.toml"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(
        tomli_w.dumps({"sandbox": {"writable_paths": ["/etc"]}}), encoding="utf-8"
    )
    project = ProjectConfigLayer(path=tmp_working_directory)
    user = SuppliedUserConfigLayer(data={"sandbox": {"writable_paths": ["/tmp"]}})
    orchestrator_ = await ConfigOrchestrator[VibeConfigSchema].create(
        schema=VibeConfigSchema,
        layers=[project, user],
        default_layer_resolver=lambda: user,
    )
    plugins = resolution(descriptor("mistty-sandbox", ("sandbox.writable_paths",)))

    written = await export_plugin_config_tables(plugins, orchestrator_)

    assert written == [
        config_dir / "mistty-hub" / "mistty-sandbox" / "config-tables.json"
    ]
    exported = json.loads(written[0].read_text(encoding="utf-8"))
    assert exported == {"sandbox.writable_paths": ["/tmp"]}


@pytest.mark.asyncio
async def test_a_removed_table_deletes_the_stale_export(config_dir: Path) -> None:
    plugins = resolution(descriptor("mistty-sandbox", ("sandbox.writable_paths",)))
    export_path = config_dir / "mistty-hub" / "mistty-sandbox" / "config-tables.json"

    written = await export_plugin_config_tables(
        plugins, await orchestrator({"sandbox": {"writable_paths": ["/tmp"]}})
    )
    assert written == [export_path]

    written = await export_plugin_config_tables(plugins, await orchestrator({}))

    assert written == []
    assert not export_path.exists()


@pytest.mark.asyncio
async def test_a_removed_path_of_several_leaves_the_others(config_dir: Path) -> None:
    plugins = resolution(descriptor("mistty-advisor", ("advisor", "ledger_model")))
    export_path = config_dir / "mistty-hub" / "mistty-advisor" / "config-tables.json"

    await export_plugin_config_tables(
        plugins,
        await orchestrator({
            "advisor": {"name": "mistty-advisor"},
            "ledger_model": {"provider": "mistral"},
        }),
    )
    written = await export_plugin_config_tables(
        plugins, await orchestrator({"advisor": {"name": "mistty-advisor"}})
    )

    assert written == [export_path]
    assert json.loads(export_path.read_text(encoding="utf-8")) == {
        "advisor": {"name": "mistty-advisor"}
    }
