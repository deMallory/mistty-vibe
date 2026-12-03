"""Run every shared decisions fixture through the real hook, server and CLI.

Fixtures live in the plugin's own fixtures/ folder so the TypeScript twin runs
the same inputs: <area>/*.json holds {target, input, stage?, env?, expect}, where
target is hook, server or cli. Placeholders /vibe-home and /repo stand for the
per-test temp VIBE_HOME and repo and are substituted before the run, as is
@TODAY@ (the current UTC date) in staged and expected contents. A stage value
starting with @state/ reads fixtures/state/<rest>.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-decisions/tests
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
FIXTURES = PLUGIN / "fixtures"
TARGETS = {
    "hook": PLUGIN / "hooks" / "decisions_turn.py",
    "server": PLUGIN / "mcp" / "server.py",
    "cli": PLUGIN / "bin" / "decisions.py",
}


def today() -> str:
    return datetime.now(UTC).date().isoformat()


def substitute(value: str, home: Path, repo: Path) -> str:
    return (
        value
        .replace("/vibe-home", str(home))
        .replace("/repo", str(repo))
        .replace("@TODAY@", today())
    )


def substitute_deep(value: object, home: Path, repo: Path) -> object:
    if isinstance(value, str):
        return substitute(value, home, repo)
    if isinstance(value, list):
        return [substitute_deep(item, home, repo) for item in value]
    if isinstance(value, dict):
        return {
            substitute_deep(key, home, repo): substitute_deep(item, home, repo)
            for key, item in value.items()
        }
    return value


class DecisionsFixtures(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        root = Path(self._dir.name)
        self.home = root / "vibe-home"
        self.repo = root / "repo"
        (self.repo / ".git").mkdir(parents=True)
        self._env = os.environ.get("VIBE_HOME")
        os.environ["VIBE_HOME"] = str(self.home)

    def tearDown(self) -> None:
        if self._env is None:
            os.environ.pop("VIBE_HOME", None)
        else:
            os.environ["VIBE_HOME"] = self._env
        self._dir.cleanup()

    def stage(self, fixture: dict) -> None:
        for relpath, value in (fixture.get("stage") or {}).items():
            if isinstance(value, str) and value.startswith("@state/"):
                value = (FIXTURES / "state" / value[len("@state/") :]).read_text(
                    encoding="utf-8"
                )
            target = self.home / substitute(str(relpath), self.home, self.repo)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(
                substitute(str(value), self.home, self.repo), encoding="utf-8"
            )
        for relpath, mtime in (fixture.get("stage_mtime") or {}).items():
            target = self.home / substitute(str(relpath), self.home, self.repo)
            os.utime(target, (mtime, mtime))

    def run_fixture(self, path: Path) -> None:
        fixture = json.loads(path.read_text(encoding="utf-8"))
        self.stage(fixture)
        target = TARGETS[fixture["target"]]
        env = {**os.environ, "VIBE_HOME": str(self.home), "TZ": "UTC"}
        for key, value in (fixture.get("env") or {}).items():
            env[key] = substitute(str(value), self.home, self.repo)
        kind = fixture["target"]
        if kind == "cli":
            argv = [substitute(str(a), self.home, self.repo) for a in fixture["input"]]
            done = subprocess.run(
                [sys.executable, str(target), *argv],
                capture_output=True,
                text=True,
                env=env,
                cwd=self.repo,
                check=False,
            )
        else:
            if "stdin" in fixture:
                stdin = substitute(fixture["stdin"], self.home, self.repo)
            elif kind == "server":
                stdin = "".join(
                    json.dumps({
                        "jsonrpc": "2.0",
                        **substitute_deep(r, self.home, self.repo),
                    })
                    + "\n"
                    for r in fixture["input"]
                )
            else:
                stdin = json.dumps(
                    substitute_deep(fixture["input"], self.home, self.repo)
                )
            done = subprocess.run(
                [sys.executable, str(target)],
                input=stdin,
                capture_output=True,
                text=True,
                env=env,
                cwd=self.repo,
                check=False,
            )
        expect = fixture["expect"]
        self.assertEqual(
            expect["exit_code"], done.returncode, f"{path.name}: stderr: {done.stderr}"
        )
        if kind == "hook":
            reply = json.loads(done.stdout) if done.stdout.strip() else None
            self.assertEqual(expect.get("reply"), reply, path.name)
        elif kind == "server":
            replies = [
                json.loads(line) for line in done.stdout.splitlines() if line.strip()
            ]
            self.assertEqual(expect.get("replies"), replies, path.name)
        else:
            self.assertEqual(
                substitute(expect.get("stdout", ""), self.home, self.repo),
                done.stdout,
                path.name,
            )
            if "stderr" in expect:
                self.assertEqual(
                    substitute(expect["stderr"], self.home, self.repo),
                    done.stderr,
                    path.name,
                )
        for relpath, content in (expect.get("files") or {}).items():
            if isinstance(content, str) and content.startswith("@state/"):
                content = (FIXTURES / "state" / content[len("@state/") :]).read_text(
                    encoding="utf-8"
                )
            actual = self.home / substitute(str(relpath), self.home, self.repo)
            self.assertTrue(actual.is_file(), f"{path.name}: {relpath} missing")
            self.assertEqual(
                substitute(str(content), self.home, self.repo),
                actual.read_text(encoding="utf-8"),
                f"{path.name}: {relpath}",
            )
        for relpath in expect.get("absent") or []:
            self.assertFalse(
                (self.home / substitute(str(relpath), self.home, self.repo)).exists(),
                f"{path.name}: {relpath} should not exist",
            )


def _make_test(path: Path) -> Callable[[DecisionsFixtures], None]:
    def test(self: DecisionsFixtures) -> None:
        self.run_fixture(path)

    test.__name__ = f"test_{path.parent.name}_{path.stem}"
    test.__doc__ = f"decisions fixture {path.parent.name}/{path.name}"
    return test


for _area in sorted(
    p.name for p in FIXTURES.iterdir() if p.is_dir() and p.name != "state"
):
    for _fixture in sorted((FIXTURES / _area).glob("*.json")):
        setattr(
            DecisionsFixtures, f"test_{_area}_{_fixture.stem}", _make_test(_fixture)
        )


if __name__ == "__main__":
    unittest.main()
