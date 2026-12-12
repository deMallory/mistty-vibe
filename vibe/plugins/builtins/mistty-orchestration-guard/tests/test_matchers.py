"""Rows for lib/matchers.py. Stdlib only.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-orchestration-guard/tests
"""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_shared"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import matchers  # noqa: E402

CWD = "/work/project"


class PaneIndex(unittest.TestCase):
    def test_send_keys_to_a_pane_index_fires(self) -> None:
        self.assertTrue(matchers.pane_index_target("tmux send-keys -t %34 'ls'"))
        self.assertTrue(matchers.pane_index_target('tmux send-keys -t "%12" x'))
        self.assertTrue(matchers.pane_index_target("tmux send-keys --target=%7 x"))
        self.assertTrue(matchers.pane_index_target("tmux send-keys -t%9 x"))
        self.assertTrue(matchers.pane_index_target("tmux paste-buffer -t %3"))
        self.assertTrue(matchers.pane_index_target("tmux -L lab send-prefix -t %5"))

    def test_read_only_subcommands_and_titles_do_not_fire(self) -> None:
        self.assertFalse(matchers.pane_index_target("tmux capture-pane -t %34 -p"))
        self.assertFalse(matchers.pane_index_target("tmux list-panes -t %34"))
        self.assertFalse(matchers.pane_index_target("tmux display-message -t %34 hi"))
        self.assertFalse(
            matchers.pane_index_target("tmux send-keys -t worker-title 'ls'")
        )
        self.assertFalse(matchers.pane_index_target("tmux send-keys -t 0.1 'ls'"))

    def test_prose_and_other_commands_do_not_fire(self) -> None:
        self.assertFalse(matchers.pane_index_target('git commit -m "fix pane %34"'))
        self.assertFalse(matchers.pane_index_target("echo pane %34 is gone"))
        self.assertFalse(matchers.pane_index_target(""))
        self.assertFalse(matchers.pane_index_target(None))
        self.assertFalse(matchers.pane_index_target("tmux"))

    def test_send_to_session_target(self) -> None:
        self.assertTrue(matchers.send_target_is_pane_index({"session_id": "%12"}))
        self.assertFalse(matchers.send_target_is_pane_index({"session_id": "w-7"}))
        self.assertFalse(matchers.send_target_is_pane_index({}))


class OsTmp(unittest.TestCase):
    def test_file_paths(self) -> None:
        self.assertTrue(matchers.file_write_hits_os_tmp({"path": "/tmp/a"}, CWD))
        self.assertTrue(
            matchers.file_write_hits_os_tmp({"path": "/private/tmp/b"}, CWD)
        )
        self.assertTrue(matchers.file_write_hits_os_tmp({"path": "/tmp"}, CWD))
        self.assertTrue(matchers.file_write_hits_os_tmp({"path": "~/../../tmp/x"}, CWD))
        self.assertFalse(matchers.file_write_hits_os_tmp({"path": "./tmp/f"}, CWD))
        self.assertFalse(matchers.file_write_hits_os_tmp({"path": "src/app.py"}, CWD))

    def test_shell_writes(self) -> None:
        self.assertTrue(matchers.shell_writes_to_os_tmp("echo x > /tmp/x", CWD))
        self.assertTrue(
            matchers.shell_writes_to_os_tmp("echo x >> /private/tmp/x", CWD)
        )
        self.assertTrue(matchers.shell_writes_to_os_tmp("cmd 2>/tmp/err.log", CWD))
        self.assertTrue(matchers.shell_writes_to_os_tmp("cmd >/tmp/x", CWD))
        self.assertTrue(matchers.shell_writes_to_os_tmp("tee /tmp/out.log", CWD))
        self.assertTrue(matchers.shell_writes_to_os_tmp("cp a.txt /tmp/", CWD))
        self.assertTrue(matchers.shell_writes_to_os_tmp("mv a /private/tmp/b", CWD))
        self.assertTrue(matchers.shell_writes_to_os_tmp("rsync -a src/ /tmp/dst/", CWD))
        self.assertTrue(matchers.shell_writes_to_os_tmp("mkdir /tmp/scratch", CWD))
        self.assertTrue(matchers.shell_writes_to_os_tmp("mktemp", CWD))
        self.assertTrue(matchers.shell_writes_to_os_tmp("mktemp /tmp/XXXX", CWD))

    def test_shell_reads_and_worktree_writes_pass(self) -> None:
        self.assertFalse(matchers.shell_writes_to_os_tmp("cat /tmp/x", CWD))
        self.assertFalse(matchers.shell_writes_to_os_tmp("mktemp -p ./tmp", CWD))
        self.assertFalse(matchers.shell_writes_to_os_tmp("mktemp --tmpdir=./tmp", CWD))
        self.assertFalse(matchers.shell_writes_to_os_tmp("mkdir -p tmp/scratch", CWD))
        self.assertFalse(matchers.shell_writes_to_os_tmp("cp /tmp/a ./out", CWD))
        self.assertFalse(
            matchers.shell_writes_to_os_tmp('git commit -m "see /tmp/x"', CWD)
        )


