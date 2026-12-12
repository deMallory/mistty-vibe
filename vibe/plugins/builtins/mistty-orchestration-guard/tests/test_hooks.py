"""Rows for hooks/guard.py, hooks/claude_guard.py and bin/mistty-orchestration-guard.

Stdlib only.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-orchestration-guard/tests

Every case runs the hook as a
subprocess with MISTTY_GUARD_HOME and VIBE_HOME pointed at a temporary home,
exactly the way Vibe runs it, and feeds it a fixture event on stdin.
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

PLUGIN = Path(__file__).resolve().parent.parent
HOOK = PLUGIN / "hooks" / "guard.py"
CLAUDE_HOOK = PLUGIN / "hooks" / "claude_guard.py"
BIN = PLUGIN / "bin" / "mistty-orchestration-guard"
SHARED = PLUGIN.parents[2] / "shared" / "python"
FIXTURES = Path(__file__).resolve().parent / "fixtures"

sys.path.insert(0, str(PLUGIN / "_shared"))
sys.path.insert(0, str(PLUGIN / "lib"))

import rules as rules_mod  # noqa: E402

EVENTS = json.loads((FIXTURES / "events.json").read_text(encoding="utf-8"))

FAKE_SK = "sk-" + "a1B2c3D4e5F6g7H8i9J0"
FAKE_GHP = "ghp_" + "a1B2c3D4e5F6g7H8i9J0"
FAKE_PAT = "github_pat_" + "a1B2c3D4e5F6g7H8i9J0k1"
FAKE_MSTRL = "mstrl_" + "a1B2c3D4e5F6g7H8i9J0"
FAKE_TVLY = "tvly-" + "a1B2c3D4e5F6g7H8i9J0"


class HookCase(unittest.TestCase):
    """One temporary home per test; the store sits under it."""

    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.home = Path(self.dir.name)
        self.store = self.home / "guard-state"
        self.store.mkdir(parents=True, exist_ok=True)
        (self.store / "config.json").write_text(
            json.dumps({"enabled": True}), encoding="utf-8"
        )

    def env(self, **extra: str) -> dict[str, str]:
        env = {
            key: value
            for key, value in os.environ.items()
            if key
            not in {"PLUGIN_DATA", "VIBE_HOME", "MISTTY_GUARD_HOME", "MISTTY_ROLE"}
        }
        env["VIBE_HOME"] = str(self.home)
        env["MISTTY_GUARD_HOME"] = str(self.store)
        env["PYTHONPATH"] = str(SHARED)
        env.update(extra)
        return env

    def run_hook(
        self, event: dict[str, Any], **env_extra: str
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(HOOK)],
            input=json.dumps(event),
            capture_output=True,
            text=True,
            env=self.env(**env_extra),
            check=False,
        )

    def run_claude(self, event: dict[str, Any]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(CLAUDE_HOOK)],
            input=json.dumps(event),
            capture_output=True,
            text=True,
            env=self.env(),
            check=False,
        )

    def run_bin(self, *argv: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(BIN), *argv],
            capture_output=True,
            text=True,
            env=self.env(),
            check=False,
        )

    def audit_lines(self) -> list[dict[str, Any]]:
        path = self.store / "audit.jsonl"
        if not path.is_file():
            return []
        return [
            json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line
        ]

    def make_run_folder(self) -> Path:
        """A run folder whose handover.md is older than its STATUS.md."""
        run = self.home / "run-42"
        run.mkdir(parents=True)
        handover = run / "handover.md"
        status = run / "STATUS.md"
        handover.write_text("# handover\n", encoding="utf-8")
        status.write_text("# status\n", encoding="utf-8")
        old = 1_000_000_000
        os.utime(handover, (old, old))
        os.utime(status, (old + 100, old + 100))
        return run

    def test_the_builtin_is_inert_until_the_switch_is_on(self) -> None:
        (self.store / "config.json").unlink()
        quiet = self.run_hook(EVENTS["k1_tmux_send_keys"])
        self.assertEqual(quiet.returncode, 0)
        self.assertEqual(quiet.stdout, "")
        self.assertEqual(self.audit_lines(), [])
        (self.store / "config.json").write_text(
            json.dumps({"enabled": "yes"}), encoding="utf-8"
        )
        still_quiet = self.run_hook(EVENTS["k1_tmux_send_keys"])
        self.assertEqual(still_quiet.stdout, "")

    def test_the_switch_reads_only_a_real_true(self) -> None:
        import config as config_mod  # noqa: PLC0415

        self.assertFalse(config_mod.enabled(self.home / "missing"))
        self.assertFalse(config_mod.enabled(self._store_with({"enabled": False})))
        self.assertFalse(config_mod.enabled(self._store_with({"enabled": 1})))
        self.assertTrue(config_mod.enabled(self._store_with({"enabled": True})))

    def _store_with(self, payload: dict[str, object]) -> Path:
        store = self.home / f"cfg-{len(list(self.home.iterdir()))}"
        store.mkdir()
        (store / "config.json").write_text(json.dumps(payload), encoding="utf-8")
        return store

    # --- K1 ---------------------------------------------------------------

    def test_k1_denies_pane_index_steers_and_allows_reads_and_prose(self) -> None:
        denied = self.run_hook(EVENTS["k1_tmux_send_keys"])
        self.assertEqual(denied.returncode, 0)
        self.assertIn('"decision": "deny"', denied.stdout)
        self.assertIn("K1", denied.stdout)

        denied = self.run_hook(EVENTS["k1_send_to_session_pane"])
        self.assertIn('"decision": "deny"', denied.stdout)

        for key in ("k1_capture_pane", "k1_commit_message", "k1_send_to_session_title"):
            allowed = self.run_hook(EVENTS[key])
            self.assertEqual(allowed.stdout, "", key)
            self.assertEqual(allowed.returncode, 0, key)

    def test_k1_allows_a_doc_quoting_a_pane_index(self) -> None:
        event = {
            "hook_event_name": "pre_tool",
            "session_id": "lead-1",
            "cwd": "/work/project",
            "tool_name": "file_system.write_file",
            "tool_input": {"path": "docs/notes.md", "content": "pane %34 is gone"},
        }
        allowed = self.run_hook(event)
        self.assertEqual(allowed.stdout, "")

    # --- K2 ---------------------------------------------------------------

    def test_k2_denies_tmp_writes_and_allows_tmp_reads_and_worktree_tmp(self) -> None:
        for key in (
            "k2_write_tmp",
            "k2_edit_private_tmp",
            "k2_shell_redirect",
            "k2_mktemp",
        ):
            denied = self.run_hook(EVENTS[key])
            self.assertIn('"decision": "deny"', denied.stdout, key)
            self.assertIn("K2", denied.stdout, key)
        for key in ("k2_mktemp_pinned", "k2_read_tmp", "k2_write_worktree_tmp"):
            allowed = self.run_hook(EVENTS[key])
            self.assertEqual(allowed.stdout, "", key)

    # --- K3 ---------------------------------------------------------------

    def test_k3_denies_the_third_consecutive_nudge_and_counts_targets_separately(
        self,
    ) -> None:
        first = self.run_hook(EVENTS["k3_nudge"])
        second = self.run_hook(EVENTS["k3_nudge"])
        self.assertEqual(first.stdout, "")
        self.assertEqual(second.stdout, "")
        third = self.run_hook(EVENTS["k3_nudge"])
        self.assertIn('"decision": "deny"', third.stdout)
        self.assertIn("K3", third.stdout)

        other_target = json.loads(json.dumps(EVENTS["k3_nudge"]))
        other_target["tool_input"]["session_id"] = "w-8"
        allowed = self.run_hook(other_target)
        self.assertEqual(allowed.stdout, "")

        dispatch = self.run_hook(EVENTS["k3_dispatch"])
        self.assertEqual(dispatch.stdout, "")
        after_reset_1 = self.run_hook(EVENTS["k3_nudge"])
        after_reset_2 = self.run_hook(EVENTS["k3_nudge"])
        self.assertEqual(after_reset_1.stdout, "")
        self.assertEqual(after_reset_2.stdout, "")
        third_again = self.run_hook(EVENTS["k3_nudge"])
        self.assertIn('"decision": "deny"', third_again.stdout)

    # --- K9 ---------------------------------------------------------------

    def test_k9_denies_orchestrator_source_edits_and_allows_handover(self) -> None:
        via_env = self.run_hook(EVENTS["k9_source_edit"], MISTTY_ROLE="orchestrator")
        self.assertIn('"decision": "deny"', via_env.stdout)
        self.assertIn("K9", via_env.stdout)

        self.assertEqual(
            self.run_bin("role", "set", "lead-1", "orchestrator").returncode, 0
        )
        via_roles = self.run_hook(EVENTS["k9_source_edit"])
        self.assertIn('"decision": "deny"', via_roles.stdout)

        handover = json.loads(json.dumps(EVENTS["k9_handover"]))
        handover["cwd"] = str(self.home / "orchestration" / "run-42")
        (self.home / "orchestration" / "run-42").mkdir(parents=True)
        allowed = self.run_hook(handover)
        self.assertEqual(allowed.stdout, "")

    def test_k9_leaves_workers_and_untagged_sessions_alone(self) -> None:
        self.assertEqual(self.run_bin("role", "set", "lead-1", "worker").returncode, 0)
        worker = self.run_hook(EVENTS["k9_source_edit"])
        self.assertEqual(worker.stdout, "")
        self.run_bin("role", "unset", "lead-1")
        untagged = self.run_hook(EVENTS["k9_source_edit"])
        self.assertEqual(untagged.stdout, "")

    # --- secrets ----------------------------------------------------------

    def test_secrets_denies_reads_sources_and_tokens_without_echoing_them(self) -> None:
        for key in ("secrets_cat", "secrets_source", "secrets_read_file"):
            denied = self.run_hook(EVENTS[key])
            self.assertIn('"decision": "deny"', denied.stdout, key)

        for token in (FAKE_SK, FAKE_GHP, FAKE_PAT, FAKE_MSTRL, FAKE_TVLY):
            event = json.loads(json.dumps(EVENTS["secrets_token_write"]))
            event["tool_input"]["content"] = "key = " + token
            denied = self.run_hook(event)
            self.assertIn('"decision": "deny"', denied.stdout, token[:6])
            self.assertNotIn(token, denied.stdout)
            self.assertNotIn(token, denied.stderr)
            for line in self.audit_lines():
                self.assertNotIn(token, json.dumps(line))

    # --- K4, K6, K7 --------------------------------------------------------

    def test_k4_warns_on_a_stale_handover_and_stays_quiet_otherwise(self) -> None:
        run = self.make_run_folder()
        stale_send = json.loads(json.dumps(EVENTS["k4_stale_send"]))
        stale_send["cwd"] = str(run)
        warned = self.run_hook(stale_send)
        self.assertIn("STALE-HANDOVER", warned.stdout)
        self.assertIn("K4", warned.stdout)

        pre_agent = json.loads(json.dumps(EVENTS["pre_agent_stale"]))
        pre_agent["cwd"] = str(run)
        injected = self.run_hook(pre_agent)
        payload = json.loads(injected.stdout)
        self.assertIn(
            "STALE-HANDOVER", payload["hook_specific_output"]["additional_context"]
        )

        fresh = self.run_hook(EVENTS["pre_agent_fresh"])
        self.assertEqual(fresh.stdout, "")

    def test_k6_appends_the_git_fallback_after_a_network_dead_gh(self) -> None:
        warned = self.run_hook(EVENTS["k6_gh_network_failure"])
        payload = json.loads(warned.stdout)
        context = payload["hook_specific_output"]["additional_context"]
        self.assertIn("git fetch origin", context)
        self.assertIn("K6", context)
        ok = self.run_hook(EVENTS["k6_gh_success"])
        self.assertEqual(ok.stdout, "")

    def test_k7_warns_on_a_banned_model_and_stays_quiet_on_the_roster(self) -> None:
        warned = self.run_hook(EVENTS["k7_banned_model"])
        payload = json.loads(warned.stdout)
        self.assertIn("K7", payload["system_message"])
        ok = self.run_hook(EVENTS["k7_worker_model"])
        self.assertEqual(ok.stdout, "")

    # --- failure modes and audit ------------------------------------------

    def test_malformed_stdin_and_unknown_tools_allow_the_call(self) -> None:
        for raw in ("", "not json", "[1, 2]", "{}"):
            result = subprocess.run(
                [sys.executable, str(HOOK)],
                input=raw,
                capture_output=True,
                text=True,
                env=self.env(),
                check=False,
            )
            self.assertEqual(result.returncode, 0, raw)
            self.assertEqual(result.stdout, "", raw)
        allowed = self.run_hook(EVENTS["unknown_tool"])
        self.assertEqual(allowed.stdout, "")

    def test_a_missing_rules_file_allows_every_call(self) -> None:
        empty = rules_mod.load(self.home / "no-such-rules.json")
        self.assertEqual(empty.rules, ())

    def test_audit_lines_carry_the_required_fields_as_valid_json(self) -> None:
        self.run_hook(EVENTS["k1_tmux_send_keys"])
        self.run_hook(EVENTS["k7_banned_model"])
        lines = self.audit_lines()
        self.assertEqual(len(lines), 2)
        for line in lines:
            for key in (
                "ts",
                "harness",
                "session_id",
                "rule_id",
                "severity",
                "tool_name",
                "cwd",
            ):
                self.assertIn(key, line)
            self.assertEqual(line["harness"], "mistty")
        self.assertEqual(lines[0]["severity"], "deny")
        self.assertEqual(lines[0]["rule_id"], "K1")
        self.assertEqual(lines[1]["severity"], "warn")
        self.assertEqual(lines[1]["rule_id"], "K7")

    # --- CLI ---------------------------------------------------------------

    def test_the_cli_manages_roles_summarizes_the_audit_and_prints_rules(self) -> None:
        self.assertEqual(
            self.run_bin("role", "set", "lead-1", "orchestrator").returncode, 0
        )
        listing = self.run_bin("role", "list")
        self.assertIn("lead-1 orchestrator", listing.stdout)
        self.run_hook(EVENTS["k1_tmux_send_keys"])
        summary = self.run_bin("audit")
        self.assertIn("K1 mistty deny=1", summary.stdout)
        filtered = self.run_bin("audit", "--rule", "K2")
        self.assertIn("0 audit line(s)", filtered.stdout)
        printed = self.run_bin("rules")
        self.assertIn("K1 [deny]", printed.stdout)
        self.assertIn("K7 [warn]", printed.stdout)
        self.assertEqual(self.run_bin("role", "unset", "lead-1").returncode, 0)
        self.assertIn("no roles tagged", self.run_bin("role", "list").stdout)

    # --- Claude wrapper -----------------------------------------------------

    def test_claude_wrapper_denies_with_exit_2_and_allows_with_exit_0(self) -> None:
        denied = self.run_claude(EVENTS["claude_bash_send_keys"])
        self.assertEqual(denied.returncode, 2)
        self.assertIn("K1", denied.stderr)

        denied = self.run_claude(EVENTS["claude_write_tmp"])
        self.assertEqual(denied.returncode, 2)
        self.assertIn("K2", denied.stderr)

        allowed = self.run_claude(EVENTS["claude_edit_ok"])
        self.assertEqual(allowed.returncode, 0)
        self.assertEqual(allowed.stdout, "")

        malformed = subprocess.run(
            [sys.executable, str(CLAUDE_HOOK)],
            input="not json",
            capture_output=True,
            text=True,
            env=self.env(),
            check=False,
        )
        self.assertEqual(malformed.returncode, 0)

        lines = self.audit_lines()
        self.assertTrue(all(line["harness"] == "claude" for line in lines))
        self.assertEqual(len(lines), 2)


if __name__ == "__main__":
    unittest.main()
