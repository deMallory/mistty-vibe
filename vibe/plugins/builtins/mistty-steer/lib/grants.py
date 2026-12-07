"""The per-session grant: one record per target session, eight hours long.

A grant is read from the file on every check and never held in memory, so a
revoke lands on the next steer and a restart carries nothing. A missing,
unreadable or malformed file is no grant at all: the plugin fails closed. A
write is a temp file plus a rename, so a concurrent reader never sees half a
file.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import secrets

from paths import DIR_MODE, grants_path

TTL_MS = 8 * 60 * 60 * 1000
SCHEMA = 1
FILE_MODE = 0o600


@dataclass(frozen=True)
class Grant:
    """One live-or-lapsed grant; `live` is the only question a steer asks."""

    session_id: str
    grant_id: str
    granted_ms: int
    expires_ms: int

    def is_live(self, now_ms: int) -> bool:
        return self.expires_ms > now_ms


def load(store: Path) -> dict[str, Grant]:
    """Every grant in the file; a broken file or a broken record is dropped."""
    try:
        raw = json.loads(grants_path(store).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict) or raw.get("schema") != SCHEMA:
        return {}
    entries = raw.get("grants")
    if not isinstance(entries, dict):
        return {}
    found: dict[str, Grant] = {}
    for session_id, entry in entries.items():
        grant = _read_one(session_id, entry)
        if grant is not None:
            found[session_id] = grant
    return found


def _read_one(session_id: object, entry: object) -> Grant | None:
    if not isinstance(session_id, str) or not isinstance(entry, dict):
        return None
    granted = entry.get("granted_ms")
    expires = entry.get("expires_ms")
    grant_id = entry.get("grant_id")
    if not isinstance(granted, int) or not isinstance(expires, int):
        return None
    if not isinstance(grant_id, str):
        return None
    return Grant(
        session_id=session_id, grant_id=grant_id, granted_ms=granted, expires_ms=expires
    )


def live_for(store: Path, session_id: str, now_ms: int) -> Grant | None:
    """The target's grant when it is still live, else None."""
    grant = load(store).get(session_id)
    return grant if grant is not None and grant.is_live(now_ms) else None


def grant(store: Path, session_id: str, now_ms: int) -> Grant:
    """Give one target a fresh grant; a second grant replaces the first."""
    grants = {key: value for key, value in load(store).items() if value.is_live(now_ms)}
    granted = Grant(
        session_id=session_id,
        grant_id=secrets.token_hex(8),
        granted_ms=now_ms,
        expires_ms=now_ms + TTL_MS,
    )
    grants[session_id] = granted
    _write(store, grants)
    return granted


def revoke(store: Path, session_id: str) -> bool:
    """Remove one target's grant; True when there was a record to remove."""
    grants = load(store)
    if session_id not in grants:
        return False
    del grants[session_id]
    _write(store, grants)
    return True


def _write(store: Path, grants: dict[str, Grant]) -> None:
    """All of them at once, by a temp file and a rename."""
    path = grants_path(store)
    path.parent.mkdir(parents=True, mode=DIR_MODE, exist_ok=True)
    payload = {
        "schema": SCHEMA,
        "grants": {
            session_id: {
                "grant_id": grant.grant_id,
                "granted_ms": grant.granted_ms,
                "expires_ms": grant.expires_ms,
            }
            for session_id, grant in grants.items()
        },
    }
    temp = path.with_name(f"{path.name}.tmp")
    try:
        temp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        os.chmod(temp, FILE_MODE)
        os.replace(temp, path)
    except OSError:
        temp.unlink(missing_ok=True)
        raise
