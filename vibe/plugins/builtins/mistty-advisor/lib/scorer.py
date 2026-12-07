"""Detached scorer: POST the content to the scorer endpoint, append one line.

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

from api_key import api_key  # noqa: E402
from config_tables import config_table  # noqa: E402
from policies import (  # noqa: E402
    HOSTED_SYSTEM_PROMPT,
    POLICIES,
    SYDD_SYSTEM_PROMPT,
    Policy,
)
from store_root import store_root  # noqa: E402

PLUGIN_NAME = "mistty-advisor"
# The config.toml table this plugin owns, restoring MISTTy 2.x: url, model and
# timeout, in the person's own config instead of the plugin's private file;
# api_key_env_var and logprobs (false for a hosted model) reach a hosted one.
ADVISOR_TABLE = "advisor"

DEFAULT_TIMEOUT_S = 30.0

_YES_TOKENS = frozenset({"yes", "yes.", '"yes"', "'yes'"})
_NO_TOKENS = frozenset({"no", "no.", '"no"', "'no'"})
_SAFE = re.compile(r"[^A-Za-z0-9_.-]")
_YES_NO_WORD = re.compile(r"\b(yes|no)\b")

# Ambient proxy variables must not reroute the scorer.
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def advisor_root() -> Path:
    return store_root("mistty-advisor")


def scores_path(session_id: str) -> Path:
    safe = _SAFE.sub("_", session_id) or "session"
    return advisor_root() / "scores" / f"{safe}.jsonl"


def load_config() -> dict:
    """What the scorer runs with: config.toml's [advisor] over config.json.

    `url` and `model` are strings, and `timeout` in seconds is the plugin's
    `timeout_s`. A key the table leaves out keeps the value config.json sets, so
    a person with no table keeps the behavior they had.
    """
    try:
        data = json.loads((advisor_root() / "config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    config = dict(data) if isinstance(data, dict) else {}
    table = config_table(PLUGIN_NAME, ADVISOR_TABLE)
    for key in ("url", "model", "api_key_env_var"):
        value = table.get(key)
        if isinstance(value, str) and value:
            config[key] = value
    if isinstance(table.get("logprobs"), bool):
        config["logprobs"] = table["logprobs"]
    timeout = table.get("timeout")
    if isinstance(timeout, (int, float)) and not isinstance(timeout, bool):
        config["timeout_s"] = float(timeout)
    return config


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
    url: str,
    model: str | None,
    timeout: float,
    policy: Policy,
    document: str,
    *,
    key: str | None = None,
    logprobs: bool = True,
) -> dict:
    """Score one document. With ``logprobs`` the answer comes from one token's
    top logprobs; without, as a hosted API needs, from a three-token reply, and
    both logprobs stay None.
    """
    payload: dict = {
        "messages": [
            {
                "role": "system",
                "content": SYDD_SYSTEM_PROMPT if logprobs else HOSTED_SYSTEM_PROMPT,
            },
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
    }
    if logprobs:
        payload.update({"logprobs": True, "top_logprobs": 20})
    else:
        payload["max_tokens"] = 3
    if model:
        payload["model"] = model
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    request = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST"
    )
    with _OPENER.open(request, timeout=timeout) as response:
        body = json.loads(response.read().decode("utf-8"))
    if not logprobs:
        content = body["choices"][0]["message"]["content"]
        found = (
            _YES_NO_WORD.search(content.lower()) if isinstance(content, str) else None
        )
        answer = found.group(1) if found else "none"
        return {"answer": answer, "yes_logprob": None, "no_logprob": None}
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
        key_var = config.get("api_key_env_var")
        result = score_document(
            url,
            model,
            timeout,
            policy,
            text,
            key=api_key(key_var if isinstance(key_var, str) else None),
            logprobs=config.get("logprobs") is not False,
        )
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
