"""The card the reader's prompt carries: G3's lines, from the same store files.

The watcher renders its card per turn and injects it as context; it writes no
card file, so the reader builds its own view over the same store files and copies
G3's line shapes and source suffixes. The head line is left out: one git probe at
turn end is the watcher's, and the reader has no use for a second.

Every field names the file it came from. A field with no source prints `none` or
`unknown` rather than disappearing, so a stale card reads as stale. The text is
bounded to CARD_LIMIT characters: the lines that fit are kept and one cut line
ends the rest.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import json
from pathlib import Path
from typing import Any

from store_root import safe_token

CARD_LIMIT = 800
HEADER = "## Session card (mistty-reader)"
CUT = "...(card cut)"
TITLE_CHARS = 30
MAX_CHUNKS = 20
MAX_PEER_SCANS = 20
MAX_WAITS = 5
SUMMARY_CHARS = 80
# A chunk's row is a seven-slot array; a shorter row cannot be read.
ENTRY_SLOTS = 7
MIND_WORDS = frozenset({"idle", "running", "blocked", "failed", "archived"})
LEDGER_STORE = "mistty-ledger"

SOURCE_STATUS = "listing-summary.json status.type"
SOURCE_TOKEN = "listing-summary.json tokenUsage"
SOURCE_CHUNKS = "history-index"
SOURCE_PEERS = "listing-summary.json status, store words"
SOURCE_LEDGER = "mistty-ledger state"
SOURCE_MTIME = "store file mtimes"


@dataclass(frozen=True)
class Summary:
    title: str
    mind: str
    tokens: int | None
    window: int | None
    mtime_ns: int


@dataclass(frozen=True)
class Wait:
    created_at: int
    updated_at: int

    @property
    def open(self) -> bool:
        return self.updated_at == self.created_at


@dataclass(frozen=True)
class LastTurn:
    turn_id: str
    stamp: int


@dataclass(frozen=True)
class Peer:
    title: str
    mind: str


@dataclass(frozen=True)
class LedgerFacts:
    present: bool
    active: bool
    entry_count: int
    last_index: int | None
    last_summary: str


NO_LEDGER = LedgerFacts(False, False, 0, None, "")


@dataclass(frozen=True)
class Store:
    """Everything one card is built from, read before any line is rendered."""

    summary: Summary | None
    waits: tuple[Wait, ...]
    last_turn: LastTurn | None
    ledger: LedgerFacts
    peers: tuple[Peer, ...]
    mtimes: tuple[int, ...]
    mind_since: int


def format_stamp(ms: int) -> str:
    """A UTC stamp with milliseconds, so two cards at one second still differ."""
    if ms <= 0:
        return "unknown"
    try:
        moment = datetime.fromtimestamp(ms / 1000, UTC)
    except (ValueError, OSError, OverflowError):
        return "unknown"
    return moment.strftime("%Y-%m-%dT%H:%M:%S.") + f"{moment.microsecond // 1000:03d}Z"


def _short(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _number(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _text(value: object) -> str:
    return value if isinstance(value, str) else ""


def _mind_word(status: object) -> str:
    if not isinstance(status, dict):
        return "unknown"
    word = status.get("type")
    return word if isinstance(word, str) and word in MIND_WORDS else "unknown"


def _window(metadata: dict[str, Any]) -> int | None:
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
    entry = raw["entry"]
    session = entry.get("session") if isinstance(entry.get("session"), dict) else {}
    metadata = entry.get("metadata") if isinstance(entry.get("metadata"), dict) else {}
    usage = session.get("tokenUsage") if isinstance(session, dict) else {}
    return Summary(
        title=_text(session.get("title")),
        mind=_mind_word(session.get("status")),
        tokens=_number(usage.get("totalTokens")) if isinstance(usage, dict) else None,
        window=_window(metadata),
        mtime_ns=mtime,
    )


def _has_parent(directory: Path) -> bool:
    """A subagent's folder carries its parent's cwd and is not a sibling."""
    try:
        raw = json.loads(
            (directory / "listing-summary.json").read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return False
    entry = raw.get("entry") if isinstance(raw, dict) else None
    session = entry.get("session") if isinstance(entry, dict) else None
    return isinstance(session, dict) and bool(session.get("parentSessionId"))


def _raw_cwd(directory: Path) -> str:
    try:
        raw = json.loads(
            (directory / "listing-summary.json").read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return ""
    entry = raw.get("entry") if isinstance(raw, dict) else None
    metadata = entry.get("metadata") if isinstance(entry, dict) else None
    return _text(metadata.get("cwd")) if isinstance(metadata, dict) else ""


def read_peers(root: Path, cwd: str, exclude: str, limit: int = 5) -> tuple[Peer, ...]:
    """Siblings that share this folder, newest first, at most `limit`."""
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
        if folder.name == exclude or _has_parent(folder) or _raw_cwd(folder) != cwd:
            continue
        summary = read_summary(folder)
        if summary is None:
            continue
        peers.append(Peer(title=summary.title, mind=summary.mind))
        if len(peers) == limit:
            break
    return tuple(peers)


def _chunks(directory: Path) -> list[Path]:
    root = directory / "history-index"
    try:
        found = [path for path in root.glob("*.json") if path.is_file()]
    except OSError:
        return []
    found.sort(key=lambda path: path.stat().st_mtime_ns, reverse=True)
    return found[:MAX_CHUNKS]


def _rows(chunks: list[Path]) -> list[list[Any]]:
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


def read_waits(rows: list[list[Any]]) -> tuple[Wait, ...]:
    waits = [
        Wait(created_at=_num(row[4]), updated_at=_num(row[5]))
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


def read_ledger(hub_root: Path, session_id: str) -> LedgerFacts:
    """The ledger's own state file, read and never written."""
    path = hub_root / LEDGER_STORE / "sessions" / f"{safe_token(session_id)}.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return NO_LEDGER
    if not isinstance(raw, dict):
        return NO_LEDGER
    entries = [entry for entry in raw.get("entries", []) if isinstance(entry, dict)]
    last = entries[-1] if entries else {}
    summary = last.get("summary")
    return LedgerFacts(
        present=True,
        active=bool(raw.get("active")),
        entry_count=len(entries),
        last_index=_number(last.get("index")),
        last_summary=(
            summary.strip()[:SUMMARY_CHARS] if isinstance(summary, str) else ""
        ),
    )


