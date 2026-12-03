"""Run every tmux fixture through the real hook, one subprocess each.

Fixtures live in the plugin's own fixtures/ folder: each *.json holds
{event, env, expect} plus optional raw_stdin, prior_state and stub_exit. env
carries TMUX/TMUX_PANE, expect.calls holds the argv lists the stub tmux
recorded. The placeholder /pane stands for the pane id. The stub tmux on PATH
records argv to $TMUX_STUB_LOG; no real server is ever contacted.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-tmux/tests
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
HOOK = PLUGIN / "hooks" / "tmux_state.py"
FIXTURES = PLUGIN / "fixtures"
STUB = FIXTURES / "stub"
sys.path.insert(0, str(PLUGIN / "hooks"))

import tmux_state  # noqa: E402

PANE = "%7"
RECORD_SEP = b"\036"
ARG_SEP = b"\037"


def recorded_calls(log: Path) -> list[list[str]]:
    """The argv lists the stub tmux recorded, in call order."""
    if not log.exists():
        return []
    raw = log.read_bytes()
    calls = []
    for record in raw.split(RECORD_SEP):
        if not record:
            continue
        calls.append([part.decode("utf-8") for part in record.split(ARG_SEP) if part])
    return calls


class TmuxFixtures(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        self.root = Path(self._dir.name)
        self.home = self.root / "vibe-home"
        self.log = self.root / "tmux-calls.bin"
        # An executable copy of the stub, staged in the temp dir: the repo
        # checkout stays untouched and no real tmux is ever on the PATH.
        self.bin = self.root / "bin"
        self.bin.mkdir()
        stub = self.bin / "tmux"
        stub.write_bytes((STUB / "tmux").read_bytes())
        stub.chmod(0o755)
        self._env = dict(os.environ)
        os.environ["VIBE_HOME"] = str(self.home)

    def tearDown(self) -> None:
        os.environ.clear()
        os.environ.update(self._env)
        self._dir.cleanup()

    def run_fixture(self, path: Path) -> None:
        fixture = json.loads(path.read_text(encoding="utf-8").replace("/pane", PANE))
        env = {k: v for k, v in os.environ.items() if k not in {"TMUX", "TMUX_PANE"}}
        env["PATH"] = str(self.bin) + os.pathsep + env.get("PATH", "")
        env["TMUX_STUB_LOG"] = str(self.log)
        env["VIBE_HOME"] = str(self.home)
        env.update(fixture.get("env", {}))
        if "stub_exit" in fixture:
            env["TMUX_STUB_EXIT"] = str(fixture["stub_exit"])
        prior = fixture.get("prior_state")
        if prior is not None:
            state_path = tmux_state.state_file(PANE)
            state_path.parent.mkdir(parents=True, exist_ok=True)
            state_path.write_text(json.dumps(prior), encoding="utf-8")
        stdin = fixture.get("raw_stdin")
        if stdin is None:
            stdin = json.dumps(fixture.get("event", {}))
        done = subprocess.run(
            [sys.executable, str(HOOK)],
            input=stdin,
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )
        expect = fixture["expect"]
        self.assertEqual(expect["exit_code"], done.returncode, path.name)
        self.assertEqual(expect.get("stdout", ""), done.stdout, path.name)
        self.assertEqual(expect["calls"], recorded_calls(self.log), path.name)


def _make_test(path: Path) -> Callable[[TmuxFixtures], None]:
    def test(self: TmuxFixtures) -> None:
        self.run_fixture(path)

    test.__name__ = f"test_{path.stem}"
    test.__doc__ = f"tmux fixture {path.name}"
    return test


for _fixture in sorted(FIXTURES.glob("*.json")):
    setattr(TmuxFixtures, f"test_{_fixture.stem}", _make_test(_fixture))


if __name__ == "__main__":
    unittest.main()
