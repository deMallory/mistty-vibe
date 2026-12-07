"""The frozen pool: one preregistration file and one stamp over its content.

The stamp is sha256 over the canonical JSON of the pool without the stamp
field: keys sorted, tasks sorted by run_order, no spaces. Every command
recomputes it, so a hand-edited pool refuses instead of quietly steering a
pilot that no longer matches its freeze. A frozen pool is never rewritten.
"""

from __future__ import annotations

from collections.abc import Iterable
import hashlib
import json
from pathlib import Path
import time
from typing import Any

from paths import DIR_MODE, FILE_MODE, pool_path

FORMAT = "mistty/haa-g-pilot-pool/v1"
STAMP_PREFIX = "sha256:"

# The watcher's four conditions, the 3.x sources a steer can come from
# (plugins/python/mistty-watcher/lib/notices.py:40-47).
STEER_SOURCES = ("wait_open", "ask_unanswered", "dirty_turn_end", "ledger_silent")
# The lab's sources that have no 3.x detector, recorded at freeze with a reason
# (lab docs/das_haag_gov/s10b_pilot_preregistration.json:30-33).
STEER_SOURCES_DROPPED = {
    "code:limit-reached": "No 3.x condition names an iteration limit end, so the source cannot fire",
    "code:stall": "No 3.x condition measures turn silence, so the source cannot fire",
    # The lab's own reason, quoted from the preregistration it froze with.
    "code:spin": (
        "As defined (MTY-588) it needs back-to-back reasoning entries with the "
        "same text; the lead's turns never produce them, so it cannot fire. "
        "Dropped for pilot two, not redefined."
    ),
}


class PoolError(Exception):
    """A pool that cannot be read, is not frozen, or does not answer its stamp."""


def canonical(pool: dict[str, Any]) -> bytes:
    """The bytes the stamp covers: the pool without its stamp, order fixed."""
    body = {key: value for key, value in pool.items() if key != "stamp"}
    tasks = body.get("tasks")
    if isinstance(tasks, list):
        body["tasks"] = sorted(tasks, key=_run_order)
    return json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _run_order(task: object) -> int:
    """The run_order the canonical order sorts by; anything else sorts first."""
    if isinstance(task, dict) and isinstance(task.get("run_order"), int):
        return int(task["run_order"])
    return 0


def stamp_of(pool: dict[str, Any]) -> str:
    """The pool's stamp, as the file records it."""
    return STAMP_PREFIX + hashlib.sha256(canonical(pool)).hexdigest()


def iso(now_ms: int) -> str:
    """UTC ISO 8601 to the second, the record's own stamp shape."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now_ms / 1000))


def load(store: Path) -> dict[str, Any]:
    """The pool as written; a missing or malformed file refuses."""
    try:
        raw = json.loads(pool_path(store).read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise PoolError("no pool: run freeze first") from error
    except (OSError, ValueError) as error:
        raise PoolError(f"the pool does not parse: {error}") from error
    if not isinstance(raw, dict) or raw.get("format") != FORMAT:
        raise PoolError(f"the pool is not {FORMAT}")
    return raw


def verify(pool: dict[str, Any]) -> None:
    """Refuse unless the pool is frozen and answers its own stamp."""
    if pool.get("frozen") is not True:
        raise PoolError("the pool is not frozen")
    stored = pool.get("stamp")
    if not isinstance(stored, str):
        raise PoolError("the pool carries no stamp")
    computed = stamp_of(pool)
    if stored != computed:
        raise PoolError(
            f"the pool changed after freeze: recorded {stored}, recomputed {computed}"
        )


def frozen_pool(store: Path) -> dict[str, Any]:
    """The pool, refused unless frozen and stamped."""
    pool = load(store)
    verify(pool)
    return pool


def entry_for(pool: dict[str, Any], task_id: str) -> dict[str, Any]:
    """The pool entry of one task; an id outside the pool refuses."""
    tasks = pool.get("tasks")
    for task in tasks if isinstance(tasks, list) else []:
        if isinstance(task, dict) and task.get("task_id") == task_id:
            return task
    raise PoolError(f"{task_id} is outside the frozen pool")


def freeze(
    *,
    store: Path,
    pilot: str,
    approved_by: str,
    tasks: Iterable[dict[str, Any]],
    now_ms: int,
    steer_sources: Iterable[str] = STEER_SOURCES,
    dropped: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Write one frozen pool; an empty pool, a repeated id or order refuses."""
    if pool_path(store).exists():
        raise PoolError("a pool is already frozen: it is never rewritten")
    entries = [dict(task) for task in tasks]
    if not entries:
        raise PoolError("an empty pool cannot be frozen")
    orders = [entry.get("run_order") for entry in entries]
    if any(not isinstance(order, int) or isinstance(order, bool) for order in orders):
        raise PoolError("every task needs an integer run_order")
    if len(set(orders)) != len(orders):
        raise PoolError("two tasks share a run_order")
    for entry in entries:
        for key in ("task_id", "repo", "worktree", "domain"):
            if not isinstance(entry.get(key), str) or not entry[key]:
                raise PoolError(f"task {entry.get('task_id')!r} has no {key}")
        entry.setdefault("baseline_failure_rate", None)
    ids = [entry["task_id"] for entry in entries]
    if len(set(ids)) != len(ids):
        raise PoolError("two tasks share a task_id")
    entries.sort(key=lambda entry: entry["run_order"])
    pool: dict[str, Any] = {
        "format": FORMAT,
        "pilot": pilot,
        "frozen": True,
        "frozen_at": iso(now_ms),
        "approved_by": approved_by,
        "task_count": len(entries),
        "steer_sources": list(steer_sources),
        "steer_sources_dropped": dict(STEER_SOURCES_DROPPED, **(dropped or {})),
        "already_done_share_limit": 0.2,
        "judging_floor": 5,
        "max_retries": 1,
        "tasks": entries,
    }
    pool["stamp"] = stamp_of(pool)
    write(store, pool)
    return pool


def write(store: Path, pool: dict[str, Any]) -> None:
    """Write the pool file once, owner only."""
    path = pool_path(store)
    path.parent.mkdir(parents=True, mode=DIR_MODE, exist_ok=True)
    path.write_text(json.dumps(pool, indent=2) + "\n", encoding="utf-8")
    path.chmod(FILE_MODE)
