"""Roles, nudge counters and the audit log, all under the state dir.

roles.json maps a session id to "orchestrator" or "worker" (the CLI writes it).
state.json holds the per sender-target nudge counters of K3. audit.jsonl gets
one JSON line per deny, warn and internal error, appended with a single write
on an O_APPEND descriptor so parallel sessions never interleave a line. No
line ever carries tool input, file contents or command text.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import time
from typing import Any

from paths import DIR_MODE, audit_path, roles_path, state_path

SCHEMA = 1
ROLES = frozenset({"orchestrator", "worker"})


def _read_json(path: Path) -> dict[str, Any]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, mode=DIR_MODE, exist_ok=True)
    temp = path.with_name(f"{path.name}.tmp")
    try:
        temp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        os.chmod(temp, 0o600)
        os.replace(temp, path)
    except OSError:
        temp.unlink(missing_ok=True)
        raise


def load_roles() -> dict[str, str]:
    """session id -> role, from roles.json; broken entries are dropped."""
    raw = _read_json(roles_path())
    entries = raw.get("roles")
    if not isinstance(entries, dict):
        return {}
    return {
        key: value
        for key, value in entries.items()
        if isinstance(key, str) and isinstance(value, str) and value in ROLES
    }


def set_role(session_id: str, role: str) -> None:
    roles = load_roles()
    roles[session_id] = role
    _write_json(roles_path(), {"schema": SCHEMA, "roles": roles})


def unset_role(session_id: str) -> bool:
    roles = load_roles()
    if session_id not in roles:
        return False
    del roles[session_id]
    _write_json(roles_path(), {"schema": SCHEMA, "roles": roles})
    return True


def role_of(session_id: str | None) -> str | None:
    """The session's role: the hook process env first, then roles.json."""
    env_role = os.environ.get("MISTTY_ROLE")
    if env_role in ROLES:
        return env_role
    if session_id is None:
        return None
    return load_roles().get(session_id)


def load_state() -> dict[str, Any]:
    raw = _read_json(state_path())
    if raw.get("schema") != SCHEMA:
        return {"schema": SCHEMA, "nudges": {}}
    nudges = raw.get("nudges")
    if not isinstance(nudges, dict):
        nudges = {}
    return {"schema": SCHEMA, "nudges": nudges}


def save_state(state: dict[str, Any]) -> None:
    _write_json(state_path(), state)


def nudge_key(sender: str, target: str) -> str:
    return f"{sender}|{target}"


def bump_nudge(sender: str, target: str, now_ms: int, window_ms: int) -> int:
    """One more consecutive nudge at the target; returns the new count.

    A counter older than the rule's window starts over, so a nudge loop that
    stopped for hours does not count against the next one.
    """
    state = load_state()
    nudges = state["nudges"]
    entry = nudges.get(nudge_key(sender, target))
    count = 0
    if isinstance(entry, dict) and isinstance(entry.get("count"), int):
        updated = entry.get("updated_ms")
        if isinstance(updated, int) and now_ms - updated <= window_ms:
            count = entry["count"]
    count += 1
    nudges[nudge_key(sender, target)] = {"count": count, "updated_ms": now_ms}
    save_state(state)
    return count


def reset_nudge(sender: str, target: str) -> None:
    """A fresh dispatch to the target clears its nudge counter."""
    state = load_state()
    if state["nudges"].pop(nudge_key(sender, target), None) is not None:
        save_state(state)


def iso_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def audit(
    *,
    harness: str,
    session_id: str | None,
    rule_id: str,
    severity: str,
    tool_name: str,
    cwd: str,
    role: str | None = None,
) -> None:
    """One audit line, appended atomically; never any input contents."""
    line = {
        "ts": iso_now(),
        "harness": harness,
        "session_id": session_id,
        "rule_id": rule_id,
        "severity": severity,
        "tool_name": tool_name,
        "cwd": cwd,
    }
    if role is not None:
        line["role"] = role
    payload = json.dumps(line, separators=(",", ":")) + "\n"
    try:
        path = audit_path()
        path.parent.mkdir(parents=True, mode=DIR_MODE, exist_ok=True)
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.write(descriptor, payload.encode("utf-8"))
        finally:
            os.close(descriptor)
    except OSError:
        pass


def read_audit() -> list[dict[str, Any]]:
    """Every audit line that parses; a torn line is skipped, not fatal."""
    try:
        text = audit_path().read_text(encoding="utf-8")
    except OSError:
        return []
    lines: list[dict[str, Any]] = []
    for raw in text.splitlines():
        try:
            line = json.loads(raw)
        except ValueError:
            continue
        if isinstance(line, dict):
            lines.append(line)
    return lines
