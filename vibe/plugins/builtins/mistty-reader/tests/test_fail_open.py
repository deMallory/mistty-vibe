"""A failed call leaves no text: five ways to fail, one line each, exit 0.

The hook spawns the worker and returns, so the elapsed time of the hanging case
shows the turn is never awaited. Each call is waited for on the call log itself,
with a hard timeout that names what was missing.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-reader/tests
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
import time
import unittest
import urllib.error

PLUGIN = Path(__file__).resolve().parents[1]
HOOK = PLUGIN / "hooks" / "reader.py"
sys.path.insert(0, str(PLUGIN / "lib"))

import calls
import config
import model

CALL_TIMEOUT_S = 25.0
HOOK_FAST_S = 2.5


def completion(
    content: str, prompt_tokens: int = 10, completion_tokens: int = 5
) -> bytes:
    return json.dumps({
        "choices": [{"message": {"content": content}}],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
        },
    }).encode("utf-8")


class Stub(http.server.BaseHTTPRequestHandler):
    status = 200
    body = b""

    def do_POST(self) -> None:  # noqa: N802 - the base class names it
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        self.send_response(self.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(self.body)))
        self.end_headers()
        self.wfile.write(self.body)

    def log_message(self, *args: object) -> None:
        return


class ErrorStub(Stub):
    status = 500
    body = b'{"error": "boom"}'


class BadBodyStub(Stub):
    body = b"<html>not json</html>"


class SchemaStub(Stub):
    body = completion('{"schema_version": "1"}')


class AbsentFieldStub(Stub):
    body = completion(
        json.dumps({
            "schema_version": "1",
            "risks": [
                {
                    "text": "a risk with no card field behind it",
                    "category": "invented",
                    "evidence": [
                        {"card_field": "the transcript", "source": "model memory"}
                    ],
                }
            ],
            "digest": "nothing",
            "draft_steer": None,
        })
    )


def start_stub(handler: type[Stub]) -> tuple[http.server.ThreadingHTTPServer, str]:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    return server, f"http://127.0.0.1:{port}/v1/chat/completions"


def closed_url() -> str:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    return f"http://127.0.0.1:{port}/v1/chat/completions"


def hanging_url() -> tuple[socket.socket, str]:
    """A socket that listens and never answers, so the call times out."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port = listener.getsockname()[1]
    return listener, f"http://127.0.0.1:{port}/v1/chat/completions"


