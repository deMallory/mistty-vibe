"""Rows for the sandbox library and its two hooks, ported from the 2.x fork's tests.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-sandbox/tests
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(PLUGIN / "hooks"))

import sandbox  # noqa: E402

ON_MACOS = sys.platform == "darwin" and shutil.which("sandbox-exec") is not None
GIT_ENV = {
    **os.environ,
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@t",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@t",
}


def git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(cwd), *args],
        check=True,
        capture_output=True,
        env=GIT_ENV,
        timeout=15,
    )


class Temp(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        self.root = Path(self._dir.name).resolve()
        self.home = self.root / "vibe-home"
        self._env = os.environ.get("VIBE_HOME")
        os.environ["VIBE_HOME"] = str(self.home)

    def tearDown(self) -> None:
        if self._env is None:
            os.environ.pop("VIBE_HOME", None)
        else:
            os.environ["VIBE_HOME"] = self._env
        self._dir.cleanup()


class Library(Temp):
    def test_a_disabled_policy_leaves_the_command_unwrapped(self) -> None:
        policy = sandbox.decide(
            self.root, sandbox.Config(enabled=False, network=sandbox.DENY)
        )
        wrap = sandbox.wrap_command("echo hi", cwd=self.root, policy=policy)
        self.assertEqual(wrap, sandbox.Wrap("echo hi", None, False))

    def test_a_missing_or_damaged_config_keeps_the_wrap_off(self) -> None:
        self.assertFalse(sandbox.load_config().enabled)
        path = self.home / "mistty-hub" / "sandbox" / "config.toml"
        path.parent.mkdir(parents=True)
        path.write_text("enabled = [")
        self.assertFalse(sandbox.load_config().enabled)
        path.write_text(
            'enabled = true\nnetwork = "deny"\nwritable_paths = ["~/x", 3]\n'
        )
        self.assertEqual(
            sandbox.load_config(), sandbox.Config(True, ("~/x",), sandbox.DENY)
        )

    def test_the_seatbelt_profile_names_the_write_root_and_the_network_policy(
        self,
    ) -> None:
        allowed = self.root / "work"
        profile = sandbox.seatbelt_profile(
            sandbox.policy_for_paths([str(allowed)], network=sandbox.DENY)
        )
        self.assertIn("(deny default)", profile)
        self.assertIn("(allow file-read*)", profile)
        self.assertIn(f'(subpath "{allowed}")', profile)
        self.assertIn("(deny network*)", profile)

    def test_bubblewrap_argv_unshares_the_network_when_denied(self) -> None:
        policy = sandbox.policy_for_paths([str(self.root)], network=sandbox.DENY)
        argv = sandbox.bwrap_argv(["/bin/echo", "hi"], cwd=self.root, policy=policy)
        self.assertEqual(argv[0], "bwrap")
        self.assertIn("--unshare-net", argv)
        self.assertIn("--bind", argv)
        self.assertIn("/bin/echo", argv)

    def test_an_allowed_network_is_not_unshared(self) -> None:
        policy = sandbox.policy_for_paths([str(self.root)], network=sandbox.ALLOW)
        self.assertNotIn(
            "--unshare-net",
            sandbox.bwrap_argv(["/bin/echo"], cwd=self.root, policy=policy),
        )
        self.assertIn("(allow network*)", sandbox.seatbelt_profile(policy))

    def test_other_platforms_run_unsandboxed_and_say_so(self) -> None:
        policy = sandbox.policy_for_paths([str(self.root)])
        for platform, notice in (
            ("win32", sandbox.WINDOWS_NOTICE),
            ("sunos5", sandbox.OTHER_PLATFORM),
        ):
            with self.subTest(platform=platform):
                wrap = sandbox.wrap_command(
                    "ls", cwd=self.root, policy=policy, platform=platform
                )
                self.assertEqual(wrap, sandbox.Wrap("ls", notice, False))

    def test_a_denied_write_names_the_path_the_model_sees(self) -> None:
        found = sandbox.denial("sandbox-exec: /tmp/secret: Operation not permitted")
        self.assertIsNotNone(found)
        assert found is not None
        self.assertEqual(found.path, "/tmp/secret")
        self.assertIn("sandbox denied write to /tmp/secret", found.message)

    def test_a_denied_host_names_the_host(self) -> None:
        found = sandbox.denial("curl: (6) Could not resolve host: example.test")
        self.assertIsNotNone(found)
        assert found is not None
        self.assertEqual(found.host, "example.test")

    def test_the_profile_is_written_once_per_policy(self) -> None:
        first = sandbox.write_profile("(version 1)")
        self.assertEqual(sandbox.write_profile("(version 1)"), first)
        self.assertEqual(first.read_text(), "(version 1)")
        self.assertEqual(len(list(first.parent.iterdir())), 1)

    @unittest.skipUnless(ON_MACOS, "sandbox-exec is not on this machine")
    def test_sandbox_exec_denies_a_write_outside_the_workdir(self) -> None:
        work = self.root / "work"
        work.mkdir()
        secret = self.root / "secret"
        policy = sandbox.policy_for_paths([str(work), str(self.home)])
        wrap = sandbox.wrap_command(
            f"echo no > {shlex.quote(str(secret))}", cwd=work, policy=policy
        )
        self.assertTrue(wrap.sandboxed)
        done = subprocess.run(
            ["/bin/sh", "-c", wrap.command],
            cwd=work,
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertNotEqual(done.returncode, 0)
        self.assertFalse(secret.exists())
        found = sandbox.denial(f"{done.stdout}\n{done.stderr}")
        self.assertIsNotNone(found)
        assert found is not None
        self.assertIn(secret.name, found.path or "")


@unittest.skipIf(shutil.which("git") is None, "git is not on this machine")
class LinkedWorktree(Temp):
    def setUp(self) -> None:
        super().setUp()
        self.primary = self.root / "primary"
        self.primary.mkdir()
        git(self.primary, "init", "-q", "-b", "main")
        (self.primary / "a.txt").write_text("a\n")
        git(self.primary, "add", "a.txt")
        git(self.primary, "commit", "-q", "-m", "init")
        self.linked = self.root / "linked"
        git(self.primary, "worktree", "add", "-q", "-b", "me/linked", str(self.linked))
        git(
            self.primary,
            "worktree",
            "add",
            "-q",
            "-b",
            "other",
            str(self.root / "other"),
        )
        self.common = self.primary / ".git"
        sandbox.git_worktree_root.cache_clear()

    def test_a_linked_worktree_may_write_its_git_dir_objects_and_branch(self) -> None:
        paths = set(sandbox.git_linked_worktree_paths(str(self.linked), per_file=True))
        heads = self.common / "refs" / "heads" / "me"
        self.assertEqual(
            paths,
            {
                str(self.common / "worktrees" / "linked"),
                str(self.common / "objects"),
                str(heads / "linked"),
                str(heads / "linked.lock"),
                str(self.common / "logs" / "refs" / "heads" / "me" / "linked"),
            },
        )

    def test_bubblewrap_gets_the_branch_parent_dirs(self) -> None:
        paths = set(sandbox.git_linked_worktree_paths(str(self.linked), per_file=False))
        self.assertIn(str(self.common / "refs" / "heads" / "me"), paths)
        self.assertIn(str(self.common / "logs" / "refs" / "heads" / "me"), paths)
        self.assertNotIn(str(self.common / "refs" / "heads"), paths)

    def test_the_primary_checkout_adds_nothing(self) -> None:
        self.assertEqual(sandbox.git_linked_worktree_paths(str(self.primary)), ())

    def test_the_policy_leaves_the_rest_of_the_shared_git_dir_read_only(self) -> None:
        writable = sandbox.decide(self.linked, sandbox.Config(enabled=True)).writable
        for denied in (
            self.common,
            self.common / "config",
            self.common / "hooks",
            self.common / "refs",
        ):
            self.assertNotIn(str(denied), writable)
        self.assertNotIn(str(self.common / "worktrees" / "other"), writable)

    def run_sandboxed(self, script: str) -> int:
        # Temp roots hold the test folder, so keep only the worktree's own paths.
        policy = sandbox.decide(self.linked, sandbox.Config(enabled=True))
        narrowed = sandbox.policy_for_paths(
            [
                p
                for p in policy.writable
                if not self.root.is_relative_to(os.path.realpath(p))
            ]
            + [str(self.linked), str(self.home)]
            + list(sandbox.git_linked_worktree_paths(str(self.linked)))
        )
        wrap = sandbox.wrap_command(script, cwd=self.linked, policy=narrowed)
        self.assertTrue(wrap.sandboxed)
        done = subprocess.run(
            ["/bin/sh", "-c", wrap.command],
            cwd=self.linked,
            capture_output=True,
            timeout=30,
            env=GIT_ENV,
        )
        return done.returncode

    @unittest.skipUnless(ON_MACOS, "sandbox-exec is not on this machine")
    def test_sandbox_exec_lets_a_linked_worktree_commit_and_denies_the_rest(
        self,
    ) -> None:
        (self.linked / "b.txt").write_text("b\n")
        self.assertEqual(self.run_sandboxed("git add b.txt && git commit -q -m b"), 0)
        log = subprocess.run(
            ["git", "-C", str(self.linked), "log", "-1", "--format=%s", "me/linked"],
            capture_output=True,
            text=True,
            check=True,
            env=GIT_ENV,
        )
        self.assertEqual(log.stdout.strip(), "b")
        for target in (
            self.common / "config",
            self.common / "hooks" / "pre-commit",
            self.common / "worktrees" / "other" / "index.lock",
            self.common / "refs" / "heads" / "main",
        ):
            with self.subTest(target=target.name):
                self.assertNotEqual(
                    self.run_sandboxed(f"echo x >> {shlex.quote(str(target))}"), 0
                )


class Hooks(Temp):
    def run_hook(self, name: str, event: dict[str, object]) -> dict[str, object] | None:
        done = subprocess.run(
            [sys.executable, str(PLUGIN / "hooks" / name)],
            input=json.dumps(event),
            capture_output=True,
            text=True,
            check=True,
        )
        return json.loads(done.stdout) if done.stdout.strip() else None

    def bash(self, command: str) -> dict[str, object]:
        return {
            "cwd": str(self.root),
            "tool_name": "file_system.bash",
            "tool_input": {"timeout": 120, "command": command},
        }

    def turn_on(self) -> None:
        path = self.home / "mistty-hub" / "sandbox" / "config.toml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("enabled = true\n")

    def test_the_wrap_is_silent_until_the_user_turns_it_on(self) -> None:
        self.assertIsNone(self.run_hook("wrap.py", self.bash("git status")))

    @unittest.skipUnless(ON_MACOS, "sandbox-exec is not on this machine")
    def test_the_wrap_rewrites_only_the_command_and_names_itself(self) -> None:
        self.turn_on()
        out = self.run_hook("wrap.py", self.bash("git status"))
        assert out is not None
        tool_input = out["hook_specific_output"]["tool_input"]  # type: ignore[index]
        self.assertEqual(tool_input["timeout"], 120)
        self.assertTrue(sandbox.is_wrapped(tool_input["command"]))
        self.assertEqual(shlex.split(tool_input["command"])[-1], "git status")
        self.assertEqual(out["system_message"], sandbox.SANDBOXED_NOTICE)
        rewrapped = self.run_hook("wrap.py", self.bash(tool_input["command"]))
        self.assertIsNone(rewrapped)

    def test_the_hint_names_the_path_and_the_config(self) -> None:
        event = {
            **self.bash("/usr/bin/sandbox-exec -f p.sb /bin/bash -c 'touch /etc/x'"),
            "tool_output": {
                "returncode": 1,
                "stdout": "",
                "stderr": "touch: /etc/x: Operation not permitted",
            },
        }
        out = self.run_hook("hint.py", event)
        assert out is not None
        text = out["hook_specific_output"]["additional_context"]  # type: ignore[index]
        self.assertIn("sandbox denied write to /etc/x", text)
        self.assertIn("writable_paths", text)

    def test_the_hint_ignores_unwrapped_and_successful_commands(self) -> None:
        stderr = "touch: /etc/x: Operation not permitted"
        unwrapped = {
            **self.bash("touch /etc/x"),
            "tool_output": {"returncode": 1, "stderr": stderr},
        }
        self.assertIsNone(self.run_hook("hint.py", unwrapped))
        ok = {
            **self.bash("sandbox-exec -f p.sb sh -c ls"),
            "tool_output": {"returncode": 0, "stderr": stderr},
        }
        self.assertIsNone(self.run_hook("hint.py", ok))


if __name__ == "__main__":
    unittest.main()
