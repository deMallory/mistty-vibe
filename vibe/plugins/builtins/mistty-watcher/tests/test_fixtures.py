"""Run every shared watcher fixture through the real hook, one subprocess per step.

Fixtures live in the plugin's own fixtures/ folder. Each *.json holds
{summary?, peers?, children?, history?, ledger?, config?, git?, env?,
state_text?, steps}. A step holds now_ms and an event; it expects the exit
code, the exact stdout, the exact state file text (null when no file may
exist), the incident lines the step left in the log and the argv lists the
phone stub saw. A peer is written as folder p<N>, a child as child-<N> with
its own `parentSessionId`. <repo> stands for the test repository, <head> for its
short sha, <head12> for the first twelve and <phone> for the stub.

The store's mtimes are pinned too, so the card's staleness stamp is an
assertion: the runner sets every store file to a fixed stamp.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-watcher/tests
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Any
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
HOOK = PLUGIN / "hooks" / "watcher.py"
sys.path.insert(0, str(PLUGIN / "lib"))

import incidents

FIXTURES = PLUGIN / "fixtures"
STORE_STAMP_NS = 1_796_000_000_000_000_000
GIT_ENV = {"GIT_AUTHOR_NAME": "fixture", "GIT_AUTHOR_EMAIL": "fixture@example.com"}


def git(*args: str, cwd: Path) -> str:
    done = subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
        env={**os.environ, **GIT_ENV},
    )
    return done.stdout.strip()


def substitute(value: Any, table: dict[str, str]) -> Any:
    """Replaces every placeholder in every string of a decoded JSON value."""
    if isinstance(value, str):
        for old, new in table.items():
            value = value.replace(old, new)
        return value
    if isinstance(value, list):
        return [substitute(item, table) for item in value]
    if isinstance(value, dict):
        return {key: substitute(item, table) for key, item in value.items()}
    return value


class WatcherFixtures(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.root = Path(self._dir.name)
        self.home = self.root / "vibe-home"
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.phone_log = self.root / "phone.jsonl"
        self.stub = self.write_stub()

    def write_stub(self) -> Path:
        """An argv-only phone stub: records what it was asked to send."""
        path = self.root / "phone-stub.py"
        path.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, sys\n"
            "with open(os.environ['PHONE_LOG'], 'a', encoding='utf-8') as log:\n"
            "    log.write(json.dumps(sys.argv[1:]) + chr(10))\n",
            encoding="utf-8",
        )
        path.chmod(0o755)
        return path

    def build_repo(self, spec: dict[str, Any]) -> str:
        branch = str(spec.get("branch") or "card-branch")
        git("init", "-b", branch, cwd=self.repo)
        files: dict[str, str] = spec.get("files") or {}
        for name, body in files.items():
            target = self.repo / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(body, encoding="utf-8")
        git("add", "-A", cwd=self.repo)
        git("commit", "-m", "fixture", cwd=self.repo)
        for name in spec.get("dirty") or []:
            target = self.repo / name
            target.write_text(target.read_text(encoding="utf-8") + "changed\n", "utf-8")
        for name in spec.get("untracked") or []:
            target = self.repo / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("new\n", encoding="utf-8")
        return git("rev-parse", "HEAD", cwd=self.repo)

    def write_session(self, fixture: dict[str, Any]) -> None:
        folder = self.home / "logs" / "session" / "unified" / "s1"
        folder.mkdir(parents=True)
        if "summary" in fixture:
            (folder / "listing-summary.json").write_text(
                json.dumps({"summary_version": 1, "entry": fixture["summary"]}),
                encoding="utf-8",
            )
        if "history" in fixture:
            chunk = folder / "history-index" / "0001.json"
            chunk.parent.mkdir()
            chunk.write_text(
                json.dumps({"history_index_version": 1, "entries": fixture["history"]}),
                encoding="utf-8",
            )
        for index, entry in enumerate(fixture.get("peers") or [], start=1):
            self.write_peer(f"p{index}", entry)
        for index, entry in enumerate(fixture.get("children") or [], start=1):
            self.write_peer(f"child-{index}", entry)

    def write_peer(self, name: str, entry: dict[str, Any]) -> None:
        """One sibling folder with its own listing summary."""
        peer = self.home / "logs" / "session" / "unified" / name
        peer.mkdir()
        (peer / "listing-summary.json").write_text(
            json.dumps({"summary_version": 1, "entry": entry}), encoding="utf-8"
        )

    def write_store(self, fixture: dict[str, Any]) -> None:
        store = self.home / "mistty-hub" / "mistty-watcher"
        store.mkdir(parents=True)
        if "config" in fixture:
            (store / "config.json").write_text(
                json.dumps(fixture["config"]), encoding="utf-8"
            )
        if "state_text" in fixture:
            path = store / "sessions" / "s1.json"
            path.parent.mkdir(parents=True)
            path.write_text(fixture["state_text"], encoding="utf-8")
        if "ledger" in fixture:
            path = self.home / "mistty-hub" / "mistty-ledger" / "sessions" / "s1.json"
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(fixture["ledger"]), encoding="utf-8")

    def pin_stamps(self) -> None:
        """One fixed mtime on every store file, so the card's stamp is an assertion."""
        files = sorted(path for path in self.home.rglob("*") if path.is_file())
        for index, path in enumerate(files):
            stamp = STORE_STAMP_NS + index * 1_000_000
            os.utime(path, ns=(stamp, stamp))

    def read_incidents(self) -> list[dict[str, Any]]:
        store = self.home / "mistty-hub" / "mistty-watcher"
        return incidents.read(store)

    def read_phone(self) -> list[list[str]]:
        if not self.phone_log.exists():
            return []
        text = self.phone_log.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in text]

    def run_fixture(self, path: Path) -> None:
        raw = path.read_text(encoding="utf-8").replace("<repo>", str(self.repo))
        fixture: dict[str, Any] = json.loads(raw)
        head = self.build_repo(fixture.get("git") or {})
        table = {"<head>": head[:7], "<head12>": head[:12], "<phone>": str(self.stub)}
        fixture = substitute(fixture, table)
        self.write_session(fixture)
        self.write_store(fixture)
        self.pin_stamps()
        state_file = (
            self.home / "mistty-hub" / "mistty-watcher" / "sessions" / "s1.json"
        )
        for number, step in enumerate(fixture["steps"], start=1):
            where = f"{path.name} step {number}"
            env = {
                key: value
                for key, value in os.environ.items()
                if key not in {"PLUGIN_DATA", "MISTTY_WATCHER_NOW_MS"}
            }
            env["VIBE_HOME"] = str(self.home)
            env["PHONE_LOG"] = str(self.phone_log)
            env.update(fixture.get("env") or {})
            env["MISTTY_WATCHER_NOW_MS"] = str(step["now_ms"])
            done = subprocess.run(
                [sys.executable, str(HOOK)],
                input=json.dumps(substitute(step["event"], table)),
                capture_output=True,
                text=True,
                env=env,
                check=False,
            )
            expect = step["expect"]
            self.assertEqual(
                expect["exit_code"], done.returncode, f"{where}: {done.stderr}"
            )
            self.assertEqual(substitute(expect["stdout"], table), done.stdout, where)
            state_text = (
                state_file.read_text(encoding="utf-8") if state_file.exists() else None
            )
            self.assertEqual(substitute(expect["state_text"], table), state_text, where)
            self.assertEqual(
                substitute(expect.get("incidents") or [], table),
                self.read_incidents(),
                where,
            )
            self.assertEqual(
                substitute(expect.get("phone") or [], table), self.read_phone(), where
            )


def _make_test(path: Path) -> Any:
    def test(self: WatcherFixtures) -> None:
        self.run_fixture(path)

    test.__name__ = f"test_{path.stem.replace('-', '_')}"
    test.__doc__ = f"watcher fixture {path.name}"
    return test


for _fixture in sorted(FIXTURES.glob("*.json")):
    setattr(
        WatcherFixtures, f"test_{_fixture.stem.replace('-', '_')}", _make_test(_fixture)
    )


if __name__ == "__main__":
    unittest.main()
