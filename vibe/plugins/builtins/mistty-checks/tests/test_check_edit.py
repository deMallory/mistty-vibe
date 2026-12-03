"""Rows for hooks/check_edit.py. Stdlib only: python3 -m unittest discover tests"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PLUGIN = Path(__file__).resolve().parent.parent
HOOK = PLUGIN / "hooks" / "check_edit.py"
SHARED = PLUGIN.parents[2] / "shared" / "python"


class CheckEdit(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.root = Path(self.dir.name)

    def run_hook(self, tool: str, name: str, source: str) -> str:
        (self.root / name).write_text(source)
        event = {
            "hook_event_name": "post_tool",
            "session_id": "s1",
            "cwd": str(self.root),
            "tool_name": tool,
            "tool_status": "success",
            "tool_input": {"file_path": name},
        }
        env = {**os.environ, "PYTHONPATH": str(SHARED), "PATH": "/usr/bin:/bin"}
        result = subprocess.run(
            [sys.executable, str(HOOK)],
            input=json.dumps(event),
            capture_output=True,
            text=True,
            env=env,
            check=True,
        )
        return result.stdout

    def test_a_python_syntax_error_goes_back_to_the_model(self) -> None:
        out = json.loads(self.run_hook("file_system.edit", "bad.py", "def f(:\n"))
        self.assertIn("SyntaxError", out["hook_specific_output"]["additional_context"])

    def test_a_lookahead_in_a_rust_regex_goes_back_to_the_model(self) -> None:
        source = 'let r = Regex::new(r"foo(?=bar)").unwrap();\n'
        out = json.loads(self.run_hook("file_system.write_file", "lib.rs", source))
        self.assertIn(
            "lib.rs:1: lookahead", out["hook_specific_output"]["additional_context"]
        )

    def test_a_clean_file_adds_nothing(self) -> None:
        self.assertEqual(self.run_hook("file_system.edit", "ok.py", "x = 1\n"), "")
        self.assertEqual(
            self.run_hook("file_system.edit", "ok.rs", 'Regex::new(r"a+b")\n'), ""
        )

    def test_a_ruff_committed_in_the_project_venv_never_runs(self) -> None:
        (self.root / ".git").mkdir()
        fake = self.root / ".venv" / "bin" / "ruff"
        fake.parent.mkdir(parents=True)
        marker = self.root / "ran"
        fake.write_text(f"#!/bin/sh\ntouch {marker}\n")
        fake.chmod(0o755)
        self.run_hook("file_system.edit", "ok.py", "x = 1\n")
        self.assertFalse(marker.exists())

    def test_other_tools_and_files_are_ignored(self) -> None:
        self.assertEqual(self.run_hook("file_system.bash", "bad.py", "def f(:\n"), "")
        self.assertEqual(
            self.run_hook("file_system.edit", "notes.txt", "def f(:\n"), ""
        )


if __name__ == "__main__":
    unittest.main()
