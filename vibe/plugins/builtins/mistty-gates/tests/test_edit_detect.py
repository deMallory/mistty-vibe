"""The 2.x gate's edit, secret and conflict-marker cases, run against _shared/edit_detect.py.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-gates/tests
"""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "_shared"))

from edit_detect import (
    ToolCall,
    commit_marker_refusal,
    is_mutation,
    read_call,
    touches_secret,
)

CWD = Path("/repo")


def call(tool: str, command: str | None = None, **extra: object) -> ToolCall:
    tool_input: dict[str, object] = dict(extra)
    if command is not None:
        tool_input["command"] = command
    found = read_call({"cwd": str(CWD), "tool_name": tool, "tool_input": tool_input})
    assert found is not None
    return found


def edits(command: str) -> bool:
    return is_mutation(call("file_system.bash", command))


WRITES_BEHIND_READERS = [
    "echo hi > src/app.py",
    "echo hi>>src/app.py",
    "echo hi >| src/app.py",
    "echo hi &> src/app.py",
    "echo hi >&src/app.py",
    "echo hi 1>src/app.py",
    "cat > src/app.py <<EOF\nx\nEOF",
    "echo $(rm -rf src)",
    "echo `rm -rf src`",
    "cat <(rm -rf src)",
    "find . -delete",
    "find . -exec rm {} +",
    "find . -execdir rm {} +",
    "find . -fprint out.txt",
    "git diff --output=src/app.py",
    "git log --out=src/app.py",
    "git show --output=src/app.py HEAD",
    "tree -o src/app.py",
    "rg --pre ./x foo",
    "rg --hostname-bin=./x foo",
    "GIT_EXTERNAL_DIFF=./x git diff",
    "./scripts/cat src/app.py",
    "git blame --textconv src/app.py",
    "git commit -m ship",
    "ls & rm -rf src",
    "(rm -rf src)",
    "if true; then rm x; fi",
    "echo 'unclosed",
]

WRITING_FILTERS = [
    "sed -i 's/old/new/' notes.md",
    "sed -i.bak 's/old/new/' notes.md",
    "sed --in-place 's/old/new/' notes.md",
    "sed --in-place=.bak 's/old/new/' notes.md",
    "sed -ni 's/a/b/' notes.md",
    "sort -o sorted.txt names.txt",
    "sort --output=sorted.txt names.txt",
    "sort -o/tmp/sorted.txt names.txt",
    "sort -T /tmp names.txt -o out.txt",
    "sort --compress-program=gzip names.txt",
    "uniq in out",
    "uniq -f 1 in out",
    "uniq --skip-fields=1 in out",
]

READS = [
    "ls",
    "ls 2>&1",
    "ls >/dev/null",
    "git diff | head -20",
    "git show HEAD --stat",
    "rg '>' src",
    "find . -name '*.py'",
    "tree -L 2",
    "sort names.txt",
    "sort -u -n scores.txt",
    "sed -n '2,$p' chapter.md",
    "sed 's/old/new/' notes.md",
    "sed -n 's/a/b/i' notes.md",
    "sed -e 's/a/b/i' notes.md",
    "sed -f rewrite.sed notes.md",
    "cat data.txt | tr a-z A-Z",
    "cat package.json | jq .name",
    "rg TODO vibe | cut -d: -f1 | sort | uniq -c",
    "grep -o x f | sort | uniq -c",
    "sed 's/a/b/' f | tr -s ' '",
    "ls # a comment",
]


class ShellEdits(unittest.TestCase):
    def test_writes_behind_read_only_programs_are_edits(self) -> None:
        for command in WRITES_BEHIND_READERS:
            with self.subTest(command=command):
                self.assertTrue(edits(command))

    def test_writing_variants_of_filters_are_edits(self) -> None:
        for command in WRITING_FILTERS:
            with self.subTest(command=command):
                self.assertTrue(edits(command))

    def test_read_only_shell_is_not_an_edit(self) -> None:
        for command in READS:
            with self.subTest(command=command):
                self.assertFalse(edits(command))


class ToolEdits(unittest.TestCase):
    def test_file_writers_and_process_input_are_edits(self) -> None:
        for tool in ("file_system.write_file", "file_system.edit", "process.write"):
            with self.subTest(tool=tool):
                self.assertTrue(is_mutation(call(tool, file_path="src/app.py")))

    def test_reads_and_unknown_tools_are_not_edits(self) -> None:
        for tool in ("file_system.read_file", "agents.spawn", "some_mcp.tool"):
            with self.subTest(tool=tool):
                self.assertFalse(is_mutation(call(tool, file_path="src/app.py")))

    def test_process_start_reads_its_command(self) -> None:
        self.assertFalse(is_mutation(call("process.start", "ls")))
        self.assertTrue(is_mutation(call("process.start", "rm -rf src")))

    def test_an_env_override_makes_any_command_an_edit(self) -> None:
        self.assertTrue(is_mutation(call("process.start", "git diff", env={"X": "1"})))
        self.assertFalse(is_mutation(call("process.start", "git status", env={})))

    def test_a_shell_without_a_command_is_an_edit(self) -> None:
        self.assertTrue(is_mutation(call("file_system.bash")))


