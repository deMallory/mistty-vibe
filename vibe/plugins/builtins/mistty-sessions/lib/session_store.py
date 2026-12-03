"""Read-only reader for the Vibe 3.1.5 session store. Stdlib only.

The store lives at `<home>/logs/session/unified/<session_id>/`: `meta.json`
holds the session record, `CURRENT` names the live generation, and the
generation's `manifest.json` lists the projection chunks that hold the
transcript entries. This module reads only that projection, mirroring what
2.x's session search read; it never writes, repairs or rewrites the store, and
a session it cannot parse is skipped, never a failure. The home follows the
_shared/store_root.py order: VIBE_HOME, else the home behind PLUGIN_DATA,
else ~/.vibe.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys

# One store root for the server and any terminal CLI alike: _shared/store_root.py.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_shared"))

from store_root import store_root  # noqa: E402

LIST_LIMIT = 20
SEARCH_LIMIT = 10
ENTRY_LIMIT = 200
CHAR_LIMIT = 24_000
SNIPPET_RADIUS = 60


def sessions_root() -> Path:
    """`<home>/logs/session/unified`, by the store_root home order.

    store_root() returns `<home>/mistty-hub/<name>`, so two levels up is the
    home itself; the session store hangs off it, not off mistty-hub.
    """
    return store_root("sessions").parents[1] / "logs" / "session" / "unified"


def _read_json(path: Path) -> object | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _text(value: object) -> str:
    """The text of a message entry, folded from its content parts."""
    if not isinstance(value, dict):
        return ""
    parts = value.get("content")
    if not isinstance(parts, list):
        return ""
    texts = []
    for part in parts:
        if isinstance(part, dict) and isinstance(part.get("text"), str):
            texts.append(part["text"])
    return "\n".join(texts)


def _iso(value: object) -> str:
    return value if isinstance(value, str) else ""


def _row(meta: dict[str, object], matched: str | None = None) -> dict[str, object]:
    environment = meta.get("environment")
    config = meta.get("config")
    row: dict[str, object] = {
        "session_id": meta.get("session_id"),
        "title": meta.get("title") or "",
        "start_time": _iso(meta.get("start_time")),
        "last_time": _iso(meta.get("end_time")) or _iso(meta.get("bumped_at")),
        "working_directory": (
            environment.get("working_directory")
            if isinstance(environment, dict)
            else None
        ),
        "model": config.get("model_name") if isinstance(config, dict) else None,
        "archived": meta.get("archived_at") is not None,
    }
    if matched is not None:
        row["matched"] = matched
    return row


def _metas() -> list[dict[str, object]]:
    """Every session's meta record, newest activity first; unreadable ones skipped."""
    root = sessions_root()
    try:
        paths = list(root.iterdir())
    except OSError:
        return []
    metas = []
    for path in paths:
        if not path.is_dir():
            continue
        meta = _read_json(path / "meta.json")
        if isinstance(meta, dict) and meta.get("session_id"):
            metas.append(meta)
    metas.sort(
        key=lambda m: str(m.get("bumped_at") or m.get("start_time") or ""), reverse=True
    )
    return metas


def list_sessions(limit: int = LIST_LIMIT) -> list[dict[str, object]]:
    """The newest sessions, by bumped_at then start_time."""
    return [_row(meta) for meta in _metas()[: max(1, limit)]]


def _entries(session: Path) -> list[dict[str, object]]:
    """The projection entries of a session, oldest first; unreadable is empty."""
    current = _read_json(session / "CURRENT")
    if not isinstance(current, dict):
        return []
    generation = current.get("generation")
    if not isinstance(generation, str):
        return []
    manifest = _read_json(session / "generations" / generation / "manifest.json")
    if not isinstance(manifest, dict):
        return []
    projection = manifest.get("projection_state")
    if not isinstance(projection, dict) or not isinstance(
        projection.get("chunks"), list
    ):
        return []
    entries: list[dict[str, object]] = []
    seen: set[object] = set()
    for name in projection["chunks"]:
        if not isinstance(name, str):
            continue
        chunk = _read_json(session / "chunks" / f"{name}.json")
        if not isinstance(chunk, list):
            continue
        for entry in chunk:
            if not isinstance(entry, dict) or entry.get("id") in seen:
                continue
            seen.add(entry.get("id"))
            entries.append(entry)
    entries.sort(key=lambda e: str(e.get("createdAt") or ""))
    return entries


def _snippet(text: str, at: int) -> str:
    start = max(0, at - SNIPPET_RADIUS)
    end = min(len(text), at + SNIPPET_RADIUS)
    prefix = "..." if start > 0 else ""
    suffix = "..." if end < len(text) else ""
    return f"{prefix}{text[start:end].strip()}{suffix}"


def search_sessions(query: str, limit: int = SEARCH_LIMIT) -> list[dict[str, object]]:
    """Sessions whose title or transcript holds the query, case-insensitive.

    A session with no readable projection is still matched on its title alone.
    """
    needle = query.strip().lower()
    if not needle:
        return []
    found: list[dict[str, object]] = []
    for meta in _metas():
        if isinstance(meta.get("archived_at"), str):
            continue
        title = str(meta.get("title") or "")
        matched: str | None = None
        if needle in title.lower():
            matched = _snippet(title, title.lower().find(needle))
        session_id = meta.get("session_id")
        if not isinstance(session_id, str):
            continue
        if matched is None:
            for entry in _entries(sessions_root() / session_id):
                text = _text(entry).lower()
                at = text.find(needle)
                if at >= 0:
                    matched = _snippet(_text(entry), at)
                    break
        if matched is not None:
            found.append(_row(meta, matched))
        if len(found) >= max(1, limit):
            break
    return found


def read_session(session_id: str, limit: int = ENTRY_LIMIT) -> dict[str, object] | None:
    """One session's transcript, oldest first; None when it cannot be read."""
    session = sessions_root() / session_id
    meta = _read_json(session / "meta.json")
    if not isinstance(meta, dict):
        return None
    spoken = [
        entry
        for entry in _entries(session)
        if entry.get("role") in {"user", "assistant"}
    ]
    keep = spoken[-max(1, limit) :] if limit < len(spoken) else spoken
    rows = [
        {
            "time": str(int(entry.get("createdAt") or 0) or ""),
            "role": entry["role"],
            "text": _text(entry),
        }
        for entry in keep
    ]
    total = sum(len(row["text"]) for row in rows if isinstance(row["text"], str))
    truncated = total > CHAR_LIMIT
    if truncated:
        cut = CHAR_LIMIT
        for row in reversed(rows):
            size = len(row["text"])
            if cut < size:
                row["text"] = f"{row['text'][:cut]}..."
                break
            cut -= size
    return {
        "session_id": session_id,
        "title": meta.get("title") or "",
        "start_time": _iso(meta.get("start_time")),
        "entries": rows,
        "entries_read": len(rows),
        "entries_total": len(spoken),
        "truncated": truncated,
    }


__all__ = ["list_sessions", "read_session", "search_sessions", "sessions_root"]
