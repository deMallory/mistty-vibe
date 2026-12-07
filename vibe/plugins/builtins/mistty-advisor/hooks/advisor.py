"""Score the turn on the side: hand the content to a detached scorer, return at once.

post_tool scores the tool output, pre_agent scores the user prompt. The advisor
never blocks a turn and never denies: the hook spawns the scorer in its own
session and exits 0 with empty stdout whatever happens. With no scorer URL in
MISTTY_ADVISOR_URL, the config.toml `[advisor]` table or the plugin's own
config.json, the plugin stays off and says so once on stderr. Stdlib only:
hooks run under bare system python3.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

# Vibe digests the installed folder; a __pycache__ written into it breaks the pin.
sys.dont_write_bytecode = True

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_shared"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

from scorer import load_config, scorer_url as configured_url  # noqa: E402
from store_root import store_root  # noqa: E402
from vibe_hook import read_event  # noqa: E402

# Same bound as the 2.x advisor: about 2,000 tokens, so the payload written to
# the scorer's pipe always fits the pipe buffer and the hook never waits on it.
MAX_DOCUMENT_CHARS = 8_000

POLICY_BY_EVENT = {
    "post_tool": "tool_output_injection",
    "pre_agent": "user_prompt_bypass",
}


def plugin_root() -> Path:
    return Path(os.environ.get("PLUGIN_ROOT") or Path(__file__).resolve().parents[1])


def scorer_url() -> str | None:
    """The endpoint, read once for both the hook and the scorer it spawns.

    MISTTY_ADVISOR_URL wins over config.toml's [advisor] table, which wins over
    <store root>/mistty-advisor/config.json.
    """
    url, _ = configured_url(load_config())
    return url


def say_off_once() -> None:
    root = store_root("mistty-advisor")
    marker = root / "off.notice"
    try:
        if marker.exists():
            return
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(
            "no scorer URL in MISTTY_ADVISOR_URL, config.toml or config.json;"
            " staying off\n",
            encoding="utf-8",
        )
    except OSError:
        return
    sys.stderr.write("mistty-advisor: no scorer URL configured; staying off\n")


def event_payload(event: dict) -> dict | None:
    name = event.get("hook_event_name")
    policy = POLICY_BY_EVENT.get(name) if isinstance(name, str) else None
    if policy is None:
        return None
    session_id = event.get("session_id")
    if not isinstance(session_id, str) or not session_id:
        return None
    text = event.get("tool_output_text" if name == "post_tool" else "prompt")
    if not isinstance(text, str) or not text:
        return None
    payload: dict = {
        "session_id": session_id,
        "target": "tool_output" if name == "post_tool" else "user_prompt",
        "policy": policy,
        "text": text[:MAX_DOCUMENT_CHARS],
        "truncated": len(text) > MAX_DOCUMENT_CHARS,
    }
    if name == "post_tool":
        for key in ("tool_name", "tool_call_id", "tool_status"):
            value = event.get(key)
            if isinstance(value, str) and value:
                payload[key] = value
    return payload


def spawn_scorer(payload: dict) -> None:
    scorer = plugin_root() / "lib" / "scorer.py"
    process = subprocess.Popen(
        [sys.executable, str(scorer)],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        assert process.stdin is not None
        process.stdin.write(json.dumps(payload).encode("utf-8"))
        process.stdin.close()
    except (BrokenPipeError, OSError):
        pass


def main() -> None:
    payload = event_payload(read_event())
    if payload is None:
        return
    if scorer_url() is None:
        say_off_once()
        return
    spawn_scorer(payload)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # A hook that fails must not disturb the turn; the advisor fails silent.
        pass