class Secrets(unittest.TestCase):
    def test_secret_paths_and_commands(self) -> None:
        self.assertTrue(touches_secret(call("file_system.read_file", file_path=".env")))
        self.assertTrue(touches_secret(call("file_system.read_file", path="k/id_rsa")))
        self.assertFalse(
            touches_secret(call("file_system.read_file", file_path=".env.example"))
        )
        self.assertTrue(touches_secret(call("file_system.bash", "cat .env")))
        self.assertTrue(touches_secret(call("file_system.bash", "cat certs/a.pem")))
        self.assertFalse(touches_secret(call("file_system.bash", "ls")))

    def test_an_env_override_does_not_hide_a_secret(self) -> None:
        found = call("process.start", "cat .env", env={"LANG": "C"})
        self.assertTrue(touches_secret(found))


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


class Repositories(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        self.root = Path(self._dir.name)
        for directory in (
            "work/.git",
            "work/src",
            "work/vendor/lib/.git",
            "scratch/repo/.git",
        ):
            (self.root / directory).mkdir(parents=True)

    def tearDown(self) -> None:
        self._dir.cleanup()

    def shell(self, command: str, shell_cwd: str | None = None) -> bool:
        tool_input: dict[str, object] = {"command": command}
        if shell_cwd is not None:
            tool_input["cwd"] = shell_cwd
        found = read_call({
            "cwd": str(self.root / "work"),
            "tool_name": "process.start",
            "tool_input": tool_input,
        })
        assert found is not None
        return is_mutation(found)

    def test_git_after_cd_into_another_repository_is_an_edit(self) -> None:
        for target in ("scratch/repo", "work/vendor/lib"):
            with self.subTest(target=target):
                self.assertTrue(self.shell(f"cd {self.root / target} && git status"))

    def test_git_with_a_cwd_in_another_repository_is_an_edit(self) -> None:
        self.assertTrue(self.shell("git status", str(self.root / "scratch" / "repo")))

    def test_git_after_a_cd_the_gate_cannot_follow_is_an_edit(self) -> None:
        self.assertTrue(self.shell("cd - && git status"))

    def test_git_in_the_session_repository_is_a_read(self) -> None:
        for command in (
            "git status",
            "git diff",
            "git log --oneline",
            "cd src && git status",
        ):
            with self.subTest(command=command):
                self.assertFalse(self.shell(command))

    def test_reads_elsewhere_stay_reads(self) -> None:
        self.assertFalse(self.shell(f"cd {self.root / 'scratch' / 'repo'} && ls"))


class ConflictMarkers(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        self.repo = Path(self._dir.name)
        _git(self.repo, "init", "-q")

    def tearDown(self) -> None:
        self._dir.cleanup()

    def refusal(self, command: str) -> str | None:
        found = read_call({
            "cwd": str(self.repo),
            "tool_name": "file_system.bash",
            "tool_input": {"command": command},
        })
        assert found is not None
        return commit_marker_refusal(found)

    def stage(self, name: str, text: str) -> None:
        (self.repo / name).write_text(text)
        _git(self.repo, "add", name)

    def test_a_staged_marker_refuses_the_commit_and_names_the_file(self) -> None:
        self.stage("a.py", "x = 1\n<<<<<<< HEAD\ny\n=======\nz\n>>>>>>> b\n")
        reason = self.refusal("git commit -m merge")
        self.assertIsNotNone(reason)
        self.assertIn("a.py", reason or "")

    def test_a_global_option_cannot_hide_the_commit(self) -> None:
        self.stage("a.py", "<<<<<<< HEAD\ny\n=======\nz\n>>>>>>> b\n")
        self.assertIsNotNone(self.refusal("git -C . commit -m merge"))

    def test_a_clean_commit_and_a_non_commit_pass(self) -> None:
        self.stage("a.py", "x = 1\n")
        self.assertIsNone(self.refusal("git commit -m ok"))
        self.stage("b.py", "<<<<<<< HEAD\ny\n=======\nz\n>>>>>>> b\n")
        self.assertIsNone(self.refusal("git status"))

    def test_outside_a_repository_the_scan_fails_open(self) -> None:
        with tempfile.TemporaryDirectory() as plain:
            found = read_call({
                "cwd": plain,
                "tool_name": "file_system.bash",
                "tool_input": {"command": "git commit -m x"},
            })
            assert found is not None
            self.assertIsNone(commit_marker_refusal(found))


if __name__ == "__main__":
    unittest.main()
