"""Report the session's agent state to its herdr pane.

Follows the herdr self-report contract: `herdr pane report-agent` with a
state of working, blocked or idle, the argv that resumes the session, and
`herdr pane release-agent` when the user quits.

Each hook call is a fresh process, so the pane's last report lives in a small
state file keyed by pane id. PLUGIN_DATA cannot hold it: it is per session,
and a subagent gets its own.

A report must never disturb a turn: every failure exits 0 with empty stdout.
"""

from __future__ import annotations

from contextlib import suppress
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import traceback
from typing import NamedTuple

SOURCE = "mistty"
AGENT = "vibe"
REPORT_TIMEOUT_S = 1.0
# herdr rejects resume argv holding apostrophes or control characters.
SAFE_SESSION_ID = re.compile(r"^[A-Za-z0-9._-]+$")


class Event(NamedTuple):
    """The hook event, read once: downstream code never touches the raw dict."""

    name: str | None
    session_id: str | None
    is_root: bool
    notification_type: str | None
    message: str | None
    reason: str | None


def parse_event(raw: object) -> Event | None:
    if not isinstance(raw, dict):
        return None

    def text(key: str) -> str | None:
        value = raw.get(key)
        return value if isinstance(value, str) else None

    return Event(
        name=text("hook_event_name"),
        session_id=text("session_id"),
        # Any truthy parent session id, whatever its type, still counts as a parent.
        is_root=not raw.get("parent_session_id"),
        notification_type=text("notification_type"),
        message=text("message"),
        reason=text("reason"),
    )


def state_file(pane_id: str) -> Path:
    home = Path(os.environ.get("VIBE_HOME") or Path.home() / ".vibe").expanduser()
    safe_pane = re.sub(r"[^A-Za-z0-9._-]", "_", pane_id)
    return home / "mistty-hub" / "herdr" / f"{safe_pane}.json"


def load_state(path: Path) -> dict[str, object]:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_state(path: Path, state: dict[str, object]) -> None:
    with suppress(OSError):
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state))
        tmp.replace(path)


def next_seq(state: dict[str, object]) -> int:
    # Time based, so it keeps rising across sessions and restarts.
    last = state.get("seq")
    now_ms = time.time_ns() // 1_000_000
    seq = max(last + 1 if isinstance(last, int) else 1, now_ms)
    state["seq"] = seq
    return seq


def run(argv: list[str]) -> None:
    with suppress(OSError, subprocess.SubprocessError):
        subprocess.run(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=REPORT_TIMEOUT_S,
            check=False,
        )


def report(
    bin_path: str,
    pane_id: str,
    state: dict[str, object],
    agent_state: str,
    *,
    message: str | None = None,
    session_id: str | None = None,
) -> None:
    argv = [
        bin_path,
        "pane",
        "report-agent",
        pane_id,
        "--source",
        SOURCE,
        "--agent",
        AGENT,
        "--state",
        agent_state,
        "--seq",
        str(next_seq(state)),
    ]
    if message:
        argv += ["--message", message]
    if (
        session_id
        and session_id != state.get("resume_session_id")
        and SAFE_SESSION_ID.match(session_id)
    ):
        state["resume_session_id"] = session_id
        argv += ["--agent-session-id", session_id, "--", "vibe", "--resume", session_id]
    state["status"] = agent_state
    run(argv)


def release(bin_path: str, pane_id: str, state: dict[str, object]) -> None:
    run([
        bin_path,
        "pane",
        "release-agent",
        pane_id,
        "--source",
        SOURCE,
        "--agent",
        AGENT,
        "--seq",
        str(next_seq(state)),
    ])
    state.pop("status", None)
    state.pop("resume_session_id", None)


def handle_pre_agent(
    bin_path: str, pane_id: str, state: dict[str, object], event: Event
) -> bool:
    # Only the root session moves the pane between working and idle; a
    # subagent's turns end inside its parent's turn.
    if not event.is_root:
        return False
    report(bin_path, pane_id, state, "working", session_id=event.session_id)
    return True


def handle_post_tool(
    bin_path: str, pane_id: str, state: dict[str, object], event: Event
) -> bool:
    # The only sign an approval or question was answered: the tool ran.
    if state.get("status") != "blocked":
        return False
    report(bin_path, pane_id, state, "working")
    return True


def handle_notification(
    bin_path: str, pane_id: str, state: dict[str, object], event: Event
) -> bool:
    if event.notification_type in {"approval_requested", "question_asked"}:
        # A subagent's ask blocks the user as much as the root's.
        report(bin_path, pane_id, state, "blocked", message=event.message)
        return True
    if event.notification_type in {"turn_completed", "turn_failed"} and event.is_root:
        report(bin_path, pane_id, state, "idle")
        return True
    return False


def handle_session_end(
    bin_path: str, pane_id: str, state: dict[str, object], event: Event
) -> bool:
    if not event.is_root or event.reason != "exit":
        return False
    release(bin_path, pane_id, state)
    return True


_HANDLERS = {
    "pre_agent": handle_pre_agent,
    "post_tool": handle_post_tool,
    "notification": handle_notification,
    "session_end": handle_session_end,
}


def main() -> None:
    if os.environ.get("HERDR_ENV") != "1":
        return
    bin_path = os.environ.get("HERDR_BIN_PATH")
    pane_id = os.environ.get("HERDR_PANE_ID")
    if not bin_path or not pane_id:
        return
    try:
        event = parse_event(json.load(sys.stdin))
    except ValueError:
        return
    if event is None:
        return
    handler = _HANDLERS.get(event.name or "")
    if handler is None:
        return
    path = state_file(pane_id)
    state = load_state(path)
    if handler(bin_path, pane_id, state, event):
        save_state(path, state)


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001 - a report must never fail a turn
        traceback.print_exc(file=sys.stderr)
