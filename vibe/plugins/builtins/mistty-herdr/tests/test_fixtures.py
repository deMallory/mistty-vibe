"""Run every shared herdr fixture through the real hook, one subprocess each.

Fixtures live in the plugin's own fixtures/ folder: report/*.json holds
{event or input, env, state, expect}. The stub herdr binary records each argv
as one JSON line, env overrides the base herdr
environment (null unsets a variable), state names a state/*.json file to stage
as the pane's state file ("damaged" writes broken JSON), and <seq> stands for
the time-based seq in calls and in the state file text.

Run from the repo root:
uv run --no-sync pytest vibe/plugins/builtins/mistty-herdr/tests
"""

from __future__ import annotations

from collections.abc import Callable
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
FIXTURES = PLUGIN / "fixtures"
HOOK = PLUGIN / "hooks" / "herdr_report.py"
STUB = FIXTURES / "herdr-stub.mjs"
PANE_ID = "pane-1"

SEQ = re.compile(r'"seq": \d+')

sys.path.insert(0, str(PLUGIN / "hooks"))

import herdr_report  # noqa: E402


class HerrdFixtures(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        root = Path(self._dir.name)
        self.home = root / "vibe-home"
        self.log = root / "calls.jsonl"
        self._env_home = os.environ.get("VIBE_HOME")
        os.environ["VIBE_HOME"] = str(self.home)
        self.env = {
            **os.environ,
            "HERDR_ENV": "1",
            "HERDR_BIN_PATH": str(STUB),
            "HERDR_PANE_ID": PANE_ID,
            "HERDR_STUB_LOG": str(self.log),
        }

    def tearDown(self) -> None:
        if self._env_home is None:
            os.environ.pop("VIBE_HOME", None)
        else:
            os.environ["VIBE_HOME"] = self._env_home
        self._dir.cleanup()

    def run_fixture(self, path: Path) -> None:
        fixture = json.loads(path.read_text(encoding="utf-8"))
        raw = fixture.get("input")
        event_text = raw if isinstance(raw, str) else json.dumps(fixture["event"])
        env = dict(self.env)
        for key, value in fixture.get("env", {}).items():
            if value is None:
                env.pop(key, None)
            else:
                env[key] = value

        state = fixture.get("state")
        state_file = herdr_report.state_file(PANE_ID)
        if state == "damaged":
            state_file.parent.mkdir(parents=True, exist_ok=True)
            state_file.write_text("{not json", encoding="utf-8")
        elif state is not None:
            content = (FIXTURES / "state" / f"{state}.json").read_text(encoding="utf-8")
            state_file.parent.mkdir(parents=True, exist_ok=True)
            state_file.write_text(content, encoding="utf-8")

        done = subprocess.run(
            [sys.executable, str(HOOK)],
            input=event_text,
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )
        expect = fixture["expect"]
        self.assertEqual(expect["exit_code"], done.returncode, path.name)
        self.assertEqual(expect.get("stdout", ""), done.stdout, path.name)

        calls = []
        if self.log.exists():
            for line in self.log.read_text(encoding="utf-8").splitlines():
                argv = json.loads(line)
                if "--seq" in argv:
                    argv[argv.index("--seq") + 1] = "<seq>"
                calls.append(argv)
        self.assertEqual(expect["calls"], calls, path.name)

        state_text = None
        if state_file.exists():
            text = state_file.read_text(encoding="utf-8")
            # A saved state carries the time-based seq; an untouched file keeps its staged text.
            state_text = SEQ.sub('"seq": <seq>', text) if expect["calls"] else text
        self.assertEqual(expect["state_text"], state_text, path.name)


def _make_test(path: Path) -> Callable[[HerrdFixtures], None]:
    def test(self: HerrdFixtures) -> None:
        self.run_fixture(path)

    test.__name__ = f"test_{path.stem}"
    test.__doc__ = f"herdr fixture {path.name}"
    return test


for _fixture in sorted((FIXTURES / "report").glob("*.json")):
    setattr(HerrdFixtures, f"test_{_fixture.stem}", _make_test(_fixture))


if __name__ == "__main__":
    unittest.main()
