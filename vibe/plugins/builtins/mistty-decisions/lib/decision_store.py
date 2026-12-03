"""The decision log: one store of decision lines per root session. Stdlib only.

A port of the 2.x decision log (docs/design/autonomous-decision-log.md). The
model writes a line before it acts on a call no human answered; the user later
ratifies or reverses it. A child's line lands in its root's store, found
through `roots.json`, which the pre_agent hook fills.

The store lives in `<VIBE_HOME>/mistty-hub/decisions/<root>/decisions.json`, not
in the session folder, so a session log cleanup keeps open decisions. The MCP
server and the CLI can write one store at once, so every change holds an
exclusive `flock` on `decisions.lock` beside it (POSIX only).
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, fields
from datetime import UTC, datetime
import fcntl
import json
import os
from pathlib import Path
import sys
from typing import Any

# One store root for the hook, the MCP server and the CLI alike: _shared/store_root.py.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_shared"))

from store_root import store_root  # noqa: E402

STORE_NAME = "decisions.json"
ROOTS_NAME = "roots.json"
MAX_LINES = 200
SUMMARY_MAX = 120
FIELD_MAX = 200
EVIDENCE_MAX = 3
VIEW_OPEN_MAX = 50
VIEW_SETTLED_MAX = 20
KINDS = ("irreversible", "direction")
OPEN, RATIFIED, REVERSED = "open", "ratified", "reversed"
UNDO_NONE, UNDO_PENDING, UNDO_ASKED = "none", "pending", "asked"
NOT_SAVED = "The decision was not saved: "


class DecisionError(ValueError):
    """A tool call the log refuses, with the text the model sees."""


@dataclass
class DecisionLine:
    id: str
    session_id: str
    kind: str
    summary: str
    created_at: str
    evidence: list[str] = field(default_factory=list)
    rejected: str = ""
    undo: str = ""
    author: str = "model"
    verdict: str = OPEN
    verdict_note: str = ""
    verdict_at: str = ""
    undo_state: str = UNDO_NONE

    @classmethod
    def load(cls, raw: dict[str, Any]) -> DecisionLine:
        """Unknown keys are ignored, as 2.x did with extra="ignore"."""
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in raw.items() if k in known})


@dataclass
class DecisionStore:
    next_id: int = 1
    lines: list[DecisionLine] = field(default_factory=list)

    @property
    def open_count(self) -> int:
        return sum(1 for line in self.lines if line.verdict == OPEN)

    def find(self, line_id: str) -> DecisionLine | None:
        wanted = line_id.upper()
        return next((line for line in self.lines if line.id == wanted), None)


def now() -> str:
    return datetime.now(UTC).isoformat()


def decisions_root() -> Path:
    return store_root("decisions")


def store_path(root_id: str) -> Path:
    return decisions_root() / safe_id(root_id) / STORE_NAME


def safe_id(session_id: str) -> str:
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in session_id)


def cut(text: str, bound: int) -> str:
    """Over-long fields are cut to their bound with an ellipsis, never refused."""
    return text if len(text) <= bound else f"{text[: bound - 1]}…"


def load_store(path: Path) -> tuple[DecisionStore, bool]:
    """The store at `path`, and whether the file there is unreadable."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return DecisionStore(), False
    except OSError:
        return DecisionStore(), True
    try:
        raw = json.loads(text)
        lines = [DecisionLine.load(line) for line in raw.get("lines", [])]
        return DecisionStore(next_id=int(raw.get("next_id", len(lines) + 1)), lines=lines), False
    except (ValueError, TypeError, AttributeError):
        return DecisionStore(), True


def save_store(path: Path, store: DecisionStore) -> None:
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(asdict(store), indent=2, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)


