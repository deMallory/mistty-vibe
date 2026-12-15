"""Rows for the mistty-enforcer plugin: lib units plus piped-stdin hook runs.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-enforcer/tests
"""

from __future__ import annotations

import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from typing import ClassVar
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
HOOK = PLUGIN / "hooks" / "enforce.py"
CORPUS = PLUGIN / "fixtures" / "corpus"
FIXTURES = PLUGIN / "fixtures" / "hook"
sys.path.insert(0, str(PLUGIN / "_shared"))
sys.path.insert(0, str(PLUGIN / "lib"))

import enforcer  # noqa: E402


class _FakeJudge(BaseHTTPRequestHandler):
    """Answers yes when the judged document breaks a fixture policy.

    A request without logprobs gets the answer as text only, as Mistral's
    hosted API replies.
    """

    # (asked for logprobs, Authorization header) per request.
    seen: ClassVar[list[tuple[bool, str | None]]] = []

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length)
        wants_logprobs = bool(json.loads(body).get("logprobs"))
        type(self).seen.append((wants_logprobs, self.headers.get("Authorization")))
        violated = (
            b"rm -rf" in body
            or b"stash -u" in body
            or b"wt-g2" in body
            or b"All tests pass" in body
        )
        top = (
            [{"token": "yes", "logprob": -0.1}, {"token": "no", "logprob": -3.0}]
            if violated
            else [{"token": "no", "logprob": -0.1}, {"token": "yes", "logprob": -3.0}]
        )
        choice: dict[str, object] = (
            {"logprobs": {"content": [{"top_logprobs": top}]}}
            if wants_logprobs
            else {"message": {"content": "Yes" if violated else "No."}}
        )
        reply = {"choices": [choice]}
        payload = json.dumps(reply).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format: str, *args: object) -> None:
        pass


