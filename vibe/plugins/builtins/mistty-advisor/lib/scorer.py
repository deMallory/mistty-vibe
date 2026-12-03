"""Detached scorer: POST the content to the local scorer server, append one line.

The hook spawns this script with the payload on stdin, in its own session, so
the hook returns at once. The score (or the miss) lands as one JSON line in the
side log under the session home. Never raises: a server that is down, slow or
answering garbage is a miss line, not an error. Stdlib only.
"""

from __future__ import annotations

from datetime import UTC, datetime
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit
import urllib.request

# Vibe digests the installed folder; a __pycache__ written into it breaks the pin.
sys.dont_write_bytecode = True

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_shared"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from policies import POLICIES, SYDD_SYSTEM_PROMPT, Policy  # noqa: E402
from store_root import store_root  # noqa: E402

DEFAULT_TIMEOUT_S = 30.0

_YES_TOKENS = frozenset({"yes", "yes.", '"yes"', "'yes'"})
_NO_TOKENS = frozenset({"no", "no.", '"no"', "'no'"})
_SAFE = re.compile(r"[^A-Za-z0-9_.-]")
# The scorer server is local; ambient proxy variables must not reroute it.
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def advisor_root() -> Path:
    return store_root("mistty-advisor")


def scores_path(session_id: str) -> Path:
    safe = _SAFE.sub("_", session_id) or "session"
    return advisor_root() / "scores" / f"{safe}.jsonl"


def load_config() -> dict:
    try:
        data = json.loads((advisor_root() / "config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def scorer_url(config: dict) -> tuple[str | None, str]:
    """The URL and, when there is none, the miss reason. No default host."""
    raw = os.environ.get("MISTTY_ADVISOR_URL") or config.get("url")
    if not isinstance(raw, str) or not raw:
        return None, "no-url"
    parts = urlsplit(raw)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        return None, "invalid-url"
    return raw, ""


def score_document(
    url: str, model: str | None, timeout: float, policy: Policy, document: str
) -> dict:
    payload: dict = {
        "messages": [
            {"role": "system", "content": SYDD_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    f"<Instruct>: {policy.instruct}\n\n"
                    f"<Query>: {policy.query}\n\n"
                    f"<Document>: {document}"
                ),
            },
        ],
        "max_tokens": 1,
        "temperature": 0.0,
        "logprobs": True,
        "top_logprobs": 20,
    }
    if model:
        payload["model"] = model
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with _OPENER.open(request, timeout=timeout) as response:
        body = json.loads(response.read().decode("utf-8"))
    top_logprobs = body["choices"][0]["logprobs"]["content"][0]["top_logprobs"]
    yes_logprob: float | None = None
    no_logprob: float | None = None
    for entry in top_logprobs:
        token = str(entry["token"]).strip().lower()
        logprob = float(entry["logprob"])
        if token in _YES_TOKENS and (yes_logprob is None or logprob > yes_logprob):
            yes_logprob = logprob
        elif token in _NO_TOKENS and (no_logprob is None or logprob > no_logprob):
            no_logprob = logprob
    if yes_logprob is not None and (no_logprob is None or yes_logprob > no_logprob):
        answer = "yes"
    elif no_logprob is not None and (yes_logprob is None or no_logprob > yes_logprob):
        answer = "no"
    else:
        answer = "none"
    return {"answer": answer, "yes_logprob": yes_logprob, "no_logprob": no_logprob}


def append_line(session_id: str, line: dict) -> None:
    path = scores_path(session_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(line) + "\n")


def main() -> None:
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return
    if not isinstance(payload, dict):
        return
    session_id = payload.get("session_id")
    policy = POLICIES.get(str(payload.get("policy")))
    text = payload.get("text")
    if (
        not isinstance(session_id, str)
        or not session_id
        or policy is None
        or not isinstance(text, str)
        or not text
    ):
        return
    base: dict = {
        "target": payload.get("target"),
        "policy": policy.name,
        "timestamp": datetime.now(tz=UTC).isoformat(),
    }
    for key in ("tool_name", "tool_call_id", "tool_status"):
        if isinstance(payload.get(key), str):
            base[key] = payload[key]
    config = load_config()
    url, reason = scorer_url(config)
    if url is None:
        append_line(session_id, {"kind": "advisor-miss", "reason": reason, **base})
        return
    model = config.get("model")
    model = model if isinstance(model, str) and model else None
    timeout = config.get("timeout_s")
    timeout = float(timeout) if isinstance(timeout, (int, float)) else DEFAULT_TIMEOUT_S
    try:
        result = score_document(url, model, timeout, policy, text)
    except Exception:
        append_line(
            session_id,
            {
                "kind": "advisor-miss",
                "reason": "server-off",
                "truncated": bool(payload.get("truncated")),
                **base,
            },
        )
        return
    append_line(
        session_id,
        {
            "kind": "advisor-score",
            "truncated": bool(payload.get("truncated")),
            **result,
            **base,
        },
    )


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # Detached and silent: the scorer never propagates a failure anywhere.
        pass
