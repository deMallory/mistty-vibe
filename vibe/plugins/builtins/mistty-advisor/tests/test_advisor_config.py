"""Rows for the `[advisor]` table this plugin owns, as MISTTy 2.x had it.

The table carries the scorer's url, model and timeout, so a config.toml that
sets them needs no private config.json. MISTTY_ADVISOR_URL still wins, and the
plugin's own config.json stays the fallback.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-advisor
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN / "tests"))
sys.path.insert(0, str(PLUGIN / "lib"))

import scorer  # noqa: E402
from test_advisor import (  # noqa: E402
    SESSION,
    closed_port_url,
    hook_env,
    make_server,
    post_tool_event,
    run_hook,
    scores_file,
    wait_for_lines,
)


class ScorerConfig(unittest.TestCase):
    """What the scorer reads, in process: the table over config.json."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self._saved = {
            name: os.environ.get(name) for name in ("VIBE_HOME", "MISTTY_ADVISOR_URL")
        }
        os.environ["VIBE_HOME"] = str(self.home)
        os.environ.pop("MISTTY_ADVISOR_URL", None)
        self.addCleanup(self._restore)

    def _restore(self) -> None:
        for name, value in self._saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value

    def exported(self, **table: object) -> None:
        path = self.home / "mistty-hub" / "mistty-advisor" / "config-tables.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"advisor": table}), encoding="utf-8")

    def file_config(self, **values: object) -> None:
        root = self.home / "mistty-hub" / "mistty-advisor"
        root.mkdir(parents=True, exist_ok=True)
        (root / "config.json").write_text(json.dumps(values), encoding="utf-8")

    def test_the_table_supplies_the_url_model_and_timeout(self) -> None:
        self.exported(
            name="sydd",
            url="http://scorer.invalid/v1/chat/completions",
            model="ephesus",
            timeout=120.0,
        )

        config = scorer.load_config()

        self.assertEqual(
            scorer.scorer_url(config), ("http://scorer.invalid/v1/chat/completions", "")
        )
        self.assertEqual(config["model"], "ephesus")
        self.assertEqual(config["timeout_s"], 120.0)

    def test_the_table_beats_the_plugin_config_file(self) -> None:
        self.file_config(url="http://file.invalid/v1", model="from-file", timeout_s=5)
        self.exported(url="http://table.invalid/v1", model="from-table")

        config = scorer.load_config()

        self.assertEqual(config["url"], "http://table.invalid/v1")
        self.assertEqual(config["model"], "from-table")
        self.assertEqual(config["timeout_s"], 5)

    def test_no_table_keeps_the_plugin_config_file(self) -> None:
        self.file_config(url="http://file.invalid/v1", model="from-file")

        config = scorer.load_config()

        self.assertEqual(config["url"], "http://file.invalid/v1")
        self.assertEqual(config["model"], "from-file")

    def test_a_value_of_no_expected_type_is_ignored(self) -> None:
        self.file_config(url="http://file.invalid/v1", timeout_s=5)
        self.exported(url=42, model=["ephesus"], timeout="soon")

        config = scorer.load_config()

        self.assertEqual(config["url"], "http://file.invalid/v1")
        self.assertEqual(config["timeout_s"], 5)
        self.assertNotIn("model", config)


class HookURL(unittest.TestCase):
    """The hook's own gate: an exported url starts the scorer with no env var."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)

    def exported(self, **table: object) -> None:
        path = self.home / "mistty-hub" / "mistty-advisor" / "config-tables.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"advisor": table}), encoding="utf-8")

    def test_the_table_url_runs_the_scorer(self) -> None:
        server, bodies = make_server()
        self.addCleanup(server.shutdown)
        self.exported(url=f"http://127.0.0.1:{server.server_port}/v1/chat/completions")

        result = run_hook(post_tool_event(), hook_env(self.home, None))

        self.assertEqual(result.stderr, "")
        lines = wait_for_lines(scores_file(self.home, SESSION))
        self.assertEqual([line["kind"] for line in lines], ["advisor-score"])
        self.assertEqual(len(bodies), 1)

    def test_the_env_url_beats_the_table(self) -> None:
        server, bodies = make_server()
        self.addCleanup(server.shutdown)
        self.exported(url=f"http://127.0.0.1:{server.server_port}/v1/chat/completions")

        run_hook(post_tool_event(), hook_env(self.home, closed_port_url()))

        lines = wait_for_lines(scores_file(self.home, SESSION))
        self.assertEqual([line["kind"] for line in lines], ["advisor-miss"])
        self.assertEqual(bodies, [])

    def test_no_table_and_no_env_stays_off(self) -> None:
        result = run_hook(post_tool_event(), hook_env(self.home, None))

        self.assertIn("staying off", result.stderr)
        self.assertFalse(scores_file(self.home, SESSION).exists())
