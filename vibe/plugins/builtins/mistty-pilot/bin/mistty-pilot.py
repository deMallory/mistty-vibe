"""The steering pilot's one command: freeze the pool, record an outcome, read it.

    python3 bin/mistty-pilot.py freeze --pilot NAME --approved-by NAME --tasks FILE
    python3 bin/mistty-pilot.py verify
    python3 bin/mistty-pilot.py label TASK [--session ID]
    python3 bin/mistty-pilot.py task-outcome TASK success|failure [--proof-kind K]
        [--proof-ref R] [--proof-at TS] [--session ID] [--governor ID]
        [--already-done 1,3] [--note TEXT]
    python3 bin/mistty-pilot.py kill-line

A refusal prints `refused: <reason>` on stderr and exits 2. `label` prints one
numbered steer per line, newest first; the numbers are the ones
`--already-done` takes. `--governor` names the governor's session, which is
what tells a peer nudge from the governor's own steer. A failure needs
`--proof-kind`, `--proof-ref` and `--proof-at`; a failure without the proof's
own time is refused, since a time defaulted to the record's would date the
failure after the steers it explains.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

# Vibe digests the installed folder; a __pycache__ written into it breaks the pin.
sys.dont_write_bytecode = True

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import incidents  # noqa: E402 - the script's own sys.path insert comes first
import ledger  # noqa: E402
import outcome  # noqa: E402
import paths  # noqa: E402
import pool  # noqa: E402
import steers  # noqa: E402

USAGE = (
    "mistty-pilot.py freeze --pilot NAME --approved-by NAME --tasks FILE | "
    "verify | label TASK | task-outcome TASK success|failure | kill-line"
)


def refuse(error: Exception) -> int:
    """One refusal line on stderr, the exit code the brief fixes."""
    print(f"refused: {error}", file=sys.stderr)
    return 2


def read_tasks(path: Path) -> list[dict[str, object]]:
    """The tasks file: a JSON list, or an object holding `tasks`."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise pool.PoolError(f"the tasks file does not read: {error}") from error
    except ValueError as error:
        raise pool.PoolError(f"the tasks file does not parse: {error}") from error
    tasks = raw.get("tasks") if isinstance(raw, dict) else raw
    if not isinstance(tasks, list):
        raise pool.PoolError("the tasks file must be a list or an object holding tasks")
    return [task for task in tasks if isinstance(task, dict)]


def probe_worktree(worktree: str) -> str | None:
    """None when the worktree takes a write, else the refusal's reason."""
    target = Path(worktree).expanduser()
    if not target.is_dir():
        return f"{target} is not a directory"
    marker = target / ".mistty-pilot-probe"
    try:
        marker.write_text("probe\n", encoding="utf-8")
    except OSError as error:
        return f"{target}: {error.strerror or error}"
    finally:
        try:
            marker.unlink()
        except OSError:
            pass
    return None


def freeze(args: argparse.Namespace) -> int:
    """Write the one frozen pool and print its stamp."""
    frozen = pool.freeze(
        store=paths.store_root(),
        pilot=args.pilot,
        approved_by=args.approved_by,
        tasks=read_tasks(Path(args.tasks)),
        now_ms=outcome.now_ms(),
        steer_sources=args.steer_source or pool.STEER_SOURCES,
    )
    print(
        f"frozen {frozen['task_count']} task(s) at {frozen['frozen_at']}, "
        f"stamp {frozen['stamp']}"
    )
    return 0


def verify(args: argparse.Namespace) -> int:
    """Recompute the stamp and probe every pool worktree."""
    del args
    frozen = pool.frozen_pool(paths.store_root())
    print(f"stamp {frozen['stamp']} matches {frozen['task_count']} task(s)")
    refused = 0
    tasks = frozen.get("tasks")
    for task in tasks if isinstance(tasks, list) else []:
        worktree = str(task.get("worktree") or "")
        reason = probe_worktree(worktree)
        if reason is None:
            print(f"writable {worktree}")
        else:
            print(f"refused: {reason}", file=sys.stderr)
            refused += 1
    return 2 if refused else 0


def resolve_session(args: argparse.Namespace, entry: dict[str, object]) -> str | None:
    """The task's session: --session, else the newest one at the worktree."""
    if args.session:
        return str(args.session)
    worktree = entry.get("worktree")
    return (
        outcome.session_for_worktree(paths.home_dir(), str(worktree))
        if worktree
        else None
    )


def label(args: argparse.Namespace) -> int:
    """Print one numbered steer per line for the operator's judgement."""
    frozen = pool.frozen_pool(paths.store_root())
    entry = pool.entry_for(frozen, args.task_id)
    session = resolve_session(args, entry)
    if session is None:
        raise outcome.OutcomeError("no session for that task: pass --session")
    labelled = steers.labels(
        steers.read(paths.home_dir()), target=session, until_ms=outcome.now_ms()
    )
    print(f"{len(labelled)} steer(s) for {args.task_id} in session {session}")
    for index, steer in enumerate(labelled, start=1):
        print(
            f"{index} {steer['ts']} {steer['label']} "
            f"delivered={str(steer['delivered']).lower()} "
            f"granted={str(steer['granted']).lower()} step={steer['step']}"
        )
    return 0


