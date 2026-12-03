"""List, ratify or reverse the decision lines of a session. Stdlib only.

    python3 bin/decisions.py [--session ID] list [all]
    python3 bin/decisions.py [--session ID] ratify <id>|all [note]
    python3 bin/decisions.py [--session ID] reverse <id> [note]

Without --session, the session whose log changed last. A reversed line's undo
prompt reaches that session with your next message to it.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from pathlib import Path
import sys

# Vibe digests the installed folder; a __pycache__ written into it breaks the pin.
sys.dont_write_bytecode = True

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

from decision_store import (
    OPEN,
    DecisionLine,
    DecisionStore,
    load_store,
    newest_root,
    ratify_line,
    reverse_line,
    root_of,
    store_path,
    update,
    view,
)

USAGE = "usage: decisions.py [--session ID] list [all] | ratify <id>|all [note] | reverse <id> [note]"

_SESSION_FLAG_ARGS = 2


def clock(created_at: str) -> str:
    try:
        return datetime.fromisoformat(created_at).astimezone().strftime("%H:%M")
    except ValueError:
        return "?"


def row(line: DecisionLine) -> str:
    return f"{line.id} [{line.kind}] {line.summary} ({line.author}, {clock(line.created_at)})"


def listing(store: DecisionStore, everything: bool) -> str:
    lines = (
        view(store)
        if everything
        else [line for line in store.lines if line.verdict == OPEN]
    )
    rows = [
        row(line) if line.verdict == OPEN else f"{row(line)} {line.verdict}"
        for line in lines
    ]
    return "\n".join(rows) if rows else "No open decisions."


def ratify(target: str, note: str) -> Callable[[DecisionStore], str]:
    def change(store: DecisionStore) -> str:
        if target.lower() == "all":
            open_lines = [line for line in store.lines if line.verdict == OPEN]
            for line in open_lines:
                ratify_line(line, note)
            if not open_lines:
                return "No open decisions."
            return f"{len(open_lines)} {'decision' if len(open_lines) == 1 else 'decisions'} ratified."
        line = store.find(target)
        if line is None or line.verdict != OPEN:
            return f"No open decision {target.upper()}."
        ratify_line(line, note)
        return f"{line.id} ratified."

    return change


def reverse(target: str, note: str) -> Callable[[DecisionStore], str]:
    def change(store: DecisionStore) -> str:
        line = store.find(target)
        if line is None or (line.verdict != OPEN and line.undo_state != "pending"):
            return f"No open decision {target.upper()}."
        reverse_line(line, note)
        return f"{line.id} reversed. The session will be asked to undo it with your next message."

    return change


def main(argv: list[str]) -> int:
    session = None
    if len(argv) >= _SESSION_FLAG_ARGS and argv[0] == "--session":
        session, argv = argv[1], argv[2:]
    root = root_of(session) if session else newest_root()
    if not argv:
        print(USAGE)
        return 2
    if root is None:
        print("No decision log yet.")
        return 1
    verb, rest = argv[0].lower(), argv[1:]
    if verb == "list":
        print(listing(load_store(store_path(root))[0], rest[:1] == ["all"]))
        return 0
    if verb not in {"ratify", "reverse"} or not rest:
        print(USAGE)
        return 2
    note = " ".join(rest[1:]).strip()
    change = ratify(rest[0], note) if verb == "ratify" else reverse(rest[0], note)
    print(update(root, change))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