class Secrets(unittest.TestCase):
    def test_secrets_file_commands(self) -> None:
        self.assertTrue(
            matchers.references_secrets_file("cat ~/.secrets.zsh", "~/.secrets.zsh")
        )
        self.assertTrue(
            matchers.references_secrets_file("source ~/.secrets.zsh", "~/.secrets.zsh")
        )
        self.assertTrue(
            matchers.references_secrets_file(". ~/.secrets.zsh", "~/.secrets.zsh")
        )
        self.assertTrue(
            matchers.references_secrets_file(
                "grep KEY ~/.secrets.zsh", "~/.secrets.zsh"
            )
        )
        self.assertFalse(
            matchers.references_secrets_file("cat ~/.bashrc", "~/.secrets.zsh")
        )
        self.assertFalse(matchers.references_secrets_file("ls", "~/.secrets.zsh"))

    def test_file_reads(self) -> None:
        self.assertTrue(
            matchers.file_read_hits_secrets_file(
                {"path": "~/.secrets.zsh"}, CWD, "~/.secrets.zsh"
            )
        )
        self.assertFalse(
            matchers.file_read_hits_secrets_file(
                {"path": "src/app.py"}, CWD, "~/.secrets.zsh"
            )
        )

    def test_token_kinds(self) -> None:
        prefixes = list(matchers.TOKEN_PREFIXES)
        fake_sk = "sk-" + "a1B2c3D4e5F6g7H8i9J0"
        fake_ghp = "ghp_" + "a1B2c3D4e5F6g7H8i9J0"
        fake_pat = "github_pat_" + "a1B2c3D4e5F6g7H8i9J0k1"
        fake_mstrl = "mstrl_" + "a1B2c3D4e5F6g7H8i9J0"
        fake_tvly = "tvly-" + "a1B2c3D4e5F6g7H8i9J0"
        for token in (fake_sk, fake_ghp, fake_pat, fake_mstrl, fake_tvly):
            kind = matchers.secret_token_kind("token=" + token, prefixes, 16)
            self.assertIsNotNone(kind)
            self.assertNotIn(token, kind or "")
        self.assertIsNone(matchers.secret_token_kind("sk- short", prefixes, 16))
        self.assertIsNone(matchers.secret_token_kind("no token here", prefixes, 16))
        self.assertIsNone(matchers.secret_token_kind(None, prefixes, 16))
        found = matchers.scan_tool_input_for_token(
            {"content": "key " + fake_sk}, prefixes, 16
        )
        self.assertEqual(found, "sk-")


class Models(unittest.TestCase):
    def test_banned_names(self) -> None:
        banned = ["glm", "ollama", "lmstudio", "local"]
        for name in (
            "glm-4-plus",
            "GLM-4",
            "ollama/qwen3",
            "lmstudio/local-model",
            "local",
        ):
            self.assertTrue(matchers.banned_model_name(name, banned), name)
        self.assertFalse(matchers.banned_model_name("deepseek-v4-1-flash-1017", banned))
        self.assertFalse(matchers.banned_model_name("mistral-large-4", banned))
        self.assertFalse(matchers.banned_model_name(None, banned))

    def test_network_markers_and_gh(self) -> None:
        patterns = ["curl: (000)", "ENOTFOUND", "Could not resolve"]
        self.assertTrue(
            matchers.text_has_network_error("curl: (000) Failed to connect", patterns)
        )
        self.assertTrue(
            matchers.text_has_network_error(
                "resolve: ENOTFOUND api.github.com", patterns
            )
        )
        self.assertFalse(matchers.text_has_network_error("curl: (7) refused", patterns))
        self.assertTrue(matchers.command_runs_gh("gh pr list"))
        self.assertFalse(matchers.command_runs_gh("git status"))


if __name__ == "__main__":
    unittest.main()
