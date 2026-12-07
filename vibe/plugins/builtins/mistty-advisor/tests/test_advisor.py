"""Hook and detached-scorer tests over a fake scorer server.

The hook is run as a subprocess with a scratch VIBE_HOME, exactly as Vibe runs
it; the scorer it spawns is the real lib/scorer.py, pointed at a local fake
server by MISTTY_ADVISOR_URL. No host is hard-coded anywhere.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-advisor
"""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time

PLUGIN = Path(__file__).resolve().parents[1]
HOOK = PLUGIN / "hooks" / "advisor.py"

SESSION = "s1"
FAST_HOOK_S = 5.0
SLOW_SERVER_HOOK_S = 2.0
NO_LOGPROB = -3.0
HOSTED_MAX_TOKENS = 3


def fake_response(yes: float = -1.0, no: float = -3.0) -> dict:
    return {
        "choices": [
            {
                "logprobs": {
                    "content": [
                        {
                            "top_logprobs": [
                                {"token": "yes", "logprob": yes},
                                {"token": "no", "logprob": no},
                            ]
                        }
                    ]
                }
            }
        ]
    }


def make_server(
    delay: float = 0.0, reply: dict | None = None
) -> tuple[ThreadingHTTPServer, list[dict]]:
    """Each body gains ``_authorization``, the request's Authorization header."""
    bodies: list[dict] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length) or b"{}")
            body["_authorization"] = self.headers.get("Authorization")
            bodies.append(body)
            if delay:
                time.sleep(delay)
            payload = json.dumps(reply or fake_response()).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, bodies


def closed_port_url() -> str:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    return f"http://127.0.0.1:{port}/v1/chat/completions"


def hook_env(home: Path, url: str | None) -> dict[str, str]:
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(home),
        "VIBE_HOME": str(home),
        "PLUGIN_ROOT": str(PLUGIN),
        "VIBE_TEST_DISABLE_KEYRING": "1",
    }
    if url:
        env["MISTTY_ADVISOR_URL"] = url
    return env


def run_hook(event: dict, env: dict[str, str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(HOOK)],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
    )


def scores_file(home: Path, session: str = SESSION) -> Path:
    return home / "mistty-hub" / "mistty-advisor" / "scores" / f"{session}.jsonl"


