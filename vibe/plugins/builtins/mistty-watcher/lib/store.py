"""The session store the app server already writes, read at event points only.

`listing-summary.json` answers the mind word, the title, the folder and the
token counts; `history-index/*.json` answers the waits and the newest turn.
Both are the store's own files, not a contract this plugin owns, so every
reader tolerates a missing key and the card names the file it read.

Bounds: the newest MAX_CHUNKS history chunks and MAX_PEER_SCANS summaries, so a
turn pays a fixed number of small reads whatever the store holds.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from store_root import safe_token

MAX_CHUNKS = 20
MAX_PEER_SCANS = 60
MAX_WAITS = 5
# A chunk's row is a seven-slot array; a shorter row cannot be read.
ENTRY_SLOTS = 7
MIND_WORDS = frozenset({"idle", "running", "blocked", "failed", "archived"})


@dataclass(frozen=True)
class Summary:
    session_id: str
    title: str
    mind: str
    updated_at: int
    cwd: str
    tokens: int | None
    window: int | None
    mtime_ns: int
    parent_session_id: str = ""


@dataclass(frozen=True)
class Wait:
    """One `callback` entry: an ask the session is still waiting on."""

    id: str
    turn_id: str
    created_at: int
    updated_at: int
    status: str

    @property
    def open(self) -> bool:
        return self.updated_at == self.created_at


@dataclass(frozen=True)
class LastTurn:
    turn_id: str
    stamp: int


@dataclass(frozen=True)
class Peer:
    session_id: str
    title: str
    mind: str
    updated_at: int
    mtime_ns: int = 0


@dataclass(frozen=True)
class SessionFacts:
    summary: Summary | None
    waits: tuple[Wait, ...]
    last_turn: LastTurn | None
    peers: tuple[Peer, ...]
    mtimes: tuple[int, ...]


def sessions_root(home: Path) -> Path:
    return home / "logs" / "session" / "unified"


def mind_word(status: object) -> str:
    """The store's word, or `unknown` for a value this reader has not seen."""
    if not isinstance(status, dict):
        return "unknown"
    word = status.get("type")
    return word if isinstance(word, str) and word in MIND_WORDS else "unknown"


def _number(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _window(metadata: dict[str, Any]) -> int | None:
    """The context window: the catalogue string first, then a plain object."""
    catalogue = metadata.get("completion_catalogue")
    if isinstance(catalogue, str):
        try:
            loaded = json.loads(catalogue)
        except ValueError:
            loaded = {}
        if isinstance(loaded, dict):
            window = _number(loaded.get("context_window"))
            if window is not None:
                return window
    completion = metadata.get("completion")
    if isinstance(completion, dict):
        return _number(completion.get("context_window"))
    return None


def read_summary(directory: Path) -> Summary | None:
    path = directory / "listing-summary.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        mtime = path.stat().st_mtime_ns
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict) or not isinstance(raw.get("entry"), dict):
        return None
    entry: dict[str, Any] = raw["entry"]
    session = entry.get("session") if isinstance(entry.get("session"), dict) else {}
    metadata = entry.get("metadata") if isinstance(entry.get("metadata"), dict) else {}
    usage = session.get("tokenUsage") if isinstance(session, dict) else {}
    tokens = _number(usage.get("totalTokens")) if isinstance(usage, dict) else None
    return Summary(
        session_id=str(session.get("id") or directory.name),
        title=str(session.get("title") or ""),
        mind=mind_word(session.get("status")),
        updated_at=_number(session.get("updatedAt")) or 0,
        cwd=str(metadata.get("cwd") or ""),
        tokens=tokens,
        window=_window(metadata),
        mtime_ns=mtime,
        parent_session_id=str(session.get("parentSessionId") or ""),
    )


def _chunks(directory: Path) -> list[Path]:
    root = directory / "history-index"
    try:
        found = [path for path in root.glob("*.json") if path.is_file()]
    except OSError:
        return []
    found.sort(key=lambda path: path.stat().st_mtime_ns, reverse=True)
    return found[:MAX_CHUNKS]


def _entries(chunks: list[Path]) -> list[list[Any]]:
    """Every row of every chunk read, each row a seven-slot array in the store."""
    rows: list[list[Any]] = []
    for path in chunks:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        entries = raw.get("entries") if isinstance(raw, dict) else None
        if not isinstance(entries, list):
            continue
        rows.extend(
            row for row in entries if isinstance(row, list) and len(row) >= ENTRY_SLOTS
        )
    return rows


def _num(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def read_waits(rows: list[list[Any]]) -> tuple[Wait, ...]:
    waits = [
        Wait(
            id=_text(row[0]),
            turn_id=_text(row[3]),
            created_at=_num(row[4]),
            updated_at=_num(row[5]),
            status=_text(row[6]),
        )
        for row in rows
        if row[1] == "callback"
    ]
    waits.sort(key=lambda wait: wait.created_at, reverse=True)
    return tuple(waits[:MAX_WAITS])


def read_last_turn(rows: list[list[Any]]) -> LastTurn | None:
    newest: LastTurn | None = None
    for row in rows:
        turn_id = _text(row[3])
        stamp = _num(row[5])
        if not turn_id or not stamp:
            continue
        if newest is None or stamp > newest.stamp:
            newest = LastTurn(turn_id=turn_id, stamp=stamp)
    return newest


def read_peers(root: Path, cwd: str, exclude: str, limit: int = 5) -> tuple[Peer, ...]:
    """Siblings that share this event's folder, newest first, at most `limit`.

    A subagent's folder carries its parent's cwd and is not a sibling, so a
    summary with `session.parentSessionId` set is skipped rather than crowding
    the line with children.
    """
    if not cwd or not root.is_dir():
        return ()
    try:
        folders = sorted(
            (path for path in root.iterdir() if path.is_dir()),
            key=lambda path: path.stat().st_mtime_ns,
            reverse=True,
        )[:MAX_PEER_SCANS]
    except OSError:
        return ()
    peers: list[Peer] = []
    for folder in folders:
        if folder.name == exclude:
            continue
        summary = read_summary(folder)
        if summary is None or summary.cwd != cwd or summary.parent_session_id:
            continue
        peers.append(
            Peer(
                session_id=summary.session_id,
                title=summary.title,
                mind=summary.mind,
                updated_at=summary.updated_at,
                mtime_ns=summary.mtime_ns,
            )
        )
        if len(peers) == limit:
            break
    return tuple(peers)


def collect(
    home: Path,
    session_id: str,
    cwd: str,
    *,
    with_waits: bool = True,
    with_peers: bool = True,
) -> SessionFacts:
    """The store facts one event point reads, over bounded files only.

    A point that cannot raise a wait and never renders a card does not read the
    chunks or the siblings, so the flags say what this point needs.
    """
    root = sessions_root(home)
    directory = root / safe_token(session_id)
    summary = read_summary(directory)
    chunks = _chunks(directory) if with_waits else []
    rows = _entries(chunks)
    mtimes = [path.stat().st_mtime_ns for path in chunks if path.exists()]
    if summary is not None:
        mtimes.append(summary.mtime_ns)
    peers = read_peers(root, cwd, safe_token(session_id)) if with_peers else ()
    if peers:
        mtimes.extend(peer.mtime_ns for peer in peers)
    return SessionFacts(
        summary=summary,
        waits=read_waits(rows),
        last_turn=read_last_turn(rows),
        peers=peers,
        mtimes=tuple(mtimes),
    )
