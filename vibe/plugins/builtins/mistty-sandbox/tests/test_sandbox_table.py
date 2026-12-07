"""Rows for the `[sandbox]` table this plugin owns, restoring MISTTy 2.x.

A person who writes the table in config.toml turns the sandbox on: the table's
presence is the enablement signal, `enabled = false` excepted. Keys it leaves
out come from the plugin's own config.toml, which stays the fallback.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-sandbox
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
from typing import Any
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "hooks"))

import hint  # noqa: E402
import sandbox  # noqa: E402


class SandboxTable(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "vibe-home"
        self._env = os.environ.get("VIBE_HOME")
        os.environ["VIBE_HOME"] = str(self.home)
        self.addCleanup(self.restore_home)

    def restore_home(self) -> None:
        if self._env is None:
            os.environ.pop("VIBE_HOME", None)
        else:
            os.environ["VIBE_HOME"] = self._env

    def exported(self, **table: Any) -> None:
        path = self.home / "mistty-hub" / "mistty-sandbox" / "config-tables.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"sandbox": table}), encoding="utf-8")

    def file_config(self, body: str) -> None:
        path = self.home / "mistty-hub" / "sandbox" / "config.toml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")

    def test_the_table_alone_turns_the_sandbox_on(self) -> None:
        self.exported(writable_paths=["/Users/someone/vault-rag"])

        self.assertEqual(
            sandbox.load_config(),
            sandbox.Config(True, ("/Users/someone/vault-rag",), sandbox.ALLOW),
        )

    def test_the_table_can_turn_the_sandbox_off(self) -> None:
        self.exported(enabled=False, writable_paths=["/Users/someone/vault-rag"])

        self.assertFalse(sandbox.load_config().enabled)

    def test_the_table_wins_per_key_and_the_file_fills_the_gaps(self) -> None:
        self.file_config(
            'enabled = false\nnetwork = "deny"\nwritable_paths = ["/file"]\n'
        )
        self.exported(writable_paths=["/table"])

        self.assertEqual(
            sandbox.load_config(), sandbox.Config(True, ("/table",), sandbox.DENY)
        )

    def test_no_table_keeps_the_plugin_config_file(self) -> None:
        self.file_config('enabled = true\nwritable_paths = ["/file"]\n')

        self.assertEqual(
            sandbox.load_config(), sandbox.Config(True, ("/file",), sandbox.ALLOW)
        )

    def test_no_table_and_no_file_keeps_the_sandbox_off(self) -> None:
        self.assertFalse(sandbox.load_config().enabled)

    def test_the_hint_names_config_toml_when_the_table_is_the_source(self) -> None:
        self.exported(writable_paths=["/x"])

        text = hint.hint(
            "/usr/bin/sandbox-exec -f p.sb /bin/bash -c 'touch /etc/x'",
            {"returncode": 1, "stderr": "touch: /etc/x: Operation not permitted"},
            None,
        )

        assert text is not None
        self.assertIn("[sandbox]", text)
        self.assertIn("writable_paths", text)

    def test_the_hint_names_the_plugin_file_without_a_table(self) -> None:
        text = hint.hint(
            "/usr/bin/sandbox-exec -f p.sb /bin/bash -c 'touch /etc/x'",
            {"returncode": 1, "stderr": "touch: /etc/x: Operation not permitted"},
            None,
        )

        assert text is not None
        self.assertIn("mistty-hub/sandbox/config.toml", text)

    def test_a_damaged_export_keeps_the_plugin_config_file(self) -> None:
        self.file_config("enabled = true\n")
        path = self.home / "mistty-hub" / "mistty-sandbox" / "config-tables.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{ not json", encoding="utf-8")

        self.assertTrue(sandbox.load_config().enabled)
