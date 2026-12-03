"""Run every sandbox fixture through the real hooks and library.

Fixtures live in the plugin's own fixtures/ folder. hook/*.json runs the named
hook in a subprocess; lib/*.json
calls the library in-process with PATH and VIBE_HOME pointed at the scratch
folders. Placeholders /repo, /vibe-home and /fake-bin stand for the per-test
temp repo, VIBE_HOME and fake bin folder and are substituted before the run.
The fake bin holds only what the fixture's "bin" lists (a "git" entry is a
symlink to the real git, so git runs only inside the runner's temp folder),
which makes which binary exists deterministic. "expect_files" checks files
the plugin wrote under VIBE_HOME byte-for-byte. "contains"/"absent" assert
exact string members of the result.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-sandbox/tests
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, is_dataclass
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
HOOKS = PLUGIN / "hooks"
FIXTURES = PLUGIN / "fixtures"
SHARED = PLUGIN / "_shared"
TMP = PLUGIN.parents[3] / "tmp"
sys.path.insert(0, str(HOOKS))
sys.path.insert(0, str(SHARED))

import sandbox  # noqa: E402

WRAP = HOOKS / "wrap.py"
HINT = HOOKS / "hint.py"

GIT_ENV_KEYS = ("PATH", "VIBE_HOME", "GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM")


def substitute(value: object, old: str, new: str) -> object:
    if isinstance(value, str):
        return value.replace(old, new)
    if isinstance(value, list):
        return [substitute(item, old, new) for item in value]
    if isinstance(value, dict):
        return {key: substitute(item, old, new) for key, item in value.items()}
    return value


def unsub(value: object, root: Path, home: Path, repo: Path, fakebin: Path) -> object:
    """Placeholders to the real temp paths, deep in a decoded JSON value."""
    for old, new in (
        ("/vibe-home", str(home)),
        ("/repo", str(repo)),
        ("/fake-bin", str(fakebin)),
    ):
        value = substitute(value, old, new)
    return value


def sub(value: object, home: Path, repo: Path, fakebin: Path) -> object:
    """Real temp paths back to placeholders, deep in a decoded JSON value."""
    for old, new in (
        (str(home), "/vibe-home"),
        (str(repo), "/repo"),
        (str(fakebin), "/fake-bin"),
    ):
        value = substitute(value, old, new)
    return value


def to_jsonable(value: object) -> object:
    if is_dataclass(value) and not isinstance(value, type):
        return {key: to_jsonable(item) for key, item in asdict(value).items()}
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (list, tuple)):
        return [to_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {key: to_jsonable(item) for key, item in value.items()}
    return value


def strings_of(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [s for item in value for s in strings_of(item)]
    if isinstance(value, dict):
        return [s for item in value.values() for s in strings_of(item)]
    return []


def git(cwd: Path, *args: str) -> None:
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@t",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@t",
    }
    subprocess.run(
        ["git", "-C", str(cwd), *args],
        check=True,
        capture_output=True,
        env=env,
        timeout=15,
    )


class Scratch:
    """A temp home, repo and fake bin; git only ever runs inside the repo."""

    def __init__(self, bin_names: list[str] | None = None) -> None:
        TMP.mkdir(exist_ok=True)
        self.root = Path(tempfile.mkdtemp(dir=TMP)).resolve()
        self.home = self.root / "vibe-home"
        self.repo = self.root / "repo"
        self.bin = self.root / "bin"
        for folder in (self.home, self.repo, self.bin):
            folder.mkdir(parents=True)
        for name in bin_names or []:
            target = self.bin / name
            if name == "git":
                os.symlink(shutil.which("git"), target)
            else:
                target.write_text("#!/bin/sh\nexit 0\n")
                target.chmod(0o755)

    def write_config(self, text: str) -> None:
        folder = self.home / "mistty-hub" / "sandbox"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "config.toml").write_text(text, encoding="utf-8")

    def seed_linked_repo(self) -> None:
        primary = self.repo / "primary"
        primary.mkdir()
        git(primary, "init", "-q", "-b", "main")
        (primary / "a.txt").write_text("a\n")
        git(primary, "add", "a.txt")
        git(primary, "commit", "-q", "-m", "init")
        git(
            primary,
            "worktree",
            "add",
            "-q",
            "-b",
            "me/linked",
            str(self.repo / "linked"),
        )
        git(primary, "worktree", "add", "-q", "-b", "other", str(self.repo / "other"))
        sandbox.git_worktree_root.cache_clear()

    def hook_env(self) -> dict[str, str]:
        return {
            **os.environ,
            "PATH": str(self.bin),
            "VIBE_HOME": str(self.home),
            "PYTHONPATH": str(SHARED),
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
        }

    def run_hook(self, hook: Path, event: object) -> dict[str, object]:
        text = json.dumps(unsub(event, self.root, self.home, self.repo, self.bin))
        done = subprocess.run(
            [sys.executable, str(hook)],
            input=text,
            capture_output=True,
            text=True,
            env=self.hook_env(),
            check=False,
        )
        reply = json.loads(done.stdout) if done.stdout.strip() else None
        return {
            "exit_code": done.returncode,
            "reply": sub(reply, self.home, self.repo, self.bin),
        }

    def call(self, name: str, args: dict) -> object:
        saved = {key: os.environ.get(key) for key in GIT_ENV_KEYS}
        os.environ["PATH"] = str(self.bin)
        os.environ["VIBE_HOME"] = str(self.home)
        os.environ["GIT_CONFIG_GLOBAL"] = os.devnull
        os.environ["GIT_CONFIG_NOSYSTEM"] = "1"
        try:
            args = unsub(args, self.root, self.home, self.repo, self.bin)
            if name == "load_config":
                out = sandbox.load_config()
            elif name == "decide":
                out = sandbox.decide(args["cwd"], sandbox.load_config())
            elif name == "policy_then_profile":
                policy = sandbox.policy_for_paths(
                    args["paths"], network=args.get("network", sandbox.ALLOW)
                )
                out = sandbox.seatbelt_profile(policy)
            elif name == "policy_then_bwrap":
                policy = sandbox.policy_for_paths(
                    args["paths"], network=args.get("network", sandbox.ALLOW)
                )
                out = sandbox.bwrap_argv(
                    args["argv"], cwd=Path(args["cwd"]), policy=policy
                )
            elif name == "wrap_command":
                raw = args["policy"]
                policy = sandbox.Policy(
                    raw["enabled"], raw["network"], tuple(raw["writable"])
                )
                out = sandbox.wrap_command(
                    args["command"],
                    cwd=Path(args["cwd"]),
                    policy=policy,
                    platform=args.get("platform", sys.platform),
                )
            elif name == "denial":
                out = sandbox.denial(args["text"])
            elif name == "is_wrapped":
                out = sandbox.is_wrapped(args["command"])
            elif name == "expand_write_roots":
                out = sandbox.expand_write_roots(args["paths"])
            elif name == "git_linked_worktree_paths":
                out = sandbox.git_linked_worktree_paths(
                    args["cwd"], per_file=args.get("per_file")
                )
            elif name == "write_profile":
                out = sandbox.write_profile(args["text"])
            else:
                raise ValueError(name)
            return sub(to_jsonable(out), self.home, self.repo, self.bin)
        finally:
            for key, value in saved.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value

    def dispose(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)


class SandboxFixtures(unittest.TestCase):
    def run_hook_fixture(self, path: Path) -> None:
        fixture = json.loads(path.read_text(encoding="utf-8"))
        scratch = Scratch()
        self.addCleanup(scratch.dispose)
        if fixture.get("config") is not None:
            scratch.write_config(fixture["config"])
        hook = WRAP if fixture["hook"] == "wrap" else HINT
        expect = scratch.run_hook(hook, fixture["event"])
        expected = sub(fixture["expect"], scratch.home, scratch.repo, scratch.bin)
        self.assertEqual(expected["exit_code"], expect["exit_code"], path.name)
        self.assertEqual(expected["reply"], expect["reply"], path.name)

    def run_lib_fixture(self, path: Path) -> None:
        fixture = json.loads(path.read_text(encoding="utf-8"))
        if (
            any("/nowhere" in s for s in strings_of(fixture))
            and Path("/nowhere").exists()
        ):
            self.fail(f"{path.name}: /nowhere must not exist on this machine")
        scratch = Scratch(fixture.get("bin"))
        self.addCleanup(scratch.dispose)
        if fixture.get("config") is not None:
            scratch.write_config(fixture["config"])
        if fixture.get("git_repo") == "linked":
            scratch.seed_linked_repo()
        result = scratch.call(fixture["call"], fixture["args"])
        expect = sub(fixture["expect"], scratch.home, scratch.repo, scratch.bin)
        if "result" in expect:
            self.assertEqual(expect["result"], result, path.name)
        found = strings_of(result)
        for item in expect.get("contains", []):
            self.assertIn(item, found, path.name)
        for item in expect.get("absent", []):
            self.assertNotIn(item, found, path.name)
        for rel, text in fixture.get("expect_files", {}).items():
            target = scratch.home / sub(rel, scratch.home, scratch.repo, scratch.bin)
            self.assertTrue(target.is_file(), f"{path.name}: {rel}")
            self.assertEqual(
                sub(text, scratch.home, scratch.repo, scratch.bin),
                target.read_text(encoding="utf-8"),
                path.name,
            )


def _make_test(runner: str, path: Path) -> Callable[[SandboxFixtures], None]:
    def test(self: SandboxFixtures) -> None:
        getattr(self, runner)(path)

    test.__name__ = f"test_{path.stem}"
    test.__doc__ = f"{runner} {path.name}"
    return test


for _path in sorted((FIXTURES / "hook").glob("*.json")):
    setattr(
        SandboxFixtures,
        f"test_hook_{_path.stem}",
        _make_test("run_hook_fixture", _path),
    )

for _path in sorted((FIXTURES / "lib").glob("*.json")):
    setattr(
        SandboxFixtures, f"test_lib_{_path.stem}", _make_test("run_lib_fixture", _path)
    )


if __name__ == "__main__":
    unittest.main()
