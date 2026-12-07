"""The session card: every field names the file or probe it came from.

The card is the small summary the watcher injects as turn context and stamps on
each event. It is built from plain values (store facts, git facts, ledger facts
and the mind stamp) so the unit tests drive it without a filesystem, and it is
bounded to CARD_LIMIT characters: the lines that fit are kept, the rest are
replaced by one cut line. A field with no source prints `none` or `unknown`
rather than disappearing, so a stale card reads as stale.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from git_facts import Head
from ledger_line import LedgerFacts, recap_line
from store import Peer, SessionFacts, Summary, Wait

CARD_LIMIT = 800
HEADER = "## Session card (mistty-watcher)"
CUT = "...(card cut)"
TITLE_CHARS = 30
SHORT_SHA = 7
SOURCE_STATUS = "listing-summary.json status.type"
SOURCE_TOKEN = "listing-summary.json tokenUsage"
SOURCE_GIT = "git status --porcelain=v2"
SOURCE_CHUNKS = "history-index"
SOURCE_PEERS = "listing-summary.json status, store words"
SOURCE_LEDGER = "mistty-ledger state"
SOURCE_MTIME = "store file mtimes"


@dataclass(frozen=True)
class CardInput:
    """Everything one card is built from, gathered by the hook."""

    session_id: str
    facts: SessionFacts
    head: Head | None
    ledger: LedgerFacts
    mind_since: int
    now_ms: int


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


def _mind(mind: str, since: int) -> str:
    return f"- mind: {mind} since {format_stamp(since)} [{SOURCE_STATUS}]"


def _head(head: Head | None) -> str:
    if head is None:
        return "- head: none [no git probe at cwd]"
    return (
        f"- head: {head.sha[:SHORT_SHA] or 'none'} {head.branch or 'detached'}, "
        f"{head.staged} staged, {head.unstaged} unstaged, "
        f"{head.untracked} untracked [{SOURCE_GIT}]"
    )


def _last_turn(facts: SessionFacts) -> str:
    last = facts.last_turn
    if last is None:
        return f"- last turn: none [{SOURCE_CHUNKS}]"
    return (
        f"- last turn: {last.turn_id} at {format_stamp(last.stamp)} [{SOURCE_CHUNKS}]"
    )


def _waits(waits: tuple[Wait, ...], now_ms: int) -> str:
    open_waits = [wait for wait in waits if wait.open]
    if not open_waits:
        return f"- waits: 0 open of {len(waits)} [{SOURCE_CHUNKS} callback entries]"
    oldest = min(open_waits, key=lambda wait: wait.created_at)
    minutes = max(now_ms - oldest.created_at, 0) // 60_000
    return (
        f"- waits: {len(open_waits)} open of {len(waits)}, "
        f"oldest {minutes} min [{SOURCE_CHUNKS} callback entries]"
    )


def _context(summary: Summary | None) -> str:
    if summary is None or summary.tokens is None or summary.window is None:
        return f"- context: unknown [{SOURCE_TOKEN}]"
    return f"- context: {summary.tokens} of {summary.window} tokens [{SOURCE_TOKEN}]"


def _ledger(facts: LedgerFacts) -> str:
    if not facts.present:
        return f"- ledger: off, no state file [{SOURCE_LEDGER}]"
    if not facts.active:
        return f"- ledger: inactive [{SOURCE_LEDGER}]"
    last = f", last #{facts.last_index}" if facts.last_index is not None else ""
    word = "entry" if facts.entry_count == 1 else "entries"
    return f"- ledger: active, {facts.entry_count} {word}{last} [{SOURCE_LEDGER}]"


def _peers(peers: tuple[Peer, ...]) -> str:
    if not peers:
        return f"- peers: none in this folder [{SOURCE_PEERS}]"
    rows = ", ".join(
        f"{_short(peer.title or peer.session_id, TITLE_CHARS)} {peer.mind}"
        for peer in peers
    )
    return f"- peers: {rows} [{SOURCE_PEERS}]"


def _facts_as_of(facts: SessionFacts) -> str:
    """The newest store mtime, which the store reports in nanoseconds."""
    newest = max(facts.mtimes, default=0)
    return f"- facts as of: {format_stamp(newest // 1_000_000)} [{SOURCE_MTIME}]"


def build(source: CardInput) -> tuple[str, ...]:
    """The card's lines, in the order they are read."""
    facts = source.facts
    mind = facts.summary.mind if facts.summary is not None else "unknown"
    title = facts.summary.title if facts.summary is not None else ""
    lines = [
        f"{HEADER}: {_short(title or source.session_id, TITLE_CHARS)}",
        _mind(mind, source.mind_since),
        _head(source.head),
        _last_turn(facts),
        _waits(facts.waits, source.now_ms),
        _context(facts.summary),
        _ledger(source.ledger),
        _peers(facts.peers),
        _facts_as_of(facts),
    ]
    recap = recap_line(source.ledger)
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
