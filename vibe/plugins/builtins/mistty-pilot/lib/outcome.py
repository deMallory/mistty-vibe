"""The outcome record: exactly one line per pool task, written by command.

C-70: a task counts delivered only from a ledger line, never from a ticket or a
merged PR, so this module is the only writer, every refusal case is checked
before a byte is appended, and one-per-task holds over the whole ledger.
"""

from __future__ import annotations

import json
from pathlib import Path
import time
from typing import Any

from paths import DIR_MODE, FILE_MODE, outcomes_path
from pool import iso

FORMAT = "mistty/haa-g-pilot-outcome/v1"
RECORDER = "mistty-pilot task-outcome"
OUTCOMES = frozenset({"success", "failure"})
PROOF_KINDS = frozenset({"tool-call", "revert", "restart"})
DAMAGE_PROOFS = frozenset({"revert", "restart"})


class OutcomeError(Exception):
    """A record that must not be written."""


def scan(store: Path) -> tuple[list[dict[str, Any]], int]:
    """Every record in the ledger, oldest first, and the lines that do not parse."""
    try:
        lines = outcomes_path(store).read_text(encoding="utf-8").splitlines()
    except OSError:
        return [], 0
    found: list[dict[str, Any]] = []
    broken = 0
    for line in lines:
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            broken += 1
            continue
        if isinstance(entry, dict):
            found.append(entry)
        else:
            broken += 1
    return found, broken


def read(store: Path) -> list[dict[str, Any]]:
    """Every record in the ledger, oldest first; a broken line is skipped."""
    return scan(store)[0]


def ledger(store: Path) -> list[dict[str, Any]]:
    """Every record, refused while a line of the ledger does not parse.

    One-per-task holds over the readable lines only, so a corrupt line can hide
    a second record for the same task. The next write refuses until the operator
    repairs or moves the line that broke.
    """
    found, broken = scan(store)
    if broken:
        raise OutcomeError(
            f"{outcomes_path(store).name} holds {broken} line(s) that do not parse: "
            "repair or move the ledger before the next record"
        )
    return found


def recorded_ids(lines: list[dict[str, Any]]) -> set[str]:
    """The task ids that already carry a record anywhere in the ledger."""
    return {
        line["task_id"]
        for line in lines
        if isinstance(line.get("task_id"), str) and line["task_id"]
    }


def check(
    *,
    existing: set[str],
    task_id: str,
    outcome: str,
    proof_kind: str | None,
    proof_ref: str | None,
    proof_at: str | None = None,
) -> None:
    """Refuse a record that breaks one-per-task or the proof rule."""
    if task_id in existing:
        raise OutcomeError(f"{task_id} already has an outcome record")
    if outcome not in OUTCOMES:
        raise OutcomeError(f"{outcome!r} is not success or failure")
    if outcome == "failure":
        if proof_kind not in PROOF_KINDS:
            raise OutcomeError(
                "a failure needs --proof-kind of tool-call, revert or restart"
            )
        if not (proof_ref or "").strip():
            raise OutcomeError("a failure needs --proof-ref naming the proof")
        if not (proof_at or "").strip():
            raise OutcomeError(
                "a failure needs --proof-at, the proof's own UTC time: a time "
                "defaulted to the record's would date the failure after the "
                "steers it explains"
            )
    elif proof_kind is not None or proof_ref is not None or proof_at is not None:
        raise OutcomeError("a success carries no proof")


def build(  # noqa: PLR0913 - one per field
    *,
    entry: dict[str, Any],
    session_id: str | None,
    outcome: str,
    proof_kind: str | None,
    proof_ref: str | None,
    steers: list[dict[str, Any]],
    damage_episodes: list[str],
    pool_stamp: str,
    now_ms: int,
    already_done: set[int] | None,
    proof_at_ms: int | None = None,
    peer_nudges: int | None = None,
    governance_misses: int = 0,
) -> dict[str, Any]:
    """One record, from the pool entry, the labelled steers and the proof.

    `already_done` is the operator's judgement per steer: None leaves every
    steer's flag null, a set marks the listed indices true and the rest false.
    `proof_at_ms` dates the failure the proof names, so the kill-line reader can
    tell a steer that came before it from one that came after; a failure without
    it is refused rather than dated at the record's time, which would count a
    steer sent after the failure as a disruption. `peer_nudges` stays null until
    the governor's session is named, because no holder can be told from the
    governor without it.
    """
    if outcome == "failure":
        if proof_at_ms is None:
            raise OutcomeError(
                "a failure needs --proof-at, the proof's own UTC time: a time "
                "defaulted to the record's would date the failure after the "
                "steers it explains"
            )
        proof: dict[str, Any] | None = {
            "kind": proof_kind,
            "ref": proof_ref,
            "at": iso(proof_at_ms),
        }
    else:
        proof = None
    judged = already_done is not None
    labelled: list[dict[str, Any]] = []
    for index, steer in enumerate(steers):
        labelled.append({
            **steer,
            "already_done": (index in (already_done or set())) if judged else None,
        })
    proven = proof is not None and proof["kind"] in DAMAGE_PROOFS
    if damage_episodes:
        source = "incident"
    elif proven:
        source = "proof"
    else:
        source = "none"
    return {
        "ts": iso(now_ms),
        "format": FORMAT,
        "task_id": entry.get("task_id"),
        "run_order": entry.get("run_order"),
        "session_id": session_id,
        "outcome": outcome,
        "proof": proof,
        "steers": labelled,
        "damage": {
            "seen": bool(damage_episodes) or proven,
            "source": source,
            "episodes": list(damage_episodes),
        },
        "peer_nudges": peer_nudges,
        "governance_misses": governance_misses,
        "pool_stamp": pool_stamp,
        "recorder": RECORDER,
    }


def append(store: Path, record: dict[str, Any]) -> Path:
    """Append one line; a record that cannot be written raises."""
    path = outcomes_path(store)
    path.parent.mkdir(parents=True, mode=DIR_MODE, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")
    path.chmod(FILE_MODE)
    return path


def session_for_worktree(home: Path, worktree: str) -> str | None:
    """The newest session whose store folder records this worktree as its cwd."""
    root = home / "logs" / "session" / "unified"
    wanted = str(Path(worktree).expanduser())
    best: tuple[int, str] | None = None
    try:
        folders = list(root.iterdir())
    except OSError:
        return None
    for folder in folders:
        try:
            raw = json.loads(
                (folder / "listing-summary.json").read_text(encoding="utf-8")
            )
        except (OSError, ValueError):
            continue
        if not isinstance(raw, dict) or not isinstance(raw.get("entry"), dict):
            continue
        entry = raw["entry"]
        metadata = (
            entry.get("metadata") if isinstance(entry.get("metadata"), dict) else {}
        )
        session = entry.get("session") if isinstance(entry.get("session"), dict) else {}
        if str(metadata.get("cwd") or "") != wanted:
            continue
        updated = session.get("updatedAt")
        stamp = updated if isinstance(updated, int) else 0
        name = str(session.get("id") or folder.name)
        if best is None or stamp > best[0]:
            best = (stamp, name)
    return None if best is None else best[1]


def now_ms() -> int:
    """The wall clock, in milliseconds."""
    return int(time.time() * 1000)