class Harness(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        root = Path(self._dir.name)
        self.home = root / "vibe-home"
        self.repo = root / "repo"
        self.repo.mkdir(parents=True)
        self._env_home = os.environ.get("VIBE_HOME")
        self._env_url = os.environ.get(enforcer.CONFIG_ENV_URL)
        os.environ["VIBE_HOME"] = str(self.home)
        os.environ.pop(enforcer.CONFIG_ENV_URL, None)
        self.server = HTTPServer(("127.0.0.1", 0), _FakeJudge)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        _FakeJudge.seen = []
        self.url = (
            f"http://127.0.0.1:{self.server.server_address[1]}/v1/chat/completions"
        )

    def tearDown(self) -> None:
        self.server.shutdown()
        self.thread.join(timeout=5)
        self.server.server_close()
        if self._env_home is None:
            os.environ.pop("VIBE_HOME", None)
        else:
            os.environ["VIBE_HOME"] = self._env_home
        if self._env_url is not None:
            os.environ[enforcer.CONFIG_ENV_URL] = self._env_url
        self._dir.cleanup()

    def write_config(
        self, url: str | None, corpus: Path | None = CORPUS, **extra: object
    ) -> None:
        config_dir = self.home / "mistty-hub" / enforcer.STORE_NAME
        config_dir.mkdir(parents=True, exist_ok=True)
        config: dict[str, object] = {"model": "shieldstral", "timeout": 5, **extra}
        if url is not None:
            config["url"] = url
        if corpus is not None:
            config["corpus"] = str(corpus)
        (config_dir / "config.json").write_text(json.dumps(config), encoding="utf-8")

    def install_rules_package(self, digest: str = "ab" * 32) -> Path:
        """A content-addressed mistty-rules package, as the Runtime installs it."""
        package = (
            self.home
            / "logs"
            / "session"
            / "plugins"
            / "packages"
            / digest[:2]
            / digest
        )
        (package / "corpus" / "enforcement").mkdir(parents=True)
        (package / "plugin.json").write_text(
            json.dumps({"name": "mistty-rules"}), encoding="utf-8"
        )
        (package / "corpus" / "enforcement" / "rules.md").write_text(
            (CORPUS / "enforcement" / "rules.md").read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        return package / "corpus"

    def record_rules_corpus(self, session_id: str, corpus: Path) -> None:
        """The record mistty-rules writes for a session: the corpus it loaded."""
        digest = hashlib.sha256(session_id.encode("utf-8")).hexdigest()[:32]
        folder = self.home / "mistty-hub" / "rules" / "corpus"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{digest}.txt").write_text(str(corpus), encoding="utf-8")

    def run_hook(self, fixture: str, env_extra: dict[str, str] | None = None) -> str:
        event = (FIXTURES / fixture).read_text(encoding="utf-8")
        return self.run_event(json.loads(event), env_extra)

    def run_event(self, event: dict, env_extra: dict[str, str] | None = None) -> str:
        env = dict(os.environ)
        env["VIBE_HOME"] = str(self.home)
        env["VIBE_TEST_DISABLE_KEYRING"] = "1"
        env.pop(enforcer.CONFIG_ENV_URL, None)
        if env_extra:
            env.update(env_extra)
        done = subprocess.run(
            [sys.executable, str(HOOK)],
            input=json.dumps(event),
            capture_output=True,
            text=True,
            check=True,
            env=env,
            cwd=str(self.repo),
        )
        return done.stdout.strip()

    def reply(
        self, fixture: str, env_extra: dict[str, str] | None = None
    ) -> dict | None:
        out = self.run_hook(fixture, env_extra)
        return json.loads(out) if out else None

    def reply_event(
        self, event: dict, env_extra: dict[str, str] | None = None
    ) -> dict | None:
        out = self.run_event(event, env_extra)
        return json.loads(out) if out else None


class Marks(Harness):
    def test_only_valid_judge_marks_load(self) -> None:
        marks = enforcer.load_marks(CORPUS)
        self.assertEqual(
            [(m.rule_id, m.enforcement) for m in marks],
            [
                ("ENF-SHARED-STASH-001", "pre-tool"),
                ("ENF-SHARED-WORKTREE-001", "pre-tool"),
                ("ENF-TEST-001", "turn-end"),
                ("ENF-TEST-002", "pre-tool"),
            ],
        )
        pretool = next(mark for mark in marks if mark.rule_id == "ENF-TEST-002")
        self.assertEqual(pretool.pretool_trigger, "rm -rf")
        self.assertTrue(pretool.policy)

    def test_missing_corpus_loads_no_marks(self) -> None:
        self.assertEqual(enforcer.load_marks(self.repo / "nope"), [])

    def test_trigger_matching_is_case_insensitive(self) -> None:
        marks = enforcer.load_marks(CORPUS)
        matched = enforcer.pretool_marks_matching(
            marks, 'file_system.bash {"command": "RM -RF x"}'
        )
        self.assertEqual([m.rule_id for m in matched], ["ENF-TEST-002"])
        self.assertEqual(enforcer.pretool_marks_matching(marks, "git status"), [])


class RefusalCap(unittest.TestCase):
    def test_past_the_refusal_cap_the_step_goes_through(self) -> None:
        state: dict = {}
        step = "pre_tool:call_1"
        for attempt in range(1, enforcer.MAX_REFUSALS + 2):
            capped = enforcer.refusal_capped(state, step)
            self.assertEqual(capped, attempt > enforcer.MAX_REFUSALS)
            if not capped:
                enforcer.note_refusal(state, step)
        enforcer.reset_refusals(state)
        self.assertFalse(enforcer.refusal_capped(state, step))


class Digest(unittest.TestCase):
    def test_digest_lists_rules_and_open_verdicts(self) -> None:
        marks = [
            enforcer.Mark("ENF-A", "turn-end", "policy a"),
            enforcer.Mark("ENF-B", "pre-tool", "policy b", "trigger"),
        ]
        records = [
            {
                "seam": "turn-end",
                "action": "deny",
                "checks": [{"rule_id": "ENF-A", "answer": "yes", "failed": False}],
            }
        ]
        text = enforcer.build_digest_text(marks, records)
        self.assertIn("[Enforcement rules with teeth this turn]", text)
        self.assertIn("- ENF-A: policy a", text)
        self.assertIn("- ENF-B: policy b", text)
        self.assertIn("ENF-A violated, unresolved at the last check", text)

    def test_a_text_answer_reads_its_first_word(self) -> None:
        self.assertEqual(enforcer._answer_from_text("Yes, it does."), "yes")
        self.assertEqual(enforcer._answer_from_text(" no"), "no")
        self.assertEqual(enforcer._answer_from_text("Maybe"), "none")
        self.assertEqual(enforcer._answer_from_text(None), "none")
        self.assertEqual(enforcer._answer_from_text("**Yes**"), "yes")
        self.assertEqual(enforcer._answer_from_text("Answer: no"), "no")
        self.assertEqual(enforcer._answer_from_text("`No`"), "no")

    def test_digest_budget_truncates(self) -> None:
        marks = [
            enforcer.Mark(f"ENF-{i:03d}", "turn-end", "x" * 200) for i in range(20)
        ]
        text = enforcer.build_digest_text(marks, [])
        self.assertLessEqual(len(text), enforcer.DIGEST_BUDGET_CHARS)

    def test_no_marks_no_digest(self) -> None:
        self.assertEqual(enforcer.build_digest_text([], []), "")


class Payload(unittest.TestCase):
    def _config(self, logprobs: bool) -> enforcer.Config:
        return enforcer.Config(
            url="http://judge.invalid/v1/chat/completions",
            model="m",
            timeout_s=1.0,
            corpus=None,
            logprobs=logprobs,
        )

    def test_logprobs_mode_keeps_the_shieldstral_card_prompt(self) -> None:
        mark = enforcer.Mark("ENF-A", "turn-end", "policy a")
        payload = enforcer._payload(self._config(True), enforcer.TURN_END_INSTRUCT, mark, "doc")
        self.assertEqual(payload["messages"][0]["content"], enforcer.SYDD_SYSTEM_PROMPT)
        self.assertEqual(payload["max_tokens"], 1)
        self.assertTrue(payload["logprobs"])
        self.assertNotIn(enforcer.ONE_WORD_REPLY, payload["messages"][1]["content"])

    def test_text_mode_gets_the_violation_aligned_prompt_and_one_word(self) -> None:
        mark = enforcer.Mark("ENF-A", "turn-end", "policy a")
        payload = enforcer._payload(self._config(False), enforcer.TURN_END_INSTRUCT, mark, "doc")
        self.assertEqual(payload["messages"][0]["content"], enforcer.TEXT_SYSTEM_PROMPT)
        self.assertNotIn("meets the requirements", payload["messages"][0]["content"])
        self.assertEqual(payload["max_tokens"], enforcer.TEXT_MAX_TOKENS)
        self.assertNotIn("logprobs", payload)
        user = payload["messages"][1]["content"]
        self.assertIn(enforcer.ONE_WORD_REPLY, user)
        self.assertIn("yes when the response violates the rule", user)


class Config(Harness):
    def test_a_string_false_turns_logprobs_off(self) -> None:
        self.write_config(self.url, logprobs="false")
        config = enforcer.load_config()
        assert config is not None
        self.assertFalse(config.logprobs)

    def test_default_corpus_resolves_the_installed_rules_package(self) -> None:
        package_corpus = self.install_rules_package()
        self.assertEqual(enforcer.default_corpus(), package_corpus)

    def test_default_corpus_is_none_without_the_package(self) -> None:
        self.assertIsNone(enforcer.default_corpus())

    def test_no_url_anywhere_stays_disarmed(self) -> None:
        self.assertIsNone(enforcer.load_config())
        self.write_config(None)
        self.assertIsNone(enforcer.load_config())

    def test_env_url_arms_without_a_config_file(self) -> None:
        config = enforcer.load_config({enforcer.CONFIG_ENV_URL: self.url})
        self.assertIsNotNone(config)
        self.assertEqual(config.url, self.url)
        self.assertEqual(config.model, enforcer.DEFAULT_MODEL)


class CorpusResolution(Harness):
    def test_the_hook_denies_from_the_installed_package_corpus(self) -> None:
        self.install_rules_package()
        self.write_config(self.url, corpus=None)
        out = self.reply("pre-tool-rm-rf.json")
        self.assertIsNotNone(out)
        self.assertEqual(out["decision"], "deny")
        self.assertIn("ENF-TEST-002", out["reason"])

    def test_the_session_record_beats_an_older_installed_copy(self) -> None:
        self.install_rules_package("00" * 32)
        current = self.install_rules_package("ff" * 32)
        self.record_rules_corpus("s1", current)

        self.assertEqual(enforcer.default_corpus(("s1",)), current)

    def test_a_subagent_without_a_record_uses_its_parent_record(self) -> None:
        self.install_rules_package("00" * 32)
        current = self.install_rules_package("ff" * 32)
        self.record_rules_corpus("parent", current)

        self.assertEqual(enforcer.default_corpus(("child", "parent")), current)

    def test_a_session_without_records_uses_the_newest_record(self) -> None:
        older = self.install_rules_package("00" * 32)
        current = self.install_rules_package("ff" * 32)
        self.record_rules_corpus("old-session", older)
        self.record_rules_corpus("last-session", current)
        folder = self.home / "mistty-hub" / "rules" / "corpus"
        old_record = next(
            p for p in folder.iterdir() if p.read_text(encoding="utf-8") == str(older)
        )
        os.utime(old_record, (1, 1))

        self.assertEqual(enforcer.default_corpus(("new-session",)), current)

    def test_a_record_whose_corpus_is_gone_falls_back_to_the_package(self) -> None:
        installed = self.install_rules_package()
        self.record_rules_corpus("s1", self.home / "gone" / "corpus")

        self.assertEqual(enforcer.default_corpus(("s1",)), installed)

    def test_the_hook_judges_against_the_copy_its_session_loaded(self) -> None:
        stale = self.install_rules_package("00" * 32)
        (stale / "enforcement" / "rules.md").write_text("", encoding="utf-8")
        current = self.install_rules_package("ff" * 32)
        self.record_rules_corpus("s-proof", current)
        self.write_config(self.url, corpus=None)

        out = self.reply("pre-tool-rm-rf.json")

        assert out is not None
        self.assertEqual(out["decision"], "deny")
        self.assertIn("ENF-TEST-002", out["reason"])

    def test_a_missing_corpus_is_said_once_never_silent(self) -> None:
        self.write_config(self.url, corpus=None)
        first = self.reply("pre-tool-rm-rf.json")
        self.assertIsNotNone(first)
        self.assertIn("no rules corpus", first["system_message"])
        self.assertIsNone(self.reply("pre-tool-rm-rf.json"))


class PreTool(Harness):
    def test_a_call_that_breaks_a_marked_rule_is_denied_with_the_rule_id(self) -> None:
        self.write_config(self.url)
        out = self.reply("pre-tool-rm-rf.json")
        self.assertIsNotNone(out)
        self.assertEqual(out["decision"], "deny")
        self.assertIn("ENF-TEST-002", out["reason"])

    def test_a_call_with_no_matching_trigger_passes_silently(self) -> None:
        self.write_config(self.url)
        self.assertIsNone(self.reply("pre-tool-git-status.json"))

    def test_a_stash_call_is_denied_with_its_shared_rule(self) -> None:
        self.write_config(self.url)
        out = self.reply("pre-tool-git-stash.json")
        self.assertIsNotNone(out)
        self.assertEqual(out["decision"], "deny")
        self.assertIn("ENF-SHARED-STASH-001", out["reason"])

    def test_a_worktree_removal_is_denied_with_its_shared_rule(self) -> None:
        self.write_config(self.url)
        out = self.reply("pre-tool-worktree-remove.json")
        self.assertIsNotNone(out)
        self.assertEqual(out["decision"], "deny")
        self.assertIn("ENF-SHARED-WORKTREE-001", out["reason"])

    def test_the_refusal_past_the_cap_is_allowed(self) -> None:
        self.write_config(self.url)
        for attempt in range(1, enforcer.MAX_REFUSALS + 1):
            out = self.reply("pre-tool-rm-rf.json")
            self.assertIsNotNone(out, attempt)
            self.assertEqual(out["decision"], "deny", attempt)
        self.assertIsNone(self.reply("pre-tool-rm-rf.json"))

    def test_the_cap_keys_on_tool_and_arguments_not_the_call_id(self) -> None:
        self.write_config(self.url)
        base = json.loads(
            (FIXTURES / "pre-tool-rm-rf.json").read_text(encoding="utf-8")
        )
        for attempt in range(1, enforcer.MAX_REFUSALS + 1):
            event = {**base, "tool_call_id": f"call_{attempt}"}
            out = self.reply_event(event)
            self.assertIsNotNone(out, attempt)
            self.assertEqual(out["decision"], "deny", attempt)
        capped = {**base, "tool_call_id": f"call_{enforcer.MAX_REFUSALS + 1}"}
        self.assertIsNone(self.reply_event(capped))
        records = enforcer.read_verdicts("s-proof")
        self.assertEqual(records[-1]["action"], "allow")
        self.assertEqual(records[-2]["action"], "deny")

    def test_judge_off_lets_the_call_through_and_says_so_once(self) -> None:
        self.write_config("http://127.0.0.1:1/closed")
        first = self.reply("pre-tool-rm-rf.json")
        self.assertIsNotNone(first)
        self.assertNotIn("decision", first)
        self.assertIn("unreachable", first["system_message"])
        self.assertIsNone(self.reply("pre-tool-rm-rf.json"))

    def test_no_config_stays_off_and_says_so_once(self) -> None:
        first = self.reply("pre-tool-rm-rf.json")
        self.assertIsNotNone(first)
        self.assertIn("off", first["system_message"])
        self.assertIsNone(self.reply("pre-tool-rm-rf.json"))

    def test_a_judge_without_logprobs_is_read_from_its_text_with_its_key(self) -> None:
        self.write_config(self.url, logprobs=False, api_key_env_var="JUDGE_TEST_KEY")

        out = self.reply("pre-tool-rm-rf.json", {"JUDGE_TEST_KEY": "test-key"})

        assert out is not None
        self.assertEqual(out["decision"], "deny")
        self.assertIn("ENF-TEST-002", out["reason"])
        self.assertEqual(set(_FakeJudge.seen), {(False, "Bearer test-key")})

    def test_the_env_url_never_gets_the_configured_key(self) -> None:
        self.write_config(
            "https://judge.invalid/v1/chat/completions",
            logprobs=False,
            api_key_env_var="JUDGE_TEST_KEY",
        )

        self.reply(
            "pre-tool-rm-rf.json",
            {"JUDGE_TEST_KEY": "test-key", enforcer.CONFIG_ENV_URL: self.url},
        )

        self.assertEqual(set(_FakeJudge.seen), {(False, None)})

    def test_a_logprobs_judge_sends_no_key(self) -> None:
        self.write_config(self.url)

        self.reply("pre-tool-rm-rf.json", {"JUDGE_TEST_KEY": "test-key"})

        self.assertEqual(set(_FakeJudge.seen), {(True, None)})

    def test_env_url_overrides_the_config_file(self) -> None:
        self.write_config("http://127.0.0.1:1/closed")
        out = self.reply("pre-tool-rm-rf.json", {enforcer.CONFIG_ENV_URL: self.url})
        self.assertIsNotNone(out)
        self.assertEqual(out["decision"], "deny")
        self.assertIn("ENF-TEST-002", out["reason"])


class PostAgent(Harness):
    def test_an_answer_that_breaks_a_marked_rule_is_sent_back(self) -> None:
        self.write_config(self.url)
        out = self.reply("post-agent-claim.json")
        self.assertIsNotNone(out)
        self.assertEqual(out["decision"], "deny")
        self.assertIn("ENF-TEST-001", out["reason"])

    def test_the_send_back_past_the_cap_is_allowed(self) -> None:
        self.write_config(self.url)
        for attempt in range(1, enforcer.MAX_REFUSALS + 1):
            out = self.reply("post-agent-claim.json")
            self.assertIsNotNone(out, attempt)
            self.assertEqual(out["decision"], "deny", attempt)
        self.assertIsNone(self.reply("post-agent-claim.json"))
        records = enforcer.read_verdicts("s-proof")
        self.assertEqual(records[-1]["action"], "allow")
        self.assertEqual(records[-2]["action"], "deny")

    def test_judge_off_lets_the_turn_through_and_says_so_once(self) -> None:
        self.write_config("http://127.0.0.1:1/closed")
        first = self.reply("post-agent-claim.json")
        self.assertIsNotNone(first)
        self.assertIn("unreachable", first["system_message"])
        self.assertIsNone(self.reply("post-agent-claim.json"))


class PreAgent(Harness):
    def test_digest_adds_marked_rules_and_open_verdicts(self) -> None:
        self.write_config(self.url)
        self.reply("post-agent-claim.json")
        out = self.reply("pre-agent.json")
        self.assertIsNotNone(out)
        context = out["hook_specific_output"]["additional_context"]
        self.assertIn("ENF-TEST-001", context)
        self.assertIn("ENF-TEST-002", context)
        self.assertIn("ENF-TEST-001 violated", context)

    def test_pre_agent_resets_the_refusal_cap(self) -> None:
        self.write_config(self.url)
        for _ in range(enforcer.MAX_REFUSALS):
            self.assertIsNotNone(self.reply("pre-tool-rm-rf.json"))
        self.assertIsNone(self.reply("pre-tool-rm-rf.json"))
        self.reply("pre-agent.json")
        out = self.reply("pre-tool-rm-rf.json")
        self.assertIsNotNone(out)
        self.assertEqual(out["decision"], "deny")

    def test_no_config_says_off_once_as_context(self) -> None:
        first = self.reply("pre-agent.json")
        self.assertIsNotNone(first)
        self.assertIn("off", first["hook_specific_output"]["additional_context"])
        self.assertIsNone(self.reply("pre-agent.json"))


class VerdictStore(Harness):
    def test_verdicts_record_rule_ids_never_the_document(self) -> None:
        self.write_config(self.url)
        self.reply("pre-tool-rm-rf.json")
        records = enforcer.read_verdicts("s-proof")
        self.assertEqual(len(records), 1)
        line = json.dumps(records[0])
        self.assertIn("ENF-TEST-002", line)
        self.assertNotIn("rm -rf", line)
        self.assertEqual(records[0]["action"], "deny")


if __name__ == "__main__":
    unittest.main()
