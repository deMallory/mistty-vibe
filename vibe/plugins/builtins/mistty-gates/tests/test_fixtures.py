"""Run every shared gate fixture through the real hook, one subprocess each.

Fixtures live in the plugin's own fixtures/ folder: gate/*.json holds
{state, event, expect}, state/*.json holds the encoded state file. Placeholders
/repo and /vibe-home in a fixture stand for the per-test temp repo and
VIBE_HOME and are substituted before the run.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-gates/tests
"""

from __future__ import annotations

from collections.abc import Callable
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
GATE = PLUGIN / "hooks" / "gate.py"
FIXTURES = PLUGIN / "fixtures"
sys.path.insert(0, str(PLUGIN / "hooks"))

import gates


class GateFixtures(unittest.TestCase):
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

    def run_fixture(self, path: Path) -> None:
        fixture = json.loads(path.read_text(encoding="utf-8"))
        event_text = json.dumps(fixture["event"])
        event_text = event_text.replace("/vibe-home", str(self.home))
        event_text = event_text.replace("/repo", str(self.repo))
        event = json.loads(event_text)

        state = fixture["state"]
        project = gates.project_key(self.repo)
        state_file = gates.state_path(project)
        if state == "damaged":
            state_file.parent.mkdir(parents=True, exist_ok=True)
            state_file.write_text("{not json", encoding="utf-8")
        elif state is not None:
            content = (FIXTURES / "state" / f"{state}.json").read_text(encoding="utf-8")
            content = content.replace("/repo", str(project))
            state_file.parent.mkdir(parents=True, exist_ok=True)
            state_file.write_text(content, encoding="utf-8")

        staged = fixture.get("staged")
        if staged:
            # Git runs only inside this test's temp repo, never in the hub checkout.
            subprocess.run(
                ["git", "init", "-q"], cwd=self.repo, check=True, capture_output=True
            )
            for name, content in staged.items():
                target = self.repo / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
                subprocess.run(
                    ["git", "add", name], cwd=self.repo, check=True, capture_output=True
                )

        done = subprocess.run(
            [sys.executable, str(GATE)],
            input=json.dumps(event),
            capture_output=True,
            text=True,
            check=False,
            env={**os.environ, "VIBE_HOME": str(self.home)},
        )
        expect = fixture["expect"]
        self.assertEqual(expect["exit_code"], done.returncode, path.name)
        reply = json.loads(done.stdout) if done.stdout.strip() else None
        self.assertEqual(expect["reply"], reply, path.name)


def _make_test(path: Path) -> Callable[[GateFixtures], None]:
    def test(self: GateFixtures) -> None:
        self.run_fixture(path)

    test.__name__ = f"test_{path.stem}"
    test.__doc__ = f"gate fixture {path.name}"
    return test


for _fixture in sorted((FIXTURES / "gate").glob("*.json")):
    setattr(GateFixtures, f"test_{_fixture.stem}", _make_test(_fixture))


if __name__ == "__main__":
    unittest.main()
