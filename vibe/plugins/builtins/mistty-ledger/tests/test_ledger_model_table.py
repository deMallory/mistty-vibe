"""Rows for the `[ledger_model]` table this plugin owns, as MISTTy 2.x had it.

The table names the model the ledger writes its turns with: `name` (else
`alias`) is the model, `context_window` its window. Its endpoint is still
`MISTTY_LEDGER_URL` or the plugin's own config.json, so a table that names no
url leaves the ledger off.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-ledger
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "lib"))

import ledger_config  # noqa: E402

TABLE = {
    "alias": "ministral-3b-local",
    "name": "ministral-3b",
    "provider": "llamacpp",
    "context_window": 8192,
}


class LedgerModelTable(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "vibe-home"
        self.store = self.home / "mistty-hub" / "mistty-ledger"
        self._env = dict(os.environ)
        self.addCleanup(self._restore_env)
        os.environ["VIBE_HOME"] = str(self.home)
        os.environ.pop("MISTTY_LEDGER_URL", None)

    def _restore_env(self) -> None:
        os.environ.clear()
        os.environ.update(self._env)

    def exported(self, **table: object) -> None:
        path = self.home / "mistty-hub" / "mistty-ledger" / "config-tables.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"ledger_model": table}), encoding="utf-8")

    def file_config(self, **values: object) -> None:
        self.store.mkdir(parents=True, exist_ok=True)
        (self.store / "config.json").write_text(json.dumps(values), encoding="utf-8")

    def test_the_table_names_the_model_and_its_window(self) -> None:
        self.exported(url="http://table.invalid/v1/chat/completions", **TABLE)

        config = ledger_config.load_config(self.store)

        assert config is not None
        self.assertEqual(config.model, "ministral-3b")
        self.assertEqual(config.model_context_window, 8192)
        self.assertEqual(config.url, "http://table.invalid/v1/chat/completions")

    def test_the_alias_names_the_model_when_it_has_no_name(self) -> None:
        self.exported(url="http://table.invalid/v1/chat/completions", alias="local")

        config = ledger_config.load_config(self.store)

        assert config is not None
        self.assertEqual(config.model, "local")

    def test_the_env_url_beats_the_table(self) -> None:
        self.exported(url="http://table.invalid/v1/chat/completions", **TABLE)
        os.environ["MISTTY_LEDGER_URL"] = "http://env.invalid/v1/chat/completions"

        config = ledger_config.load_config(self.store)

        assert config is not None
        self.assertEqual(config.url, "http://env.invalid/v1/chat/completions")

    def test_the_table_beats_the_plugin_config_file(self) -> None:
        self.file_config(
            url="http://file.invalid/v1/chat/completions", model="from-file"
        )
        self.exported(url="http://table.invalid/v1/chat/completions", **TABLE)

        config = ledger_config.load_config(self.store)

        assert config is not None
        self.assertEqual(config.url, "http://table.invalid/v1/chat/completions")
        self.assertEqual(config.model, "ministral-3b")

    def test_no_table_keeps_the_plugin_config_file(self) -> None:
        self.file_config(
            url="http://file.invalid/v1/chat/completions", model="from-file"
        )

        config = ledger_config.load_config(self.store)

        assert config is not None
        self.assertEqual(config.model, "from-file")

    def test_a_table_with_no_url_and_no_env_is_off(self) -> None:
        self.exported(**TABLE)

        self.assertIsNone(ledger_config.load_config(self.store))

    def test_the_fallback_table_names_its_endpoint_model_and_key(self) -> None:
        self.exported(
            url="http://table.invalid/v1/chat/completions",
            fallback={
                "url": "http://cloud.invalid/v1/chat/completions",
                "name": "cloud-model",
                "api_key_env_var": "CLOUD_KEY",
            },
            **TABLE,
        )

        config = ledger_config.load_config(self.store)

        assert config is not None
        self.assertEqual(
            config.fallback,
            ledger_config.Endpoint(
                url="http://cloud.invalid/v1/chat/completions",
                model="cloud-model",
                api_key_env_var="CLOUD_KEY",
            ),
        )

    def test_the_table_names_the_main_endpoint_key(self) -> None:
        self.exported(
            url="http://cloud.invalid/v1/chat/completions",
            api_key_env_var="CLOUD_KEY",
            **TABLE,
        )

        config = ledger_config.load_config(self.store)

        assert config is not None
        self.assertEqual(config.api_key_env_var, "CLOUD_KEY")

    def test_a_fallback_with_no_url_is_no_fallback(self) -> None:
        self.exported(
            url="http://table.invalid/v1/chat/completions",
            fallback={"name": "cloud-model"},
            **TABLE,
        )

        config = ledger_config.load_config(self.store)

        assert config is not None
        self.assertIsNone(config.fallback)
