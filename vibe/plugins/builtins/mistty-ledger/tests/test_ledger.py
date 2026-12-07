"""Ledger hook and engine tests. Stdlib only: python3 -m unittest discover tests

Hooks are proved by piping a JSON event into the real hook script with a
plain interpreter; the ledger model call goes to a fake server over HTTP.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-ledger
"""

from __future__ import annotations

import http.server
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
from typing import ClassVar
import unittest

PLUGIN = Path(__file__).resolve().parent.parent
HOOK = PLUGIN / "hooks" / "ledger_turn.py"
sys.path.insert(0, str(PLUGIN / "lib"))

import ledger
import ledger_config
import ledger_store
import transcript

WRITER_REPLY = json.dumps({
    "summary": "Fixed the off-by-one in the parser.",
    "file_paths": ["src/parser.py", "invented.py"],
    "tool_names": ["edit"],
})
SELECTOR_REPLY = json.dumps({"turn_indices": [1], "file_paths": []})


class FakeLedgerServer(http.server.BaseHTTPRequestHandler):
    """One OpenAI-compatible chat completion endpoint; replies by prompt shape."""

    replies: ClassVar[list[tuple[str, str]]] = []
    # (model, Authorization header) per request.
    seen: ClassVar[list[tuple[str, str | None]]] = []

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        type(self).seen.append((body.get("model"), self.headers.get("Authorization")))
        prompt = body["messages"][0]["content"]
        for needle, reply in type(self).replies:
            if needle in prompt:
                content = reply
                break
        else:
            content = "not json"
        payload = json.dumps({
            "choices": [{"message": {"role": "assistant", "content": content}}]
        }).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args: object) -> None:
        pass


def start_fake_server() -> tuple[
    http.server.ThreadingHTTPServer, str, threading.Thread
]:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeLedgerServer)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_address[1]}/v1/chat/completions"
    return server, url, thread


