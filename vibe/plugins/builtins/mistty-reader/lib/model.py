"""One chat completion against the configured endpoint. Stdlib only.

The endpoint comes from plugin config and nothing here knows a host. Ambient
proxy variables must not reroute the call, so the opener ignores proxies. Every
failure becomes a `CallFailed` carrying one reason word, so the caller records
the outcome and a turn never sees an error.

The usage block is kept: the cost kill line prices one call from it, and the
ledger's call, which returns text only, is not enough for that.
"""

from __future__ import annotations

import json
from typing import Any
import urllib.error
import urllib.request

# Ambient proxy variables must not reroute the reader's call.
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class CallFailed(Exception):
    """One failed call, with the word the call log records."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _usage(payload: dict[str, Any]) -> tuple[int, int]:
    usage = payload.get("usage")
    if not isinstance(usage, dict):
        return 0, 0
    prompt = usage.get("prompt_tokens")
    completion = usage.get("completion_tokens")
    return (
        prompt if isinstance(prompt, int) and not isinstance(prompt, bool) else 0,
        completion
        if isinstance(completion, int) and not isinstance(completion, bool)
        else 0,
    )


def chat_complete(
    *,
    url: str,
    model: str,
    system: str,
    prompt: str,
    timeout_s: float,
    max_tokens: int,
    response_format: dict[str, Any] | None = None,
    api_key: str | None = None,
) -> tuple[str, int, int]:
    """One non-streaming completion: the content and the two token counts."""
    body: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0,
        "max_tokens": max_tokens,
    }
    if response_format is not None:
        body["response_format"] = response_format
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST"
    )
    try:
        with _OPENER.open(request, timeout=timeout_s) as response:
            raw = response.read()
    except urllib.error.HTTPError as error:
        raise CallFailed(f"http_{error.code}") from error
    except (TimeoutError, OSError) as error:
        # A connect-phase timeout arrives as URLError around socket.timeout,
        # which is an OSError and not a TimeoutError: check the reason too.
        reason = (
            "timeout"
            if isinstance(error, TimeoutError)
            or isinstance(getattr(error, "reason", None), TimeoutError)
            else "unreachable"
        )
        raise CallFailed(reason) from error
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as error:
        raise CallFailed("bad_body") from error
    if not isinstance(payload, dict):
        raise CallFailed("bad_body")
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise CallFailed("bad_body")
    message = choices[0].get("message")
    content = message.get("content") if isinstance(message, dict) else None
    prompt_tokens, completion_tokens = _usage(payload)
    return (
        (content if isinstance(content, str) else ""),
        prompt_tokens,
        completion_tokens,
    )
