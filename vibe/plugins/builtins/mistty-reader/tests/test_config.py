"""The reader's switch: no url, no call, and the url rules around it.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-reader/tests
"""

from __future__ import annotations

import http.server
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any, ClassVar
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
HOOK = PLUGIN / "hooks" / "reader.py"
sys.path.insert(0, str(PLUGIN / "lib"))

import config


class Counter(http.server.BaseHTTPRequestHandler):
    """A stub endpoint that counts requests and answers one empty reply."""

    seen: ClassVar[list[dict[str, Any]]] = []

    def do_POST(self) -> None:  # noqa: N802 - the base class names it
        length = int(self.headers.get("Content-Length") or 0)
        Counter.seen.append(json.loads(self.rfile.read(length) or b"{}"))
        body = json.dumps({"choices": [{"message": {"content": "{}"}}]}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        return


def wait_for_requests(count: int, timeout: float = 15.0) -> None:
    """Wait for the stub to see `count` requests, and name the miss otherwise."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if len(Counter.seen) >= count:
            return
        time.sleep(0.05)
    raise AssertionError(f"the stub saw {len(Counter.seen)} requests, wanted {count}")


def start_stub() -> tuple[http.server.ThreadingHTTPServer, str]:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Counter)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    return server, f"http://127.0.0.1:{port}/v1/chat/completions"


class ConfigCase(unittest.TestCase):
    def setUp(self) -> None:
        Counter.seen = []
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.store = self.home / "mistty-hub" / "mistty-reader"
        self.store.mkdir(parents=True)
        self._env = {
            name: os.environ.get(name) for name in ("VIBE_HOME", "MISTTY_READER_URL")
        }
        os.environ.pop("MISTTY_READER_URL", None)
        os.environ["VIBE_HOME"] = str(self.home)

    def tearDown(self) -> None:
        for name, value in self._env.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        self.tmp.cleanup()

    def write_config(self, **values: object) -> None:
        (self.store / "config.json").write_text(json.dumps(values), encoding="utf-8")

    def hook_env(self, url: str | None = None) -> dict[str, str]:
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(self.home),
            "VIBE_HOME": str(self.home),
            "PLUGIN_ROOT": str(PLUGIN),
            "VIBE_TEST_DISABLE_KEYRING": "1",
        }
        if url is not None:
            env["MISTTY_READER_URL"] = url
        return env

    def run_hook(self, url: str | None = None) -> subprocess.CompletedProcess[str]:
        event = {
            "hook_event_name": "post_agent",
            "session_id": "s1",
            "cwd": str(self.home),
        }
        return subprocess.run(
            [sys.executable, str(HOOK)],
            input=json.dumps(event),
            capture_output=True,
            text=True,
            env=self.hook_env(url),
            timeout=30,
        )


class LoadTests(ConfigCase):
    def test_no_config_and_no_env_is_off(self) -> None:
        self.assertIsNone(config.load_config(self.store))

    def test_env_url_alone_arms_with_the_medium_default(self) -> None:
        os.environ["MISTTY_READER_URL"] = "https://host.example/v1/chat/completions"
        loaded = config.load_config(self.store)
        assert loaded is not None
        self.assertEqual(loaded.model, "mistral-medium-3.5")
        self.assertEqual(loaded.input_price_per_mtok, 1.5)
        self.assertEqual(loaded.output_price_per_mtok, 7.5)
        self.assertIsNone(loaded.api_key_env_var)

    def test_env_url_wins_over_the_file(self) -> None:
        self.write_config(url="https://file.example/v1/chat/completions")
        os.environ["MISTTY_READER_URL"] = "https://env.example/v1/chat/completions"
        loaded = config.load_config(self.store)
        assert loaded is not None
        self.assertEqual(loaded.url, "https://env.example/v1/chat/completions")

    def test_file_url_alone_arms_it(self) -> None:
        self.write_config(
            url="https://file.example/v1/chat/completions",
            model="other-model",
            api_key_env_var="SOME_KEY",
            timeout_s=5,
            max_tokens=100,
        )
        loaded = config.load_config(self.store)
        assert loaded is not None
        self.assertEqual(loaded.model, "other-model")
        self.assertEqual(loaded.api_key_env_var, "SOME_KEY")
        self.assertEqual(loaded.timeout_s, 5.0)
        self.assertEqual(loaded.max_tokens, 100)

    def test_a_url_that_is_not_http_or_has_no_host_is_off(self) -> None:
        for url in ("ftp://host.example/x", "https://", "not a url"):
            self.write_config(url=url)
            self.assertIsNone(config.load_config(self.store), url)

    def test_unreadable_config_is_the_empty_config(self) -> None:
        (self.store / "config.json").write_text("{not json", encoding="utf-8")
        self.assertIsNone(config.load_config(self.store))

    def test_bad_numbers_fall_back_to_the_defaults(self) -> None:
        self.write_config(
            url="https://host.example/v1/chat/completions",
            timeout_s="slow",
            max_tokens=-3,
        )
        loaded = config.load_config(self.store)
        assert loaded is not None
        self.assertEqual(loaded.timeout_s, 20.0)
        self.assertEqual(loaded.max_tokens, 700)

    def test_a_timeout_that_is_not_positive_falls_back_to_the_default(self) -> None:
        for value in (0, -5, 0.0, -0.5):
            self.write_config(
                url="https://host.example/v1/chat/completions", timeout_s=value
            )
            loaded = config.load_config(self.store)
            assert loaded is not None
            self.assertEqual(loaded.timeout_s, 20.0, value)

    def test_a_positive_timeout_is_kept(self) -> None:
        self.write_config(url="https://host.example/v1/chat/completions", timeout_s=2.5)
        loaded = config.load_config(self.store)
        assert loaded is not None
        self.assertEqual(loaded.timeout_s, 2.5)

    def test_one_call_is_priced_from_its_usage_block(self) -> None:
        os.environ["MISTTY_READER_URL"] = "https://host.example/v1/chat/completions"
        loaded = config.load_config(self.store)
        assert loaded is not None
        self.assertAlmostEqual(config.cost_usd(loaded, 1000, 500), 0.00525, places=9)


class HookOffTests(ConfigCase):
    def test_no_url_makes_no_call_and_says_off_once(self) -> None:
        server, url = start_stub()
        try:
            first = self.run_hook()
            second = self.run_hook()
            off_seen = len(Counter.seen)
            no_log = (self.store / "calls.jsonl").exists()
            self.run_hook(url)
            wait_for_requests(1)
            armed_seen = len(Counter.seen)
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(first.returncode, 0)
        self.assertEqual(first.stdout, "")
        self.assertEqual(second.returncode, 0)
        self.assertEqual(second.stdout, "")
        self.assertEqual(off_seen, 0)
        self.assertFalse(no_log)
        self.assertEqual(armed_seen, 1)
        self.assertEqual(len(first.stderr.strip().splitlines()), 1, first.stderr)
        self.assertIn("reader off", first.stderr)
        self.assertEqual(second.stderr.strip(), "")
        self.assertNotIn(url, first.stderr)

    def test_a_subagent_turn_end_spawns_nothing(self) -> None:
        os.environ["MISTTY_READER_URL"] = "https://host.example/v1/chat/completions"
        event = {
            "hook_event_name": "post_agent",
            "session_id": "child",
            "cwd": str(self.home),
            "parent_session_id": "s1",
        }
        done = subprocess.run(
            [sys.executable, str(HOOK)],
            input=json.dumps(event),
            capture_output=True,
            text=True,
            env=self.hook_env(os.environ["MISTTY_READER_URL"]),
            timeout=30,
        )
        self.assertEqual(done.returncode, 0)
        self.assertEqual(done.stdout, "")
        self.assertFalse((self.store / "calls.jsonl").exists())

    def test_another_point_spawns_nothing(self) -> None:
        os.environ["MISTTY_READER_URL"] = "https://host.example/v1/chat/completions"
        event = {
            "hook_event_name": "pre_agent",
            "session_id": "s1",
            "cwd": str(self.home),
        }
        done = subprocess.run(
            [sys.executable, str(HOOK)],
            input=json.dumps(event),
            capture_output=True,
            text=True,
            env=self.hook_env(os.environ["MISTTY_READER_URL"]),
            timeout=30,
        )
        self.assertEqual(done.returncode, 0)
        self.assertEqual(done.stdout, "")
        self.assertFalse((self.store / "calls.jsonl").exists())