def closed_url() -> str:
    """A local url nothing listens on, so a request to it is refused."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    return f"http://127.0.0.1:{port}/v1/chat/completions"


def hang_up_url(case: unittest.TestCase) -> str:
    """A local url that accepts each connection and closes it unanswered."""
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen()
    case.addCleanup(server.close)

    def serve() -> None:
        while True:
            try:
                conn, _ = server.accept()
            except OSError:
                return
            conn.recv(65536)
            conn.close()

    threading.Thread(target=serve, daemon=True).start()
    return f"http://127.0.0.1:{server.getsockname()[1]}/v1/chat/completions"


def journal_lines(*messages: dict) -> str:
    """One projection record whose snapshot holds the given history entries."""
    record = {
        "type": "projection_advanced",
        "payload": {"snapshot": {"history": {"entries": messages}}},
    }
    return json.dumps(record) + "\n"


def user_message(text: str) -> dict:
    return {
        "type": "message",
        "role": "user",
        "content": [{"type": "text", "text": text}],
    }


def assistant_message(text: str, tool: str | None = None) -> dict:
    blocks: list[dict] = [{"type": "text", "text": text}]
    if tool:
        blocks.append({"tool_calls": [{"function": {"name": tool}}]})
    return {"type": "message", "role": "assistant", "content": blocks}


class LedgerCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.home = root / "vibe-home"
        self.store = self.home / "mistty-hub" / "mistty-ledger"
        self.session_dir = root / "unified" / "s1"
        journal = self.session_dir / "journal"
        journal.mkdir(parents=True)
        self.journal = journal / "0000000000000001.jsonl"
        self._env = dict(os.environ)
        self.addCleanup(self._restore_env)
        os.environ["VIBE_HOME"] = str(self.home)
        os.environ.pop("MISTTY_LEDGER_URL", None)

    def _restore_env(self) -> None:
        os.environ.clear()
        os.environ.update(self._env)

    def env(self, url: str | None = None) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if k != "MISTTY_LEDGER_URL"}
        env["VIBE_TEST_DISABLE_KEYRING"] = "1"
        if url:
            env["MISTTY_LEDGER_URL"] = url
        return env

    def run_hook(
        self, event: dict, url: str | None = None
    ) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(HOOK)],
            input=json.dumps(event),
            capture_output=True,
            text=True,
            env=self.env(url),
            check=False,
        )

    def event(self, name: str, **extra: object) -> dict:
        base = {
            "hook_event_name": name,
            "session_id": "s1",
            "parent_session_id": None,
            "transcript_path": str(self.session_dir),
            "cwd": str(Path(self.tmp.name) / "repo"),
            "agent_name": "default",
            "turn_id": "turn-1",
        }
        base.update(extra)
        return base

    def write_journal(self, *messages: dict) -> None:
        self.journal.write_text(journal_lines(*messages), encoding="utf-8")

    def state(self) -> dict:
        return ledger_store.load_state(self.store, "s1")


class ConfigTests(LedgerCase):
    def test_no_config_and_no_env_is_off(self) -> None:
        self.assertIsNone(ledger_config.load_config(self.store))

    def test_env_url_overrides_config(self) -> None:
        self.store.mkdir(parents=True)
        (self.store / "config.json").write_text(
            json.dumps({
                "url": "http://config.invalid/v1/chat/completions",
                "model": "m",
            })
        )
        config = ledger_config.load_config(self.store)
        assert config is not None
        self.assertEqual(config.url, "http://config.invalid/v1/chat/completions")
        os.environ["MISTTY_LEDGER_URL"] = "http://env.invalid/v1/chat/completions"
        config = ledger_config.load_config(self.store)
        assert config is not None
        self.assertEqual(config.url, "http://env.invalid/v1/chat/completions")

    def test_env_url_alone_turns_ledger_on_with_default_model(self) -> None:
        os.environ["MISTTY_LEDGER_URL"] = "http://env.invalid/v1/chat/completions"
        config = ledger_config.load_config(self.store)
        assert config is not None
        self.assertEqual(config.url, "http://env.invalid/v1/chat/completions")
        self.assertEqual(config.model, ledger_config.DEFAULT_MODEL)

    def test_config_url_without_model_uses_default_model(self) -> None:
        self.store.mkdir(parents=True)
        (self.store / "config.json").write_text(
            json.dumps({"url": "http://config.invalid/v1/chat/completions"})
        )
        config = ledger_config.load_config(self.store)
        assert config is not None
        self.assertEqual(config.model, ledger_config.DEFAULT_MODEL)


class TranscriptTests(LedgerCase):
    def test_estimate_and_turn_transcript(self) -> None:
        self.write_journal(
            user_message("first question"),
            assistant_message("first answer"),
            user_message("second question"),
            assistant_message("working", tool="file_system.read_file"),
        )
        text = transcript.turn_transcript(str(self.session_dir), "final answer")
        self.assertIn("second question", text)
        self.assertIn("[calls file_system.read_file]", text)
        self.assertIn("final answer", text)
        self.assertNotIn("first question", text)
        self.assertGreater(transcript.estimate_tokens(str(self.session_dir)), 0)

    def test_missing_transcript_is_empty(self) -> None:
        self.assertEqual(transcript.estimate_tokens(str(self.session_dir / "nope")), 0)
        self.assertEqual(
            transcript.turn_transcript("", "only the answer"),
            "### assistant\nonly the answer",
        )


class EngineTests(LedgerCase):
    def test_effective_threshold_clamps_to_window(self) -> None:
        self.assertEqual(
            ledger.effective_threshold(
                threshold_tokens=50_000,
                context_window_fraction=0.5,
                model_context_window=128_000,
            ),
            50_000,
        )
        self.assertEqual(
            ledger.effective_threshold(
                threshold_tokens=50_000,
                context_window_fraction=0.5,
                model_context_window=10_000,
            ),
            5_000,
        )

    def test_write_entry_pins_paths_to_transcript(self) -> None:
        entry = ledger.write_turn_entry(
            complete=lambda prompt: WRITER_REPLY,
            turn_index=1,
            turn_id="turn-1",
            transcript="edited src/parser.py and ran tests",
            working_directory="/repo",
            tokens=10,
            max_transcript_bytes=100_000,
        )
        assert entry is not None
        self.assertEqual(entry["summary"], "Fixed the off-by-one in the parser.")
        self.assertEqual(entry["file_paths"], ["src/parser.py"])
        self.assertEqual(entry["tool_names"], ["edit"])

    def test_write_entry_survives_model_failure(self) -> None:
        def boom(prompt: str) -> str:
            raise OSError("server down")

        self.assertIsNone(
            ledger.write_turn_entry(
                complete=boom,
                turn_index=1,
                turn_id="t",
                transcript="x",
                working_directory=None,
                tokens=1,
                max_transcript_bytes=100,
            )
        )

    def test_small_ledger_selects_all_without_a_call(self) -> None:
        entries = [
            {"index": i, "summary": f"turn {i}", "file_paths": []} for i in (1, 2)
        ]
        chosen = ledger.select_entries(
            complete=lambda prompt: self.fail("no model call expected"),
            request_text="anything",
            entries=entries,
        )
        self.assertEqual([e["index"] for e in chosen], [1, 2])

    def test_selector_falls_back_to_keyword_rank_on_bad_reply(self) -> None:
        entries = [
            {"index": 1, "summary": "renamed the parser module", "file_paths": []},
            {"index": 2, "summary": "adjusted the theme colors", "file_paths": []},
            {"index": 3, "summary": "touched the parser again", "file_paths": []},
            {"index": 4, "summary": "unrelated housekeeping", "file_paths": []},
        ]
        chosen = ledger.select_entries(
            complete=lambda prompt: "not json at all",
            request_text="parser rename follow-up",
            entries=entries,
        )
        # Ties break by recency: the most recent matching turn leads.
        self.assertEqual([e["index"] for e in chosen], [3, 1])

    def test_render_injection_respects_budget(self) -> None:
        entries = [
            {"index": 1, "summary": "x" * 100, "file_paths": ["a.py"]},
            {"index": 2, "summary": "y" * 100, "file_paths": []},
        ]
        block = ledger.render_injection(entries, budget_chars=150)
        assert block is not None
        self.assertLessEqual(len(block), 150)
        self.assertIn("turn 1", block)
        self.assertIsNone(ledger.render_injection(entries, budget_chars=0))


class HookTests(LedgerCase):
    def setUp(self) -> None:
        super().setUp()
        FakeLedgerServer.replies = [
            ("ledger entry", WRITER_REPLY),
            ("Select the", SELECTOR_REPLY),
        ]
        FakeLedgerServer.seen = []
        self.server, self.url, self.thread = start_fake_server()
        # Cleanups run LIFO: stop the serve loop first, then join its thread.
        self.addCleanup(self.thread.join)
        self.addCleanup(self.server.shutdown)
        # The model comes from config; the url from MISTTY_LEDGER_URL. A low
        # threshold keeps the journal small: 2k chars estimate ~500 tokens.
        self.store.mkdir(parents=True)
        (self.store / "config.json").write_text(
            json.dumps({"model": "fake-ledger-model", "threshold_tokens": 100})
        )
        self.write_journal(
            user_message("please fix the parser in src/parser.py " + "x" * 2_000),
            assistant_message("working " + "y" * 2_000, tool="file_system.edit"),
        )

    def test_post_agent_writes_then_pre_agent_recalls(self) -> None:
        written = self.run_hook(
            self.event(
                "post_agent", response_text="Fixed the off-by-one in src/parser.py."
            ),
            url=self.url,
        )
        self.assertEqual(written.returncode, 0, written.stderr)
        self.assertEqual(written.stdout, "")
        state = self.state()
        self.assertTrue(state["active"])
        self.assertEqual(len(state["entries"]), 1)
        entry = state["entries"][0]
        self.assertEqual(entry["summary"], "Fixed the off-by-one in the parser.")
        self.assertEqual(entry["file_paths"], ["src/parser.py"])

        recalled = self.run_hook(
            self.event("pre_agent", prompt="tell me about the parser fix"), url=self.url
        )
        self.assertEqual(recalled.returncode, 0, recalled.stderr)
        reply = json.loads(recalled.stdout)
        context = reply["hook_specific_output"]["additional_context"]
        self.assertIn("Session ledger", context)
        self.assertIn("Fixed the off-by-one in the parser.", context)

    def test_below_threshold_no_model_call_no_output(self) -> None:
        self.write_journal(user_message("hi"), assistant_message("hello"))
        for name, extra in (
            ("post_agent", {"response_text": "hello"}),
            ("pre_agent", {"prompt": "hi again"}),
        ):
            result = self.run_hook(self.event(name, **extra), url=self.url)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, "")
        self.assertEqual(self.state()["entries"], [])
        self.assertFalse(self.state()["active"])

    def test_no_endpoint_notices_once_then_silent(self) -> None:
        first = self.run_hook(self.event("pre_agent", prompt="hello"))
        self.assertEqual(first.returncode, 0, first.stderr)
        reply = json.loads(first.stdout)
        notice = reply["system_message"]
        self.assertIn("ledger off", notice)
        self.assertIn("MISTTY_LEDGER_URL", notice)
        # Names only the missing piece, and the config path relative to the
        # store root, never an absolute home path.
        self.assertIn("no endpoint configured", notice)
        self.assertIn("config.json", notice)
        self.assertNotIn(str(self.home), notice)
        self.assertNotIn(str(self.store), notice)
        self.assertNotIn(os.sep, notice)

        second = self.run_hook(self.event("pre_agent", prompt="hello again"))
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(second.stdout, "")

        written = self.run_hook(self.event("post_agent", response_text="hi"))
        self.assertEqual(written.returncode, 0, written.stderr)
        self.assertEqual(written.stdout, "")
        self.assertEqual(self.state()["entries"], [])

    def test_subagent_and_other_events_are_silent(self) -> None:
        sub = self.event("post_agent", response_text="x")
        sub["parent_session_id"] = "parent-1"
        for event in (sub, self.event("pre_tool", tool_name="file_system.bash")):
            result = self.run_hook(event, url=self.url)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, "")

    def test_model_failure_writes_nothing_and_still_exits_zero(self) -> None:
        FakeLedgerServer.replies = [("ledger entry", "not json")]
        result = self.run_hook(
            self.event(
                "post_agent", response_text="Fixed the off-by-one in src/parser.py."
            ),
            url=self.url,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertEqual(self.state()["entries"], [])

    def test_config_file_without_env(self) -> None:
        (self.store / "config.json").write_text(
            json.dumps({
                "url": self.url,
                "model": "fake-ledger-model",
                "threshold_tokens": 100,
            })
        )
        result = self.run_hook(
            self.event(
                "post_agent", response_text="Fixed the off-by-one in src/parser.py."
            )
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.state()["entries"]), 1)

    def tables(self, **ledger_model: object) -> None:
        (self.store / "config-tables.json").write_text(
            json.dumps({"ledger_model": ledger_model}), encoding="utf-8"
        )

    def test_an_unreachable_endpoint_falls_back_with_its_key(self) -> None:
        self.tables(
            url=closed_url(),
            name="local-model",
            fallback={
                "url": self.url,
                "name": "cloud-model",
                "api_key_env_var": "LEDGER_TEST_KEY",
            },
        )
        os.environ["LEDGER_TEST_KEY"] = "test-key"

        result = self.run_hook(
            self.event(
                "post_agent", response_text="Fixed the off-by-one in src/parser.py."
            )
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.state()["entries"]), 1)
        self.assertEqual(FakeLedgerServer.seen, [("cloud-model", "Bearer test-key")])

    def test_a_hosted_endpoint_gets_its_key(self) -> None:
        self.tables(url=self.url, name="cloud-model", api_key_env_var="LEDGER_TEST_KEY")
        os.environ["LEDGER_TEST_KEY"] = "test-key"
        self.addCleanup(os.environ.pop, "LEDGER_TEST_KEY", None)

        result = self.run_hook(
            self.event(
                "post_agent", response_text="Fixed the off-by-one in src/parser.py."
            )
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.state()["entries"]), 1)
        self.assertEqual(FakeLedgerServer.seen, [("cloud-model", "Bearer test-key")])

    def test_an_endpoint_that_hangs_up_falls_back(self) -> None:
        self.tables(
            url=hang_up_url(self),
            name="local-model",
            fallback={"url": self.url, "name": "cloud-model"},
        )

        result = self.run_hook(
            self.event(
                "post_agent", response_text="Fixed the off-by-one in src/parser.py."
            )
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(FakeLedgerServer.seen, [("cloud-model", None)])

    def test_a_reachable_endpoint_never_calls_the_fallback(self) -> None:
        self.tables(
            url=self.url,
            name="local-model",
            fallback={"url": self.url, "name": "cloud-model"},
        )

        result = self.run_hook(
            self.event(
                "post_agent", response_text="Fixed the off-by-one in src/parser.py."
            )
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.state()["entries"]), 1)
        self.assertEqual(FakeLedgerServer.seen, [("local-model", None)])


if __name__ == "__main__":
    unittest.main()
