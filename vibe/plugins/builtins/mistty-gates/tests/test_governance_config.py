"""Rows for the governance settings a person sets in config.toml.

`native_governance_enabled` arms the gates, and `governance_default_mode` is the
mode a folder with no state file runs in. An absent table keeps a folder
ungoverned, as it is without them.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-gates/tests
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

from edit_detect import read_call  # noqa: E402
import gates  # noqa: E402


class Governance(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        root = Path(self._dir.name)
        self.home = root / "vibe-home"
        self.repo = root / "repo"
        (self.repo / "src").mkdir(parents=True)
        self._env = os.environ.get("VIBE_HOME")
        os.environ["VIBE_HOME"] = str(self.home)

    def tearDown(self) -> None:
        if self._env is None:
            os.environ.pop("VIBE_HOME", None)
        else:
            os.environ["VIBE_HOME"] = self._env
        self._dir.cleanup()

    def exported(self, **values: Any) -> None:
        """What the app server writes for this plugin's declared configTables."""
        path = self.home / "mistty-hub" / "mistty-gates" / "config-tables.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(values), encoding="utf-8")

    def test_an_armed_governance_governs_a_folder_with_no_state(self) -> None:
        self.exported(native_governance_enabled=True, governance_default_mode="review")

        state = gates.load(self.repo)

        assert state is not None
        self.assertEqual(state.mode, gates.Mode.REVIEW)

    def test_the_configured_default_mode_refuses_an_edit(self) -> None:
        self.exported(native_governance_enabled=True, governance_default_mode="review")
        call = read_call({
            "cwd": str(self.repo),
            "tool_name": "file_system.write_file",
            "tool_input": {"file_path": str(self.repo / "src" / "app.py")},
        })
        assert call is not None

        refusal = gates.decide(gates.load(self.repo), call)

        assert refusal is not None
        self.assertIn("review", refusal)

    def test_governance_off_keeps_the_folder_ungoverned(self) -> None:
        self.exported(native_governance_enabled=False, governance_default_mode="dev")

        self.assertIsNone(gates.load(self.repo))

    def test_no_config_table_keeps_the_folder_ungoverned(self) -> None:
        self.assertIsNone(gates.load(self.repo))

    def test_an_armed_governance_without_a_mode_starts_in_work(self) -> None:
        self.exported(native_governance_enabled=True)

        state = gates.load(self.repo)

        assert state is not None
        self.assertEqual(state.mode, gates.Mode.WORK)

    def test_an_unknown_default_mode_fails_closed_to_review(self) -> None:
        self.exported(
            native_governance_enabled=True, governance_default_mode="nonsense"
        )

        state = gates.load(self.repo)

        assert state is not None
        self.assertEqual(state.mode, gates.Mode.REVIEW)

    def test_a_state_file_still_wins_over_the_default(self) -> None:
        self.exported(native_governance_enabled=True, governance_default_mode="review")
        gates.save(gates.State(project=str(gates.project_key(self.repo)), mode="dev"))

        state = gates.load(self.repo)

        assert state is not None
        self.assertEqual(state.mode, gates.Mode.DEV)
