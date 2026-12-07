"""Rows for `[memory] enabled`, the config.toml setting this plugin owns.

Recall adds the matching records as context while the setting is on, which is
what MISTTy 2.x did with `enabled` true and what the plugin does without the
table. `enabled = false` leaves the turn untouched.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-memory
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
HOOK = PLUGIN / "hooks" / "memory_recall.py"
SHARED = PLUGIN.parents[2] / "shared" / "python"
sys.path.insert(0, str(PLUGIN / "lib"))

import memory_store as ms  # noqa: E402

# 33 distinct words, the same statement the recall rows rank against.
LONG = (
    "run only the targeted tests for each change, never the whole suite, "
    "because a complete pass takes ten minutes on this machine and blocks "
    "every next step of the batch while nobody reads its output"
)


class RecallEnabled(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "home"
        self.repo = Path(self.tmp.name) / "repo"
        (self.repo / ".git").mkdir(parents=True)
        self.old_home = os.environ.get("VIBE_HOME")
        os.environ["VIBE_HOME"] = str(self.home)
        self.addCleanup(self.restore_home)
        ms.Store.for_scope("global", self.repo).put(
            ms.make_record(
                type_="rule", scope="global", subject="no-full-suite", statement=LONG
            )
        )

    def restore_home(self) -> None:
        if self.old_home is None:
            os.environ.pop("VIBE_HOME", None)
        else:
            os.environ["VIBE_HOME"] = self.old_home

    def exported(self, **table: object) -> None:
        path = self.home / "mistty-hub" / "mistty-memory" / "config-tables.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"memory": table}), encoding="utf-8")

    def hook(self, prompt: str) -> str:
        event = {
            "hook_event_name": "pre_agent",
            "session_id": "s1",
            "cwd": str(self.repo),
            "prompt": prompt,
        }
        result = subprocess.run(
            [sys.executable, str(HOOK)],
            input=json.dumps(event),
            capture_output=True,
            text=True,
            env={**os.environ, "VIBE_HOME": str(self.home), "PYTHONPATH": str(SHARED)},
            check=True,
        )
        return result.stdout

    def recalled(self, prompt: str) -> str:
        reply = json.loads(self.hook(prompt))
        return reply["hook_specific_output"]["additional_context"]

    def test_enabled_false_leaves_the_turn_untouched(self) -> None:
        self.exported(enabled=False)

        self.assertEqual(self.hook("Plan the batch for tomorrow"), "")

    def test_enabled_true_adds_the_matching_records(self) -> None:
        self.exported(enabled=True)

        self.assertIn(
            "run only the targeted tests", self.recalled("Plan the batch for tomorrow")
        )

    def test_no_table_adds_the_matching_records(self) -> None:
        self.assertIn(
            "run only the targeted tests", self.recalled("Plan the batch for tomorrow")
        )

    def test_a_value_that_is_no_boolean_keeps_recall_on(self) -> None:
        self.exported(enabled="false")

        self.assertIn(
            "run only the targeted tests", self.recalled("Plan the batch for tomorrow")
        )
