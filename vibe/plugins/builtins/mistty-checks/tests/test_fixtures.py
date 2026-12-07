"""Run every shared checks fixture through the real hooks, one subprocess each.

Fixtures live in the plugin's own fixtures/ folder. turn/*.json holds
{seed?, store?, steps, after?}: each step is a raw stdin text or an event, and
expects {exit_code, reply, record}, where record is the exact text of the
session's record file after the step (null when no file may exist). store
holds files written under the temp home before the first step (a session
journal, say), keyed by path from the home; a step's now pins the clock the
turn starts on, so a record holding a timestamp is asserted exactly.
edit/*.json holds {files, steps, after?}: files are written into the temp repo
(the /repo placeholder stands for it) and each step's event and reply carry the
same placeholder. The PATH given to the hooks holds only a python3 symlink to
this interpreter, so the compile check is deterministic and a project's own
.venv ruff never runs.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-checks/tests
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
HOOKS = PLUGIN / "hooks"
FIXTURES = PLUGIN / "fixtures"
sys.path.insert(0, str(HOOKS))

import turn_checks as tc

TURN_HOOK = HOOKS / "turn_checks.py"
EDIT_HOOK = HOOKS / "check_edit.py"


def substitute(value: object, old: str, new: str) -> object:
    """Replaces old with new in every string of a decoded JSON value."""
    if isinstance(value, str):
        return value.replace(old, new)
    if isinstance(value, list):
        return [substitute(item, old, new) for item in value]
    if isinstance(value, dict):
        return {key: substitute(item, old, new) for key, item in value.items()}
    return value


class Temp(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.root = Path(self._dir.name).resolve()
        self.home = self.root / "vibe-home"
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        os.symlink(sys.executable, self.bin / "python3")
        self._env = os.environ.get("VIBE_HOME")
        os.environ["VIBE_HOME"] = str(self.home)
        self.addCleanup(self._restore_env)

    def _restore_env(self) -> None:
        if self._env is None:
            os.environ.pop("VIBE_HOME", None)
        else:
            os.environ["VIBE_HOME"] = self._env

    def run_hook(
        self, hook: Path, text: str, now: int | None = None
    ) -> subprocess.CompletedProcess:
        env = {**os.environ, "VIBE_HOME": str(self.home), "PATH": str(self.bin)}
        if now is not None:
            env["MISTTY_CHECKS_NOW_MS"] = str(now)
        return subprocess.run(
            [sys.executable, str(hook)],
            input=text,
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )


class TurnFixtures(Temp):
    def run_fixture(self, path: Path) -> None:
        fixture = json.loads(path.read_text(encoding="utf-8"))
        folder = self.home / "mistty-hub" / "checks"
        folder.mkdir(parents=True)
        for name, spec in fixture.get("seed", {}).items():
            target = folder / name
            target.write_text(spec["text"], encoding="utf-8")
            if "mtime" in spec:
                os.utime(target, (spec["mtime"], spec["mtime"]))

        for name, content in fixture.get("store", {}).items():
            target = self.home / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")

        for step in fixture["steps"]:
            expect = step["expect"]
            if "raw" in step:
                text, event = step["raw"], None
            else:
                event = step["event"]
                text = json.dumps(event)
            done = self.run_hook(TURN_HOOK, text, step.get("now"))
            self.assertEqual(
                expect["exit_code"], done.returncode, f"{path.name}: {done.stderr}"
            )
            reply = json.loads(done.stdout) if done.stdout.strip() else None
            self.assertEqual(expect["reply"], reply, path.name)
            session = event.get("session_id") if event else None
            if session:
                record_file = tc.record_path(tc.SessionId(session))
                if expect["record"] is None:
                    self.assertFalse(record_file.exists(), path.name)
                else:
                    self.assertEqual(
                        expect["record"],
                        record_file.read_text(encoding="utf-8"),
                        path.name,
                    )

        after = fixture.get("after", {})
        for name in after.get("absent", []):
            self.assertFalse(
                (folder / name).exists(), f"{path.name}: {name} should be gone"
            )
        for name in after.get("present", []):
            self.assertTrue(
                (folder / name).exists(), f"{path.name}: {name} should remain"
            )


class EditFixtures(Temp):
    def run_fixture(self, path: Path) -> None:
        fixture = json.loads(path.read_text(encoding="utf-8"))
        for rel, content in fixture.get("files", {}).items():
            target = self.repo / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(
                content.replace("/repo", str(self.repo)), encoding="utf-8"
            )

        for step in fixture["steps"]:
            expect = step["expect"]
            text = json.dumps(step["event"]).replace("/repo", str(self.repo))
            done = self.run_hook(EDIT_HOOK, text)
            self.assertEqual(
                expect["exit_code"], done.returncode, f"{path.name}: {done.stderr}"
            )
            reply = json.loads(done.stdout) if done.stdout.strip() else None
            self.assertEqual(
                substitute(expect["reply"], "/repo", str(self.repo)), reply, path.name
            )

        for name in fixture.get("after", {}).get("absent", []):
            self.assertFalse(
                (self.repo / name).exists(), f"{path.name}: {name} should not exist"
            )


def _make_test(path: Path) -> Callable[[Temp], None]:
    def test(self: Temp) -> None:
        self.run_fixture(path)

    test.__name__ = f"test_{path.stem}"
    test.__doc__ = f"fixture {path.name}"
    return test


for _path in sorted((FIXTURES / "turn").glob("*.json")):
    setattr(TurnFixtures, f"test_{_path.stem}", _make_test(_path))

for _path in sorted((FIXTURES / "edit").glob("*.json")):
    setattr(EditFixtures, f"test_{_path.stem}", _make_test(_path))


if __name__ == "__main__":
    unittest.main()
