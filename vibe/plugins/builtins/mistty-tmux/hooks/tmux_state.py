"""Show the session's agent state in its tmux pane.

Sets the pane options @mistty_state (working, blocked or idle) and
@mistty_resume through the tmux binary, so a pane-border-format can show
them. @mistty_resume holds `vibe --resume <session id>`. Session end unsets
both options.

Guards: outside tmux (no TMUX or no TMUX_PANE in env) the hook exits at once
and never calls tmux; a subagent never writes the pane. Any failure exits 0
with empty stdout, so a pane update can never disturb a turn.
"""

from __future__ import annotations

from contextlib import suppress
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import traceback
from typing import NamedTuple

TMUX_TIMEOUT_S = 1
SAFE_SESSION_ID = re.compile(r"^[A-Za-z0-9._-]+$")


class Event(NamedTuple):
    """The hook event, read once: downstream code never touches the raw dict."""

    name: str | None
    session_id: str | None
    is_root: bool
    notification_type: str | None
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
        reason=text("reason"),
    )


def state_file(pane_id: str) -> Path:
    home = Path(os.environ.get("VIBE_HOME") or Path.home() / ".vibe").expanduser()
    safe_pane = re.sub(r"[^A-Za-z0-9._-]", "_", pane_id)
    return home / "mistty-hub" / "mistty-tmux" / f"{safe_pane}.json"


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


def tmux(args: list[str]) -> None:
    with suppress(OSError, subprocess.SubprocessError):
        subprocess.run(
            ["tmux", *args],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=TMUX_TIMEOUT_S,
            check=False,
        )


def set_option(pane_id: str, name: str, value: str) -> None:
    tmux(["set-option", "-p", "-t", pane_id, name, value])


def unset_option(pane_id: str, name: str) -> None:
    tmux(["set-option", "-p", "-u", "-t", pane_id, name])


def set_state(pane_id: str, state: dict[str, object], agent_state: str) -> None:
    set_option(pane_id, "@mistty_state", agent_state)
    state["status"] = agent_state


def handle_pre_agent(pane_id: str, state: dict[str, object], event: Event) -> bool:
    set_state(pane_id, state, "working")
    if event.session_id and SAFE_SESSION_ID.match(event.session_id):
        set_option(pane_id, "@mistty_resume", f"vibe --resume {event.session_id}")
    return True


def handle_post_tool(pane_id: str, state: dict[str, object], event: Event) -> bool:
    # The only sign an approval or question was answered: the tool ran.
    if state.get("status") != "blocked":
        return False
    set_state(pane_id, state, "working")
    return True


def handle_notification(pane_id: str, state: dict[str, object], event: Event) -> bool:
    if event.notification_type in {"approval_requested", "question_asked"}:
        set_state(pane_id, state, "blocked")
        return True
    if event.notification_type in {"turn_completed", "turn_failed"}:
        set_state(pane_id, state, "idle")
        return True
    return False


def handle_session_end(pane_id: str, state: dict[str, object], event: Event) -> bool:
    if event.reason != "exit":
        return False
    unset_option(pane_id, "@mistty_state")
    unset_option(pane_id, "@mistty_resume")
    state.pop("status", None)
    return True


_HANDLERS = {
    "pre_agent": handle_pre_agent,
    "post_tool": handle_post_tool,
    "notification": handle_notification,
    "session_end": handle_session_end,
}


def main() -> None:
    if not os.environ.get("TMUX") or not os.environ.get("TMUX_PANE"):
        return
    pane_id = os.environ["TMUX_PANE"]
    try:
        event = parse_event(json.load(sys.stdin))
    except ValueError:
        return
    if event is None or not event.is_root:
        return
    handler = _HANDLERS.get(event.name or "")
    if handler is None:
        return
    path = state_file(pane_id)
    state = load_state(path)
    if handler(pane_id, state, event):
        save_state(path, state)


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001 - a pane update must never fail a turn
        traceback.print_exc(file=sys.stderr)
