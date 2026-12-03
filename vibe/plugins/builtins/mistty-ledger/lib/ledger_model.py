"""The ledger model call: one OpenAI-compatible chat completion. Stdlib only.

The endpoint comes from plugin config (or MISTTY_LEDGER_URL); nothing here
knows a host. Any failure raises, and the caller treats it as "no entry",
never as a broken turn.
"""

from __future__ import annotations

import json
import urllib.request


def chat_complete(*, url: str, model: str, prompt: str, timeout_s: float) -> str:
    """One non-streaming chat completion against the configured endpoint."""
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0,
    }).encode("utf-8")
    request = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"}, method="POST"
    )
    with urllib.request.urlopen(request, timeout=timeout_s) as response:
        payload = json.loads(response.read().decode("utf-8"))
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        raise ValueError("ledger endpoint returned no choices")
    content = choices[0].get("message", {}).get("content")
    return content if isinstance(content, str) else ""
