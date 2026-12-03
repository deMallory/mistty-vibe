"""Rows for _shared/store_root.py: one root for every surface of the plugin.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/<plugin>/tests
"""

from __future__ import annotations

import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "_shared"))

from store_root import store_root


class StoreRoot(unittest.TestCase):
    def setUp(self) -> None:
        self._saved = {
            name: os.environ.get(name) for name in ("VIBE_HOME", "PLUGIN_DATA")
        }
        for name in self._saved:
            os.environ.pop(name, None)
        self.addCleanup(self._restore)

    def _restore(self) -> None:
        for name, value in self._saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value

    def test_vibe_home_wins_over_plugin_data(self) -> None:
        """A hook's VIBE_HOME beats whatever PLUGIN_DATA would recover."""
        os.environ["VIBE_HOME"] = "/vibe-home"
        os.environ["PLUGIN_DATA"] = "/other-home/logs/data/s/p"
        self.assertEqual(store_root("gates"), Path("/vibe-home/mistty-hub/gates"))

    def test_plugin_data_recovers_the_home(self) -> None:
        """The session shape <home>/logs/session/plugins/data/<s>/<p> recovers <home>."""
        os.environ["PLUGIN_DATA"] = "/vibe-home/logs/session/plugins/data/s/p"
        self.assertEqual(store_root("checks"), Path("/vibe-home/mistty-hub/checks"))

    def test_plugin_data_fixture_shape_recovers_the_home(self) -> None:
        """The fixture shape <home>/logs/data/<s>/<p> recovers the same home."""
        os.environ["PLUGIN_DATA"] = "/vibe-home/logs/data/child-1/mistty-decisions"
        self.assertEqual(
            store_root("decisions"), Path("/vibe-home/mistty-hub/decisions")
        )

    def test_plugin_data_without_logs_ancestor_falls_back(self) -> None:
        """A PLUGIN_DATA whose shape is unknown falls through to ~/.vibe."""
        os.environ["PLUGIN_DATA"] = "/somewhere/else/data/s/p"
        self.assertEqual(
            store_root("decisions"), Path.home() / ".vibe" / "mistty-hub" / "decisions"
        )

    def test_neither_set_falls_back(self) -> None:
        """A terminal CLI with neither variable lands on the default home."""
        self.assertEqual(
            store_root("gates"), Path.home() / ".vibe" / "mistty-hub" / "gates"
        )


if __name__ == "__main__":
    unittest.main()