def read_mind_since(hub_root: Path, session_id: str) -> int:
    """When the watcher saw the mind word change, or 0 when it never did.

    The watcher's own state file holds the stamp; it is read when the file is
    there and the card says unknown when it is not.
    """
    path = hub_root / "mistty-watcher" / "sessions" / f"{safe_token(session_id)}.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    since = raw.get("mind_since") if isinstance(raw, dict) else None
    return since if isinstance(since, int) and not isinstance(since, bool) else 0


def read(home: Path, session_id: str, cwd: str) -> Store:
    """The store facts one card is built from, over bounded files only."""
    root = home / "logs" / "session" / "unified"
    directory = root / safe_token(session_id)
    summary = read_summary(directory)
    chunks = _chunks(directory)
    rows = _rows(chunks)
    mtimes = [path.stat().st_mtime_ns for path in chunks if path.exists()]
    if summary is not None:
        mtimes.append(summary.mtime_ns)
    peers = read_peers(root, cwd, safe_token(session_id))
    return Store(
        summary=summary,
        waits=read_waits(rows),
        last_turn=read_last_turn(rows),
        ledger=read_ledger(home / "mistty-hub", session_id),
        peers=peers,
        mtimes=tuple(mtimes),
        mind_since=read_mind_since(home / "mistty-hub", session_id),
    )


def _mind(store: Store) -> str:
    mind = store.summary.mind if store.summary is not None else "unknown"
    return f"- mind: {mind} since {format_stamp(store.mind_since)} [{SOURCE_STATUS}]"


def _last_turn(store: Store) -> str:
    last = store.last_turn
    if last is None:
        return f"- last turn: none [{SOURCE_CHUNKS}]"
    return (
        f"- last turn: {last.turn_id} at {format_stamp(last.stamp)} [{SOURCE_CHUNKS}]"
    )


def _waits(store: Store, now_ms: int) -> str:
    open_waits = [wait for wait in store.waits if wait.open]
    if not open_waits:
        return (
            f"- waits: 0 open of {len(store.waits)} [{SOURCE_CHUNKS} callback entries]"
        )
    oldest = min(open_waits, key=lambda wait: wait.created_at)
    minutes = max(now_ms - oldest.created_at, 0) // 60_000
    return (
        f"- waits: {len(open_waits)} open of {len(store.waits)}, "
        f"oldest {minutes} min [{SOURCE_CHUNKS} callback entries]"
    )


def _context(store: Store) -> str:
    summary = store.summary
    if summary is None or summary.tokens is None or summary.window is None:
        return f"- context: unknown [{SOURCE_TOKEN}]"
    return f"- context: {summary.tokens} of {summary.window} tokens [{SOURCE_TOKEN}]"


def _ledger(store: Store) -> str:
    facts = store.ledger
    if not facts.present:
        return f"- ledger: off, no state file [{SOURCE_LEDGER}]"
    if not facts.active:
        return f"- ledger: inactive [{SOURCE_LEDGER}]"
    last = f", last #{facts.last_index}" if facts.last_index is not None else ""
    word = "entry" if facts.entry_count == 1 else "entries"
    return f"- ledger: active, {facts.entry_count} {word}{last} [{SOURCE_LEDGER}]"


def _peers(store: Store) -> str:
    if not store.peers:
        return f"- peers: none in this folder [{SOURCE_PEERS}]"
    rows = ", ".join(
        f"{_short(peer.title or 'untitled', TITLE_CHARS)} {peer.mind}"
        for peer in store.peers
    )
    return f"- peers: {rows} [{SOURCE_PEERS}]"


def _facts_as_of(store: Store) -> str:
    newest = max(store.mtimes, default=0)
    return f"- facts as of: {format_stamp(newest // 1_000_000)} [{SOURCE_MTIME}]"


def _recap(store: Store) -> str:
    facts = store.ledger
    if not facts.active or facts.last_index is None:
        return ""
    summary = f' "{facts.last_summary}"' if facts.last_summary else ""
    return f"- recap: entry #{facts.last_index}{summary} [{SOURCE_LEDGER}]"


def build(store: Store, session_id: str, now_ms: int) -> tuple[str, ...]:
    """The card's lines, in the order they are read."""
    title = store.summary.title if store.summary is not None else ""
    lines = [
        f"{HEADER}: {_short(title or session_id, TITLE_CHARS)}",
        _mind(store),
        _last_turn(store),
        _waits(store, now_ms),
        _context(store),
        _ledger(store),
        _peers(store),
        _facts_as_of(store),
    ]
    recap = _recap(store)
    if recap:
        lines.append(recap)
    return tuple(lines)


def render(lines: tuple[str, ...], limit: int = CARD_LIMIT) -> str:
    """The lines that fit the limit, joined; a cut card says so on its last line."""
    kept: list[str] = []
    used = 0
    for line in lines:
        cost = len(line) + 1
        if used + cost > limit:
            kept.append(CUT)
            break
        kept.append(line)
        used += cost
    return "\n".join(kept)
