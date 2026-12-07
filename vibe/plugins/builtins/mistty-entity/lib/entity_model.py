"""The entity model call: one OpenAI-compatible chat completion. Stdlib only.

The endpoint comes from plugin config (or MISTTY_ENTITY_URL); nothing here
knows a host. The reply is capped at MAX_TOKENS and sampled at temperature 0,
so one turn costs one bounded call. Any failure raises, and the caller records
it as a fallback and lets the turn finish.
"""

from __future__ import annotations

import json
import urllib.request

MAX_TOKENS = 512


def chat_complete(
    *, url: str, name: str, prompt: str, timeout_s: float, api_key: str | None = None
) -> str:
    """One non-streaming chat completion against the configured endpoint."""
    body = json.dumps({
        "model": name,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0,
        "max_tokens": MAX_TOKENS,
    }).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=timeout_s) as response:
        payload = json.loads(response.read().decode("utf-8"))
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        raise ValueError("entity endpoint returned no choices")
    content = choices[0].get("message", {}).get("content")
    return content if isinstance(content, str) else ""