def wait_for_calls(store: Path, timeout: float = CALL_TIMEOUT_S) -> list[dict]:
    """Wait for one call line and name the miss when it does not arrive."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        rows = calls.read(store)
        if rows:
            return rows
        time.sleep(0.05)
    raise AssertionError(f"no call line in {store / 'calls.jsonl'} within {timeout} s")


class FailOpenCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.store = self.home / "mistty-hub" / "mistty-reader"
        self.store.mkdir(parents=True)
        self._env = {
            name: os.environ.get(name) for name in ("VIBE_HOME", "MISTTY_READER_URL")
        }
        os.environ["VIBE_HOME"] = str(self.home)

    def tearDown(self) -> None:
        for name, value in self._env.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        self.tmp.cleanup()

    def arm(self, url: str, timeout_s: float = 5.0) -> None:
        (self.store / "config.json").write_text(
            json.dumps({"timeout_s": timeout_s}), encoding="utf-8"
        )
        os.environ["MISTTY_READER_URL"] = url

    def run_hook(self) -> tuple[subprocess.CompletedProcess[str], float]:
        event = {
            "hook_event_name": "post_agent",
            "session_id": "s1",
            "cwd": str(self.home),
        }
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(self.home),
            "VIBE_HOME": str(self.home),
            "PLUGIN_ROOT": str(PLUGIN),
            "VIBE_TEST_DISABLE_KEYRING": "1",
            "MISTTY_READER_URL": os.environ["MISTTY_READER_URL"],
        }
        started = time.monotonic()
        done = subprocess.run(
            [sys.executable, str(HOOK)],
            input=json.dumps(event),
            capture_output=True,
            text=True,
            env=env,
            timeout=30,
        )
        return done, time.monotonic() - started

    def assert_no_text(self, row: dict) -> None:
        self.assertEqual(row["digest"], "", row)
        self.assertEqual(row["codes"], [], row)
        self.assertNotIn("risks", row)
        self.assertNotIn("draft_steer", row)


class ClosedPortTests(FailOpenCase):
    def test_a_refused_call_writes_one_line_and_no_text(self) -> None:
        self.arm(closed_url())
        done, elapsed = self.run_hook()
        self.assertEqual(done.returncode, 0)
        self.assertEqual(done.stdout, "")
        self.assertLess(elapsed, HOOK_FAST_S)
        rows = wait_for_calls(self.store)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["outcome"], "unreachable")
        self.assertEqual(rows[0]["cost_usd"], 0.0)
        self.assert_no_text(rows[0])


class HangingTests(FailOpenCase):
    def test_a_hanging_endpoint_times_out_and_the_turn_never_waited(self) -> None:
        listener, url = hanging_url()
        try:
            self.arm(url, timeout_s=5.0)
            done, elapsed = self.run_hook()
            self.assertEqual(done.returncode, 0)
            self.assertEqual(done.stdout, "")
            self.assertLess(elapsed, HOOK_FAST_S)
            rows = wait_for_calls(self.store)
        finally:
            listener.close()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["outcome"], "timeout")
        self.assert_no_text(rows[0])


class HttpErrorTests(FailOpenCase):
    def test_an_error_status_writes_its_code_and_no_text(self) -> None:
        server, url = start_stub(ErrorStub)
        try:
            self.arm(url)
            done, _ = self.run_hook()
            self.assertEqual(done.returncode, 0)
            self.assertEqual(done.stdout, "")
            rows = wait_for_calls(self.store)
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["outcome"], "http_500")
        self.assert_no_text(rows[0])


class BadBodyTests(FailOpenCase):
    def test_a_body_that_is_not_json_writes_bad_body_and_no_text(self) -> None:
        server, url = start_stub(BadBodyStub)
        try:
            self.arm(url)
            done, _ = self.run_hook()
            self.assertEqual(done.returncode, 0)
            self.assertEqual(done.stdout, "")
            rows = wait_for_calls(self.store)
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["outcome"], "bad_body")
        self.assert_no_text(rows[0])


class SchemaTests(FailOpenCase):
    def test_a_reply_that_fails_the_schema_is_discarded_whole(self) -> None:
        server, url = start_stub(SchemaStub)
        try:
            self.arm(url)
            done, _ = self.run_hook()
            self.assertEqual(done.returncode, 0)
            self.assertEqual(done.stdout, "")
            rows = wait_for_calls(self.store)
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["outcome"], "schema_invalid")
        self.assertGreater(rows[0]["cost_usd"], 0.0)
        self.assert_no_text(rows[0])

    def test_a_risk_citing_an_absent_card_field_is_discarded_whole(self) -> None:
        server, url = start_stub(AbsentFieldStub)
        try:
            self.arm(url)
            done, _ = self.run_hook()
            self.assertEqual(done.returncode, 0)
            rows = wait_for_calls(self.store)
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["outcome"], "schema_invalid")
        self.assert_no_text(rows[0])


class OffTests(FailOpenCase):
    def test_no_url_writes_no_line(self) -> None:
        (self.store / "config.json").write_text("{}", encoding="utf-8")
        os.environ.pop("MISTTY_READER_URL", None)
        done = subprocess.run(
            [sys.executable, str(HOOK)],
            input=json.dumps({"hook_event_name": "post_agent", "session_id": "s1"}),
            capture_output=True,
            text=True,
            env={
                "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                "HOME": str(self.home),
                "VIBE_HOME": str(self.home),
                "PLUGIN_ROOT": str(PLUGIN),
            },
            timeout=30,
        )
        self.assertEqual(done.returncode, 0)
        self.assertEqual(done.stdout, "")
        self.assertIn("reader off", done.stderr)
        self.assertTrue((self.store / "off" / "s1.txt").exists())
        self.assertEqual(calls.read(self.store), [])
        self.assertIsNone(config.load_config(self.store))


class Raiser:
    """An opener that raises one error instead of opening anything."""

    def __init__(self, error: Exception) -> None:
        self.error = error

    def open(self, request: object, timeout: float | None = None) -> object:
        raise self.error


def call_with(error: Exception) -> str:
    original = model._OPENER
    try:
        model._OPENER = Raiser(error)
        with unittest.TestCase().assertRaises(model.CallFailed) as caught:
            model.chat_complete(
                url="http://127.0.0.1:1/v1/chat/completions",
                model="mistral-medium-3.5",
                system="system",
                prompt="card",
                timeout_s=1.0,
                max_tokens=10,
            )
    finally:
        model._OPENER = original
    return caught.exception.reason


class TimeoutReasonTests(unittest.TestCase):
    def test_a_connect_phase_timeout_is_recorded_as_timeout(self) -> None:
        error = urllib.error.URLError(TimeoutError("timed out"))
        self.assertEqual(call_with(error), "timeout")

    def test_a_refused_connection_is_recorded_as_unreachable(self) -> None:
        error = urllib.error.URLError(ConnectionRefusedError(61, "refused"))
        self.assertEqual(call_with(error), "unreachable")

    def test_a_read_timeout_is_recorded_as_timeout(self) -> None:
        self.assertEqual(call_with(TimeoutError("timed out")), "timeout")
