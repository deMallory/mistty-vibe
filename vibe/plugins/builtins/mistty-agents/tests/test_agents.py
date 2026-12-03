"""Schema and policy tests for the mistty-agents plugin's agent files.

Each agent TOML must pass 3.1.5's strict plugin agent schema
(``vibe.core.plugins._native._PluginAgentDocument``: extra keys and aliases
are rejected outright), the reviewer and planner must not be able to write
files, the worker must keep the write tools, and no agent may pin a model or
carry a personal string.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-agents/tests
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import tomllib
import unittest

from vibe.core.plugins._native import (
    _PLUGIN_COMPONENT_NAME_PATTERN,
    _PluginAgentDocument,
)

PLUGIN = Path(__file__).resolve().parents[1]
AGENTS = PLUGIN / "ai.mistral.vibe" / "agents"
AGENT_NAMES = ("planner", "reviewer", "worker")
READ_ONLY_AGENTS = ("planner", "reviewer")
WRITE_TOOLS = ("edit", "write_file")


class MisttyAgents(unittest.TestCase):
    def setUp(self) -> None:
        self.raw: dict[str, dict[str, object]] = {}
        self.documents: dict[str, _PluginAgentDocument] = {}
        for name in AGENT_NAMES:
            with (AGENTS / f"{name}.toml").open("rb") as f:
                data = tomllib.load(f)
            self.raw[name] = data
            self.documents[name] = _PluginAgentDocument.model_validate(data)

    def test_every_agent_file_passes_the_strict_schema(self) -> None:
        for name, document in self.documents.items():
            self.assertEqual(1, document.schema_version, name)
            self.assertEqual("subagent", document.agent_type, name)

    def test_agent_filenames_are_lowercase_kebab_case(self) -> None:
        pattern = re.compile(_PLUGIN_COMPONENT_NAME_PATTERN)
        for path in sorted(AGENTS.glob("*.toml")):
            self.assertIsNotNone(pattern.fullmatch(path.stem), path.name)
            self.assertIn(path.stem, AGENT_NAMES, path.name)

    def test_reviewer_and_planner_cannot_write_files(self) -> None:
        for name in READ_ONLY_AGENTS:
            document = self.documents[name]
            self.assertEqual([], document.disabled_tools, name)
            self.assertEqual({}, document.tools, name)
            for tool in WRITE_TOOLS:
                self.assertNotIn(tool, document.enabled_tools, f"{name}: {tool}")

    def test_reviewer_and_planner_enable_only_read_tools(self) -> None:
        for name in READ_ONLY_AGENTS:
            self.assertTrue(self.documents[name].enabled_tools, name)
            self.assertEqual("safe", self.documents[name].safety, name)

    def test_worker_keeps_the_write_tools(self) -> None:
        document = self.documents["worker"]
        self.assertEqual("neutral", document.safety)
        self.assertEqual([], document.disabled_tools)
        self.assertEqual({}, document.tools)
        for tool in WRITE_TOOLS:
            self.assertNotIn(tool, document.enabled_tools, tool)

    def test_no_agent_pins_a_model_or_carries_extra_keys(self) -> None:
        for name, document in self.documents.items():
            self.assertIsNone(document.active_model, name)
            self.assertNotIn("models", self.raw[name], name)
            self.assertNotIn("thinking", self.raw[name], name)

    def test_the_plugin_manifest_names_the_plugin(self) -> None:
        with (PLUGIN / "plugin.json").open(encoding="utf-8") as f:
            manifest = json.load(f)
        self.assertEqual("mistty-agents", manifest["name"])
