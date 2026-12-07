"""The replay: stored turns, recorded replies, the codes matched to the hooks.

Each fixture holds one session's store files, the incident lines the hooks wrote,
the reply the endpoint gave and the match table the call log must show. The test
builds the store, points the plugin at a stub that returns the recorded reply, and
runs the real hook, so the card, the prompt and the validation are the shipped
ones.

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
FIXTURES = PLUGIN / "fixtures"
sys.path.insert(0, str(PLUGIN / "lib"))

import calls

CALL_TIMEOUT_S = 25.0


class Recorder(http.server.BaseHTTPRequestHandler):
    """Answers the fixture's recorded reply and keeps the request body."""

    bodies: ClassVar[list[dict[str, Any]]] = []
    content = "{}"

    def do_POST(self) -> None:  # noqa: N802 - the base class names it
        length = int(self.headers.get("Content-Length") or 0)
        Recorder.bodies.append(json.loads(self.rfile.read(length) or b"{}"))
        body = json.dumps({
            "choices": [{"message": {"content": self.content}}],
            "usage": {"prompt_tokens": 1200, "completion_tokens": 140},
        }).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        return


def wait_for_calls(store: Path, timeout: float = CALL_TIMEOUT_S) -> list[dict]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        rows = calls.read(store)
        if rows:
            return rows
        time.sleep(0.05)
    raise AssertionError(f"no call line in {store / 'calls.jsonl'} within {timeout} s")


class ReplayCase(unittest.TestCase):
    fixture = ""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.store = self.home / "mistty-hub" / "mistty-reader"
        self.store.mkdir(parents=True)
        self.spec = json.loads((FIXTURES / self.fixture).read_text(encoding="utf-8"))
        session = self.spec["session"]
        self.session = self.home / "logs" / "session" / "unified" / session
        (self.session / "history-index").mkdir(parents=True)
        (self.session / "listing-summary.json").write_text(
            json.dumps(self.spec["summary"]), encoding="utf-8"
        )
        (self.session / "history-index" / "0001.json").write_text(
            json.dumps({"entries": self.spec["history"]}), encoding="utf-8"
        )
        watcher = self.home / "mistty-hub" / "mistty-watcher"
        watcher.mkdir(parents=True)
        (watcher / "incidents.jsonl").write_text(
            "".join(json.dumps(line) + "\n" for line in self.spec["incidents"]),
            encoding="utf-8",
        )
        (self.store / "config.json").write_text(
            json.dumps(self.spec["config"]), encoding="utf-8"
        )
        Recorder.bodies = []
        Recorder.content = json.dumps(self.spec["reply"])
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Recorder)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        port = self.server.server_address[1]
        self.url = f"http://127.0.0.1:{port}/v1/chat/completions"

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def run_hook(self) -> subprocess.CompletedProcess[str]:
        event = {
            "hook_event_name": "post_agent",
            "session_id": self.spec["session"],
            "cwd": self.spec["cwd"],
        }
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(self.home),
            "VIBE_HOME": str(self.home),
            "PLUGIN_ROOT": str(PLUGIN),
            "VIBE_TEST_DISABLE_KEYRING": "1",
            "MISTTY_READER_URL": self.url,
            "MISTTY_READER_NOW_MS": str(self.spec["now_ms"]),
        }
        return subprocess.run(
            [sys.executable, str(HOOK)],
            input=json.dumps(event),
            capture_output=True,
            text=True,
            env=env,
            timeout=30,
        )


class Checks:
    """The two assertions each fixture runs through the same real hook."""

    def test_the_call_log_matches_the_fixture(self) -> None:
        done = self.run_hook()
        self.assertEqual(done.returncode, 0)
        self.assertEqual(done.stdout, "")
        rows = wait_for_calls(self.store)
        expect = self.spec["expect"]
        row = rows[-1]
        self.assertEqual(row["outcome"], expect["outcome"])
        self.assertEqual(row["codes"], expect["codes"])
        self.assertEqual(row["baseline_matched"], expect["baseline_matched"])
        self.assertEqual(
            len(row["codes"]) - len(row["baseline_matched"]), expect["new"]
        )
        self.assertEqual(row["digest"], expect["digest"])
        self.assertEqual(row["session"], self.spec["session"])
        self.assertEqual(row["prompt_tokens"], 1200)
        self.assertEqual(row["completion_tokens"], 140)
        self.assertAlmostEqual(row["cost_usd"], 0.00285, places=6)

    def test_the_request_carries_the_card_and_nothing_else(self) -> None:
        self.run_hook()
        wait_for_calls(self.store)
        self.assertEqual(len(Recorder.bodies), 1)
        body = Recorder.bodies[0]
        messages = body["messages"]
        self.assertEqual(len(messages), 2)
        card = messages[1]["content"]
        self.assertTrue(card.startswith("## Session card (mistty-reader):"), card)
        self.assertIn("[listing-summary.json status.type]", card)
        self.assertNotIn("messages", messages[1])
        self.assertEqual(body["response_format"]["type"], "json_schema")
        self.assertTrue(body["response_format"]["json_schema"]["strict"])
        self.assertEqual(body["temperature"], 0)


class MatchTests(ReplayCase, Checks):
    fixture = "replay-match.json"


class NewRiskTests(ReplayCase, Checks):
    fixture = "replay-new-risk.json"
