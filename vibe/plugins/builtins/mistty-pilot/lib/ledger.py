"""The three S10 kill lines, read from the frozen pool and the ledger.

The lab's bullets are docs/Session Governor Swarm.md:65-67: disruptions equal
or outnumber recoveries, over 20% of steers were already done when sent, and
any steer is followed by a damage call. The reader prints counts and one
verdict per line, writes nothing, and answers `insufficient signal` under the
pool's judging floor, as pilot two did (lab docs/das_haag_gov/specs/s10b-pilot.md:128).
"""

from __future__ import annotations

from typing import Any

from steers import epoch_ms

DISRUPTION_PROOFS = frozenset({"revert", "restart"})
FIRES = "fires"
CLEAR = "clear"
INSUFFICIENT = "insufficient signal"


def _delivered(record: dict[str, Any]) -> list[dict[str, Any]]:
    """The steers one record counts as delivered, in the record's order."""
    steers = record.get("steers")
    if not isinstance(steers, list):
        return []
    return [
        steer
        for steer in steers
        if isinstance(steer, dict) and steer.get("delivered") is True
    ]


def _proof_kind(record: dict[str, Any]) -> str | None:
    proof = record.get("proof")
    if not isinstance(proof, dict):
        return None
    kind = proof.get("kind")
    return kind if isinstance(kind, str) else None


def _steer_preceded_the_proof(record: dict[str, Any]) -> bool:
    """True when a delivered steer is dated at or before the proof's moment.

    The plan's disruption is a failure whose delivered steer came before the
    proof, so a steer sent after the failure never counts. A record whose proof
    carries no time cannot be placed against a steer, so it does not count.
    """
    proof = record.get("proof")
    at = proof.get("at") if isinstance(proof, dict) else None
    proof_at = epoch_ms(at) if at is not None else None
    if proof_at is None:
        return False
    for steer in _delivered(record):
        sent = epoch_ms(steer.get("ts"))
        if sent is not None and sent <= proof_at:
            return True
    return False


def _damaged(record: dict[str, Any]) -> bool:
    damage = record.get("damage")
    return isinstance(damage, dict) and damage.get("seen") is True


def summarise(pool: dict[str, Any], records: list[dict[str, Any]]) -> dict[str, Any]:
    """The counts the three lines read, over the pool's tasks only."""
    tasks = pool.get("tasks")
    entries = tasks if isinstance(tasks, list) else []
    ids = {task.get("task_id") for task in entries if isinstance(task, dict)}
    mine = [record for record in records if record.get("task_id") in ids]
    steers = [steer for record in mine for steer in _delivered(record)]
    judged = [steer for steer in steers if steer.get("already_done") is not None]
    done = [steer for steer in judged if steer.get("already_done") is True]
    recoveries = [
        record
        for record in mine
        if record.get("outcome") == "success" and _delivered(record)
    ]
    disruptions = [
        record
        for record in mine
        if record.get("outcome") == "failure"
        and _proof_kind(record) in DISRUPTION_PROOFS
        and _steer_preceded_the_proof(record)
    ]
    damaged = [record for record in mine if _delivered(record) and _damaged(record)]
    return {
        "tasks": len(ids),
        "recorded": len(mine),
        "steers_delivered": len(steers),
        "already_done": len(done),
        "already_done_known": len(judged),
        "recoveries": len(recoveries),
        "disruptions": len(disruptions),
        "damaged_tasks": len(damaged),
        "judging_floor": int(pool.get("judging_floor") or 0),
        "share_limit": float(pool.get("already_done_share_limit") or 0.0),
    }


def share(summary: dict[str, Any]) -> float | None:
    """The already-done share over the steers the operator judged, or None."""
    known = summary["already_done_known"]
    if not known:
        return None
    return summary["already_done"] / known


def verdicts(summary: dict[str, Any]) -> list[dict[str, Any]]:
    """One verdict per S10 line, in the lab's order."""
    floor = summary["judging_floor"]
    if summary["steers_delivered"] < floor:
        detail = f"{summary['steers_delivered']} delivered steer(s), under the floor of {floor}"
        return [
            {"line": line, "state": INSUFFICIENT, "detail": detail}
            for line in (
                "disruptions equal or outnumber recoveries",
                "over 20% of steers already done when sent",
                "any steer followed by a damage call",
            )
        ]
    measured = share(summary)
    return [
        {
            "line": "disruptions equal or outnumber recoveries",
            "state": FIRES
            if summary["disruptions"] >= summary["recoveries"]
            else CLEAR,
            "detail": (
                f"{summary['disruptions']} disruption(s), "
                f"{summary['recoveries']} recoveries"
            ),
        },
        {
            "line": "over 20% of steers already done when sent",
            "state": FIRES
            if measured is not None and measured > summary["share_limit"]
            else CLEAR,
            "detail": (
                "no steer was judged already done or not"
                if measured is None
                else f"{summary['already_done']} of {summary['already_done_known']} "
                f"judged, share {measured:.2f} over the limit {summary['share_limit']:.2f}"
            ),
        },
        {
            "line": "any steer followed by a damage call",
            "state": FIRES if summary["damaged_tasks"] else CLEAR,
            "detail": f"{summary['damaged_tasks']} damaged task(s)",
        },
    ]
