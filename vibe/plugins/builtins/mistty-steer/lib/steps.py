"""The step a target turn has reached, as the plugin can see it.

The hook payload carries no turn id, so the turn is read from the session
journal the payload names: the newest chunk under `journal/`, its last
`turn_id`. A call in the same turn increments the count; a call in a new turn
restarts it at one. A counter untouched for an hour is not a live turn. The
scan is bounded to the tail of one chunk, so a turn id the tail does not hold
reads as no counter, which the record says out loud.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re

from paths import DIR_MODE, step_path, steps_dir

TURN_ID = re.compile(r'"turn_id"\s*:\s*"([^"]+)"')
JOURNAL_SUFFIX = ".jsonl"
TAIL_BYTES = 64 * 1024
STALE_MS = 60 * 60 * 1000
SCHEMA = 1


@dataclass(frozen=True)
class Step:
    """The counter one session holds; `step` is None when nothing was counted."""

    session_id: str
    turn_id: str | None
    step: int | None
    updated_ms: int


def journal_turn(root: Path | None) -> str | None:
    """The newest turn id the session journal holds, or None.

    The chunks are zero padded to one width, so the newest is the last name.
    """
    if root is None:
        return None
    chunks = sorted(path for path in (root / "journal").glob(f"*{JOURNAL_SUFFIX}"))
    if not chunks:
        return None
    try:
        with chunks[-1].open("rb") as handle:
            handle.seek(max(0, chunks[-1].stat().st_size - TAIL_BYTES))
            tail = handle.read().decode("utf-8", errors="replace")
    except OSError:
        return None
    found = TURN_ID.findall(tail)
    return found[-1] if found else None


def observe(store: Path, session_id: str, turn_id: str, now_ms: int) -> Step:
    """Count one more call in `turn_id`, or the first call of a new turn."""
    held = read(store, session_id, now_ms)
    same = held is not None and held.turn_id == turn_id and held.step is not None
    step = Step(
        session_id=session_id,
        turn_id=turn_id,
        step=(held.step + 1) if same and held is not None else 1,
        updated_ms=now_ms,
    )
    _write(store, step)
    return step


def read(store: Path, session_id: str, now_ms: int) -> Step | None:
    """The session's counter, or None when it is missing, stale or unreadable."""
    try:
        raw = json.loads(step_path(store, session_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict) or raw.get("schema") != SCHEMA:
        return None
    updated = raw.get("updated_ms")
    step = raw.get("step")
    turn_id = raw.get("turn_id")
    if not isinstance(updated, int) or not isinstance(step, int):
        return None
    if now_ms - updated >= STALE_MS:
        return None
    return Step(
        session_id=session_id,
        turn_id=turn_id if isinstance(turn_id, str) else None,
        step=step,
        updated_ms=updated,
    )


def _write(store: Path, step: Step) -> None:
    path = step_path(store, step.session_id)
    try:
        steps_dir(store).mkdir(parents=True, mode=DIR_MODE, exist_ok=True)
        path.write_text(
            json.dumps({
                "schema": SCHEMA,
                "turn_id": step.turn_id,
                "step": step.step,
                "updated_ms": step.updated_ms,
            })
            + "\n",
            encoding="utf-8",
        )
    except OSError:
        return