def index_set(raw: str | None, count: int) -> set[int] | None:
    """The 1-based indices the operator judged, as 0-based; None when unjudged."""
    if raw is None:
        return None
    chosen: set[int] = set()
    for piece in raw.split(","):
        text = piece.strip()
        if not text:
            continue
        if not text.isdigit():
            raise outcome.OutcomeError(f"{text!r} is not a steer number")
        number = int(text)
        if number < 1 or number > count:
            raise outcome.OutcomeError(f"steer {number} is outside 1..{count}")
        chosen.add(number - 1)
    return chosen


def task_outcome(args: argparse.Namespace) -> int:  # noqa: PLR0914 - one per field
    """Write the one record for one pool task, with its labels and proof."""
    store = paths.store_root()
    home = paths.home_dir()
    frozen = pool.frozen_pool(store)
    entry = pool.entry_for(frozen, args.task_id)
    records = outcome.ledger(store)
    proof_at_ms = None
    if args.proof_at is not None:
        proof_at_ms = steers.epoch_ms(args.proof_at)
        if proof_at_ms is None:
            raise outcome.OutcomeError(
                f"--proof-at {args.proof_at!r} is not a UTC ISO 8601 stamp"
            )
    outcome.check(
        existing=outcome.recorded_ids(records),
        task_id=args.task_id,
        outcome=args.outcome,
        proof_kind=args.proof_kind,
        proof_ref=args.proof_ref,
        proof_at=args.proof_at,
    )
    session = resolve_session(args, entry)
    now = outcome.now_ms()
    lines = steers.read(home) if session is not None else []
    labelled = (
        steers.labels(lines, target=session, until_ms=now)
        if session is not None
        else []
    )
    governor = str(args.governor) if args.governor else None
    nudges = (
        steers.peer_nudges(lines, target=session, governor=governor)
        if session is not None and governor is not None
        else None
    )
    misses = (
        steers.governance_misses(lines, target=session) if session is not None else 0
    )
    rows = incidents.read(home)
    episodes: list[str] = []
    for steer in labelled:
        at = steers.epoch_ms(steer["ts"])
        found = (
            incidents.damage_after(rows, target=session or "", at_ms=at)
            if steer["delivered"] and at is not None
            else []
        )
        steer["damage_after"] = found
        episodes.extend(found)
    record = outcome.build(
        entry=entry,
        session_id=session,
        outcome=args.outcome,
        proof_kind=args.proof_kind,
        proof_ref=args.proof_ref,
        steers=labelled,
        damage_episodes=episodes,
        pool_stamp=str(frozen["stamp"]),
        now_ms=now,
        already_done=index_set(args.already_done, len(labelled)),
        proof_at_ms=proof_at_ms,
        peer_nudges=nudges,
        governance_misses=misses,
    )
    if args.note:
        record["note"] = str(args.note)
    written = outcome.append(store, record)
    print(
        f"recorded {args.task_id} {args.outcome} with "
        f"{len(labelled)} steer(s) into {written}"
    )
    return 0


def kill_line(args: argparse.Namespace) -> int:
    """Print the counts and one verdict per S10 line; writes nothing."""
    del args
    store = paths.store_root()
    frozen = pool.frozen_pool(store)
    summary = ledger.summarise(frozen, outcome.read(store))
    print(
        f"{summary['recorded']}/{summary['tasks']} task(s) recorded, "
        f"{summary['steers_delivered']} delivered steer(s)"
    )
    for verdict in ledger.verdicts(summary):
        print(f"{verdict['state']}: {verdict['line']} ({verdict['detail']})")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """The command's arguments."""
    parser = argparse.ArgumentParser(prog="mistty-pilot", description=USAGE)
    sub = parser.add_subparsers(dest="command", required=True)

    freeze_cmd = sub.add_parser("freeze", help="write the one frozen pool")
    freeze_cmd.add_argument("--pilot", required=True)
    freeze_cmd.add_argument("--approved-by", required=True)
    freeze_cmd.add_argument("--tasks", required=True)
    freeze_cmd.add_argument("--steer-source", action="append")
    freeze_cmd.set_defaults(handler=freeze)

    verify_cmd = sub.add_parser(
        "verify", help="recompute the stamp and probe worktrees"
    )
    verify_cmd.set_defaults(handler=verify)

    label_cmd = sub.add_parser("label", help="list the steers one task received")
    label_cmd.add_argument("task_id")
    label_cmd.add_argument("--session")
    label_cmd.set_defaults(handler=label)

    outcome_cmd = sub.add_parser("task-outcome", help="write one task's outcome record")
    outcome_cmd.add_argument("task_id")
    outcome_cmd.add_argument("outcome", choices=sorted(outcome.OUTCOMES))
    outcome_cmd.add_argument("--proof-kind", choices=sorted(outcome.PROOF_KINDS))
    outcome_cmd.add_argument("--proof-ref")
    outcome_cmd.add_argument(
        "--proof-at", help="the proof's UTC time, as a Z stamp; required on a failure"
    )
    outcome_cmd.add_argument("--session")
    outcome_cmd.add_argument("--governor", help="the governor's session id")
    outcome_cmd.add_argument("--already-done")
    outcome_cmd.add_argument("--note")
    outcome_cmd.set_defaults(handler=task_outcome)

    line_cmd = sub.add_parser("kill-line", help="print the three S10 lines")
    line_cmd.set_defaults(handler=kill_line)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run one command; a pool or record refusal exits 2."""
    args = build_parser().parse_args(argv)
    try:
        return int(args.handler(args))
    except (pool.PoolError, outcome.OutcomeError) as error:
        return refuse(error)


if __name__ == "__main__":
    sys.exit(main())