@contextmanager
def locked(path: Path) -> Iterator[DecisionStore]:
    """The store under an exclusive lock; saved when the block exits cleanly.

    An unreadable store loads empty and is kept beside it as `.bad`, so the
    log writes on instead of failing every call.
    """
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with open(path.parent / "decisions.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        store, unreadable = load_store(path)
        if unreadable:
            path.replace(path.with_name(f"{STORE_NAME}.bad"))
        yield store
        save_store(path, store)


def append_line(store: DecisionStore, line: DecisionLine) -> None:
    """Append `line`, then drop the oldest settled lines past the bound."""
    store.lines.append(line)
    store.next_id += 1
    excess = len(store.lines) - MAX_LINES
    if excess <= 0:
        return
    kept = []
    for existing in store.lines:
        if excess > 0 and existing.verdict != OPEN:
            excess -= 1
            continue
        kept.append(existing)
    store.lines = kept


def check_args(args: Any) -> dict[str, Any]:
    """The tool's arguments, checked the way 2.x's DecisionLogArgs did."""
    if not isinstance(args, dict):
        raise DecisionError(f"{NOT_SAVED}the arguments are not an object.")
    kind = args.get("kind")
    if kind not in KINDS:
        raise DecisionError(f"{NOT_SAVED}kind must be irreversible or direction, not {kind!r}.")
    summary = args.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        raise DecisionError(f"{NOT_SAVED}summary is empty.")
    evidence = args.get("evidence", [])
    if not isinstance(evidence, list) or not all(isinstance(e, str) for e in evidence):
        raise DecisionError(f"{NOT_SAVED}evidence must be a list of strings.")
    for name in ("rejected", "undo"):
        if not isinstance(args.get(name, ""), str):
            raise DecisionError(f"{NOT_SAVED}{name} must be a string.")
    return {"kind": kind, "summary": summary, "evidence": evidence,
            "rejected": args.get("rejected", ""), "undo": args.get("undo", "")}


def write(session_id: str, args: Any) -> dict[str, Any]:
    """Store one model line in the root's store; return `{id, open}`."""
    checked = check_args(args)
    root = root_of(session_id)
    with locked(store_path(root)) as store:
        line = DecisionLine(
            id=f"D{store.next_id}",
            session_id=session_id,
            kind=checked["kind"],
            summary=cut(checked["summary"].strip(), SUMMARY_MAX),
            evidence=[cut(ref, FIELD_MAX) for ref in checked["evidence"][:EVIDENCE_MAX]],
            rejected=cut(checked["rejected"], FIELD_MAX),
            undo=cut(checked["undo"], FIELD_MAX),
            created_at=now(),
        )
        append_line(store, line)
        return {"id": line.id, "open": store.open_count}


def load_roots() -> dict[str, str]:
    try:
        raw = json.loads((decisions_root() / ROOTS_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in raw.items() if isinstance(k, str) and isinstance(v, str)} if isinstance(raw, dict) else {}


def note_parent(child: str, parent: str) -> None:
    """Record child to parent once; a grandchild then resolves to the root."""
    path = decisions_root() / ROOTS_NAME
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    with open(path.parent / "roots.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        roots = load_roots()
        if roots.get(child) == parent:
            return
        roots[child] = parent
        temporary = path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(roots, indent=2), encoding="utf-8")
        temporary.replace(path)


def root_of(session_id: str) -> str:
    roots, seen, current = load_roots(), set(), session_id
    while current in roots and current not in seen:
        seen.add(current)
        current = roots[current]
    return current


def view(store: DecisionStore) -> list[DecisionLine]:
    """The newest open lines, then the newest settled ones, each newest last."""
    open_lines = [line for line in store.lines if line.verdict == OPEN]
    settled = [line for line in store.lines if line.verdict != OPEN]
    return [*open_lines[-VIEW_OPEN_MAX:], *settled[-VIEW_SETTLED_MAX:]]


def ratify_line(line: DecisionLine, note: str) -> None:
    line.verdict, line.verdict_note, line.verdict_at = RATIFIED, note, now()


def reverse_line(line: DecisionLine, note: str) -> bool:
    """Reverse `line`, and whether this reversal asks for a new undo.

    A line whose undo is still pending takes the newer note and asks nothing new.
    """
    if line.undo_state == UNDO_PENDING:
        line.verdict_note = note or line.verdict_note
        return False
    line.verdict, line.verdict_note, line.verdict_at = REVERSED, note, now()
    line.undo_state = UNDO_PENDING
    return True


def undo_prompt(line: DecisionLine) -> str:
    """The note follows a fixed prefix, so it never starts the text."""
    note = f": {line.verdict_note}" if line.verdict_note else ""
    return f"The user reversed {line.id} ({line.summary}){note}. Undo it, or name what blocks the undo."


def take_undo_prompts(root_id: str) -> list[str]:
    """The undo prompts of every pending line, each marked asked so it rides once."""
    path = store_path(root_id)
    if not path.exists():
        return []
    with locked(path) as store:
        pending = [line for line in store.lines if line.undo_state == UNDO_PENDING]
        for line in pending:
            line.undo_state = UNDO_ASKED
        return [undo_prompt(line) for line in pending]


def newest_root() -> str | None:
    """The root whose store changed last: the CLI's default session."""
    stores = sorted(decisions_root().glob(f"*/{STORE_NAME}"), key=lambda p: p.stat().st_mtime)
    return stores[-1].parent.name if stores else None


def update(root_id: str, change: Callable[[DecisionStore], str]) -> str:
    with locked(store_path(root_id)) as store:
        return change(store)
