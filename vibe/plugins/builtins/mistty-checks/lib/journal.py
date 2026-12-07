"""The session journal, read for the approvals one turn asked for.

The ask is in no hook event: the app server writes it to the session's journal
under `<home>/logs/session/unified/<session>/journal/`, one `.jsonl` per
generation, and `CURRENT` names the manifest generation beside them. The
counter reads the newest generation's tail and counts the approval callbacks
registered at or after the turn started, so a long session pays one bounded
read and never the whole journal.

Nothing here raises. A missing store, a malformed line and an unreadable file
all count zero: a check that cannot see the journal must never block a turn.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

# The tail a count reads. A turn writes far less than this, and the read stays
# bounded whatever the session has written before it.
TAIL_BYTES = 1024 * 1024

MS_PER_HOUR = 3_600_000

SAFE_CHARS = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-"
)


def safe_token(value: str) -> str:
    """One session id as a single folder name: every other char becomes `_`."""
    return "".join(char if char in SAFE_CHARS else "_" for char in value) or "session"


def _recovered_home() -> Path | None:
    """The home PLUGIN_DATA sits under, or None when it cannot be seen.

    PLUGIN_DATA is <home>/logs/.../data/<session>/<plugin>, a convention of
    Vibe 3.1.4 rather than a contract, so the walk looks for the first "logs"
    ancestor and takes its parent.
    """
    data = os.environ.get("PLUGIN_DATA")
    if not data:
        return None
    for parent in Path(data).expanduser().parents:
        if parent.name == "logs":
            return parent.parent
    return None


def home_dir() -> Path:
    """The Vibe home the journal sits under: VIBE_HOME, else PLUGIN_DATA's home, else ~/.vibe."""
    home = os.environ.get("VIBE_HOME")
    return (
        Path(home).expanduser() if home else _recovered_home() or Path.home() / ".vibe"
    )


def journal_folder(session_id: str) -> Path:
    """The journal folder of one session."""
    return (
        home_dir() / "logs" / "session" / "unified" / safe_token(session_id) / "journal"
    )


def generations(folder: Path) -> list[Path]:
    """Every journal file, newest first; the names are zero-padded and sort as written."""
    try:
        return sorted(folder.glob("*.jsonl"), reverse=True)
    except OSError:
        return []


def tail_lines(path: Path, limit: int = TAIL_BYTES) -> list[str]:
    """The last `limit` bytes of the file as lines; its first line may be partial."""
    try:
        size = path.stat().st_size
        with path.open("rb") as handle:
            if size > limit:
                handle.seek(size - limit)
            return handle.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return []


def approval_created_at(line: str) -> int | None:
    """When one journal line registered an approval callback, or None for any other line."""
    try:
        entry = json.loads(line)
    except ValueError:
        return None
    if not isinstance(entry, dict) or entry.get("type") != "callback_registered":
        return None
    payload = entry.get("payload")
    if not isinstance(payload, dict) or payload.get("kind") != "approval":
        return None
    routing = payload.get("routing")
    if not isinstance(routing, dict):
        return None
    created = routing.get("createdAt")
    return (
        created if isinstance(created, int) and not isinstance(created, bool) else None
    )


def asks_since(session_id: str, started_at_ms: int | None) -> int:
    """How many approvals the session registered since the turn started.

    Generations are read newest first and the first one holding approval lines
    is the one counted. A session that just opened a generation has an empty
    newest file beside the tail of the turn that just ran, so a newest-only
    read counts zero on exactly the long sessions C-26 measures.
    """
    if started_at_ms is None:
        return 0
    for path in generations(journal_folder(session_id)):
        created = [
            at
            for line in tail_lines(path)
            if (at := approval_created_at(line)) is not None
        ]
        if created:
            return sum(1 for at in created if at >= started_at_ms)
    return 0


def ask_rate(asks: int, window_ms: int) -> float:
    """Asks per active hour over the window the journal bounds give, 0 for no window."""
    return 0.0 if window_ms <= 0 else asks * MS_PER_HOUR / window_ms
