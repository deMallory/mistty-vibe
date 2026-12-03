from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import socket
from threading import Thread
from typing import Any

import httpx2
import pytest

_PROVIDER = "https://api.mistral.ai"


def test_the_guard_blocks_a_non_loopback_connection() -> None:
    with pytest.raises(OSError, match="api\\.mistral\\.ai"):
        socket.create_connection(("api.mistral.ai", 443), timeout=5)


def test_the_guard_names_the_host_on_a_raw_socket_connect() -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        with pytest.raises(OSError, match="example\\.com"):
            sock.connect(("example.com", 443))
    finally:
        sock.close()


def test_the_guard_blocks_dns_for_a_remote_name() -> None:
    with pytest.raises(OSError, match="api\\.mistral\\.ai"):
        socket.getaddrinfo("api.mistral.ai", 443)


@pytest.mark.asyncio
async def test_a_real_provider_http_call_fails_loudly_naming_the_host() -> None:
    async with httpx2.AsyncClient() as client:
        with pytest.raises(Exception, match="api\\.mistral\\.ai"):
            await client.post(f"{_PROVIDER}/v1/models", json={})


@pytest.mark.asyncio
async def test_an_unmocked_chat_completion_gets_a_canned_streamed_answer() -> None:
    async with httpx2.AsyncClient() as client:
        response = await client.post(
            f"{_PROVIDER}/v1/chat/completions",
            json={"stream": True, "messages": [{"role": "user", "content": "hi"}]},
        )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert b"data: " in response.content and b"[DONE]" in response.content


@pytest.mark.asyncio
async def test_an_unmocked_chat_completion_gets_a_canned_json_answer() -> None:
    async with httpx2.AsyncClient() as client:
        response = await client.post(
            f"{_PROVIDER}/v1/chat/completions",
            json={"stream": False, "messages": [{"role": "user", "content": "hi"}]},
        )
    assert response.status_code == 200
    assert response.json()["choices"][0]["message"]["content"] == "Answer"


@pytest.mark.asyncio
async def test_an_unlisted_test_provider_completion_fails_loudly() -> None:
    # This test is not in the conftest's canned-completion list, so its
    # completion call must fail with host and path named, not get a fake.
    async with httpx2.AsyncClient() as client:
        with pytest.raises(Exception, match=r"api\.mistral\.ai/v1/chat/completions"):
            await client.post(
                f"{_PROVIDER}/v1/chat/completions",
                json={"stream": True, "messages": [{"role": "user", "content": "hi"}]},
            )


def test_loopback_tcp_and_unix_sockets_still_work(tmp_path: Any) -> None:
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    port = server.getsockname()[1]
    with socket.create_connection(("127.0.0.1", port), timeout=5) as client:
        conn, _ = server.accept()
        with conn:
            client.sendall(b"ping")
            assert conn.recv(4) == b"ping"
    server.close()

    # A short path: AF_UNIX rejects paths over 104 bytes, and the test's cwd
    # is a tmp dir, so the socket goes in a short OS temp dir, removed after.
    import shutil
    import tempfile

    temp_dir = tempfile.mkdtemp(prefix="g")
    path = f"{temp_dir}/s.sock"
    unix_server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    unix_server.bind(path)
    unix_server.listen(1)
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.connect(path)
            conn, _ = unix_server.accept()
            with conn:
                client.sendall(b"ping")
                assert conn.recv(4) == b"ping"
    finally:
        unix_server.close()
        shutil.rmtree(temp_dir, ignore_errors=True)

    assert socket.getaddrinfo("localhost", 80)


@pytest.mark.asyncio
async def test_loopback_http_still_passes_through() -> None:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            body = json.dumps({"ok": True}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        async with httpx2.AsyncClient() as client:
            response = await client.get(f"http://127.0.0.1:{server.server_port}/")
        assert response.status_code == 200
        assert response.json() == {"ok": True}
    finally:
        server.shutdown()
        thread.join(timeout=5)
