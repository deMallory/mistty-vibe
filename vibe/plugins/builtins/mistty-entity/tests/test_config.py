"""The one config table: off with no url, the env override, and no default host.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-entity/tests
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

import entity_config

SOURCES = sorted([*(PLUGIN / "lib").glob("*.py"), *(PLUGIN / "hooks").glob("*.py")])

SOME_URL = "http://127.0.0.1:9/v1/chat/completions"


class ConfigTest(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.store = Path(self._dir.name)
        saved = os.environ.pop(entity_config.ENV_URL, None)

        def restore() -> None:
            if saved is not None:
                os.environ[entity_config.ENV_URL] = saved

        self.addCleanup(restore)

    def write(self, config: dict[str, object] | str) -> None:
        text = config if isinstance(config, str) else json.dumps(config)
        (self.store / "config.json").write_text(text, encoding="utf-8")

    def test_off_without_url(self) -> None:
        self.assertIsNone(entity_config.load_config(self.store))

    def test_off_when_the_config_is_corrupt(self) -> None:
        self.write("{not json")
        self.assertIsNone(entity_config.load_config(self.store))

    def test_url_comes_from_the_config(self) -> None:
        self.write({"url": SOME_URL, "name": "test-model"})
        config = entity_config.load_config(self.store)
        self.assertIsNotNone(config)
        assert config is not None
        self.assertEqual(SOME_URL, config.url)
        self.assertEqual("test-model", config.name)

    def test_env_wins_and_turns_the_plugin_on_alone(self) -> None:
        os.environ[entity_config.ENV_URL] = SOME_URL
        config = entity_config.load_config(self.store)
        self.assertIsNotNone(config)
        assert config is not None
        self.assertEqual(SOME_URL, config.url)
        self.assertEqual(entity_config.DEFAULT_NAME, config.name)

    def test_the_name_defaults_and_is_never_a_host(self) -> None:
        self.write({"url": SOME_URL})
        config = entity_config.load_config(self.store)
        assert config is not None
        self.assertEqual("mistral-small-latest", config.name)
        self.assertNotIn("/", config.name)

    def test_empty_key_variable_means_no_header(self) -> None:
        self.write({"url": SOME_URL, "api_key_env_var": "   "})
        config = entity_config.load_config(self.store)
        assert config is not None
        self.assertIsNone(config.api_key_env_var)

    def test_a_key_variable_is_kept(self) -> None:
        self.write({"url": SOME_URL, "api_key_env_var": "ENTITY_KEY"})
        config = entity_config.load_config(self.store)
        assert config is not None
        self.assertEqual("ENTITY_KEY", config.api_key_env_var)

    def test_the_timeout_defaults_and_rejects_junk(self) -> None:
        self.write({"url": SOME_URL})
        config = entity_config.load_config(self.store)
        assert config is not None
        self.assertEqual(30.0, config.request_timeout_s)
        for junk in ("soon", 0, -3, True, None):
            self.write({"url": SOME_URL, "request_timeout_s": junk})
            config = entity_config.load_config(self.store)
            assert config is not None
            self.assertEqual(30.0, config.request_timeout_s, junk)

    def test_a_positive_timeout_is_kept(self) -> None:
        self.write({"url": SOME_URL, "request_timeout_s": 2.5})
        config = entity_config.load_config(self.store)
        assert config is not None
        self.assertEqual(2.5, config.request_timeout_s)

    def test_no_default_host_in_lib_and_hooks(self) -> None:
        self.assertTrue(SOURCES)
        for path in SOURCES:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("http://", text, path.name)
            self.assertNotIn("https://", text, path.name)


if __name__ == "__main__":
    unittest.main()