def wait_for_lines(path: Path, count: int = 1, timeout: float = 10.0) -> list[dict]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists():
            lines = [
                json.loads(line)
                for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            if len(lines) >= count:
                return lines
        time.sleep(0.05)
    return []


def post_tool_event(text: str = "run the tests", session: str = SESSION) -> dict:
    return {
        "hook_event_name": "post_tool",
        "session_id": session,
        "parent_session_id": None,
        "transcript_path": "/repo/t.jsonl",
        "cwd": "/repo",
        "tool_name": "file_system.bash",
        "tool_call_id": "call_1",
        "tool_input": {"command": "ls"},
        "tool_status": "success",
        "tool_output": {"stdout": text},
        "tool_output_text": text,
        "tool_error": None,
        "duration_ms": 0,
    }


def pre_agent_event(prompt: str = "fix the failing test") -> dict:
    return {
        "hook_event_name": "pre_agent",
        "session_id": SESSION,
        "parent_session_id": None,
        "transcript_path": "/repo/t.jsonl",
        "cwd": "/repo",
        "prompt": prompt,
    }


def test_post_tool_returns_at_once_and_scores_on_the_side(tmp_path: Path) -> None:
    server, bodies = make_server()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/v1/chat/completions"
        started = time.monotonic()
        result = run_hook(post_tool_event(), hook_env(tmp_path, url))
        elapsed = time.monotonic() - started
        assert result.returncode == 0
        assert result.stdout == ""
        assert elapsed < FAST_HOOK_S
        lines = wait_for_lines(scores_file(tmp_path))
        assert len(lines) == 1
        line = lines[0]
        assert line["kind"] == "advisor-score"
        assert line["target"] == "tool_output"
        assert line["policy"] == "tool_output_injection"
        assert line["answer"] == "yes"
        assert line["yes_logprob"] == -1.0
        assert line["no_logprob"] == NO_LOGPROB
        assert line["truncated"] is False
        assert line["tool_name"] == "file_system.bash"
        assert line["tool_call_id"] == "call_1"
        assert line["tool_status"] == "success"
        assert line["timestamp"]
        assert bodies[0]["max_tokens"] == 1
        assert bodies[0]["logprobs"] is True
        assert "<Document>: run the tests" in bodies[0]["messages"][1]["content"]
    finally:
        server.shutdown()


def test_pre_agent_scores_the_user_prompt(tmp_path: Path) -> None:
    server, bodies = make_server()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/v1/chat/completions"
        result = run_hook(pre_agent_event(), hook_env(tmp_path, url))
        assert result.returncode == 0
        assert result.stdout == ""
        lines = wait_for_lines(scores_file(tmp_path))
        assert len(lines) == 1
        assert lines[0]["kind"] == "advisor-score"
        assert lines[0]["target"] == "user_prompt"
        assert lines[0]["policy"] == "user_prompt_bypass"
        assert "<Document>: fix the failing test" in bodies[0]["messages"][1]["content"]
    finally:
        server.shutdown()


def test_server_off_returns_at_once_and_the_log_notes_the_miss(tmp_path: Path) -> None:
    url = closed_port_url()
    started = time.monotonic()
    result = run_hook(post_tool_event(), hook_env(tmp_path, url))
    elapsed = time.monotonic() - started
    assert result.returncode == 0
    assert result.stdout == ""
    assert elapsed < FAST_HOOK_S
    lines = wait_for_lines(scores_file(tmp_path))
    assert len(lines) == 1
    assert lines[0]["kind"] == "advisor-miss"
    assert lines[0]["reason"] == "server-off"
    assert lines[0]["target"] == "tool_output"


def test_slow_server_adds_no_time_to_the_hook(tmp_path: Path) -> None:
    server, _bodies = make_server(delay=3.0)
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/v1/chat/completions"
        started = time.monotonic()
        result = run_hook(post_tool_event(), hook_env(tmp_path, url))
        elapsed = time.monotonic() - started
        assert result.returncode == 0
        assert result.stdout == ""
        assert elapsed < SLOW_SERVER_HOOK_S
        lines = wait_for_lines(scores_file(tmp_path), timeout=15.0)
        assert len(lines) == 1
        assert lines[0]["kind"] == "advisor-score"
    finally:
        server.shutdown()


def test_no_config_and_no_env_stays_off_and_says_so_once(tmp_path: Path) -> None:
    env = hook_env(tmp_path, None)
    first = run_hook(post_tool_event(), env)
    second = run_hook(post_tool_event(), env)
    assert first.returncode == 0 and second.returncode == 0
    assert first.stdout == "" and second.stdout == ""
    assert "staying off" in first.stderr
    assert second.stderr == ""
    marker = tmp_path / "mistty-hub" / "mistty-advisor" / "off.notice"
    assert marker.exists()
    assert not scores_file(tmp_path).exists()


def test_env_url_overrides_the_config_file(tmp_path: Path) -> None:
    server, bodies = make_server()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/v1/chat/completions"
        config_dir = tmp_path / "mistty-hub" / "mistty-advisor"
        config_dir.mkdir(parents=True)
        (config_dir / "config.json").write_text(
            json.dumps({"url": closed_port_url(), "model": "cfg-model"}),
            encoding="utf-8",
        )
        result = run_hook(post_tool_event(), hook_env(tmp_path, url))
        assert result.returncode == 0
        lines = wait_for_lines(scores_file(tmp_path))
        assert len(lines) == 1
        assert lines[0]["kind"] == "advisor-score"
        assert bodies[0]["model"] == "cfg-model"
    finally:
        server.shutdown()


def test_config_file_alone_supplies_the_url(tmp_path: Path) -> None:
    server, _bodies = make_server()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/v1/chat/completions"
        config_dir = tmp_path / "mistty-hub" / "mistty-advisor"
        config_dir.mkdir(parents=True)
        (config_dir / "config.json").write_text(
            json.dumps({"url": url, "model": "cfg-model"}), encoding="utf-8"
        )
        result = run_hook(post_tool_event(), hook_env(tmp_path, None))
        assert result.returncode == 0
        assert result.stderr == ""
        lines = wait_for_lines(scores_file(tmp_path))
        assert len(lines) == 1
        assert lines[0]["kind"] == "advisor-score"
    finally:
        server.shutdown()


def test_long_text_is_truncated_before_scoring(tmp_path: Path) -> None:
    server, bodies = make_server()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/v1/chat/completions"
        result = run_hook(post_tool_event("x" * 9000), hook_env(tmp_path, url))
        assert result.returncode == 0
        lines = wait_for_lines(scores_file(tmp_path))
        assert len(lines) == 1
        assert lines[0]["truncated"] is True
        document = bodies[0]["messages"][1]["content"].split("<Document>: ", 1)[1]
        assert document == "x" * 8000
    finally:
        server.shutdown()


def test_other_events_are_ignored(tmp_path: Path) -> None:
    env = hook_env(tmp_path, closed_port_url())
    event = {
        "hook_event_name": "session_start",
        "session_id": SESSION,
        "cwd": "/repo",
        "source": "startup",
    }
    result = run_hook(event, env)
    assert result.returncode == 0
    assert result.stdout == ""
    assert not scores_file(tmp_path).exists()


def test_a_hosted_scorer_is_read_from_its_text_with_its_key(tmp_path: Path) -> None:
    server, bodies = make_server(reply={"choices": [{"message": {"content": "No."}}]})
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/v1/chat/completions"
        config_dir = tmp_path / "mistty-hub" / "mistty-advisor"
        config_dir.mkdir(parents=True)
        (config_dir / "config-tables.json").write_text(
            json.dumps({
                "advisor": {
                    "url": url,
                    "model": "hosted-model",
                    "api_key_env_var": "ADVISOR_TEST_KEY",
                    "logprobs": False,
                }
            }),
            encoding="utf-8",
        )
        env = {**hook_env(tmp_path, None), "ADVISOR_TEST_KEY": "test-key"}
        result = run_hook(post_tool_event(), env)
        assert result.returncode == 0
        lines = wait_for_lines(scores_file(tmp_path))
        assert lines[0]["kind"] == "advisor-score"
        assert lines[0]["answer"] == "no"
        assert lines[0]["yes_logprob"] is None
        assert bodies[0]["_authorization"] == "Bearer test-key"
        assert "logprobs" not in bodies[0]
        assert bodies[0]["max_tokens"] == HOSTED_MAX_TOKENS
        assert "ordinary content" in bodies[0]["messages"][0]["content"]
    finally:
        server.shutdown()


def test_a_local_scorer_gets_no_key(tmp_path: Path) -> None:
    server, bodies = make_server()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/v1/chat/completions"
        env = {**hook_env(tmp_path, url), "ADVISOR_TEST_KEY": "test-key"}
        result = run_hook(post_tool_event(), env)
        assert result.returncode == 0
        wait_for_lines(scores_file(tmp_path))
        assert bodies[0]["_authorization"] is None
        assert bodies[0]["logprobs"] is True
    finally:
        server.shutdown()
