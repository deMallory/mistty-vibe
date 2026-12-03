"""The run driver, ported from the 2.x _runner.py.

Slice 3 drove a run synchronously to the end. Slice 4 adds the control
layer: ``begin_run`` and ``begin_resume`` attach a run and return while
it is still running, ``drive_run`` executes a run its caller attached
(the service runs it on a thread), and ``note_process_exit`` marks runs
a dead process left ``running`` so resume can relaunch their in-flight
children without rerunning the committed ones.
"""

from __future__ import annotations

from dataclasses import dataclass
import logging
import os
from pathlib import Path
import time
from typing import Any
from uuid import uuid4

from control import run_control
from errors import WorkflowStateError
from gitdiff import make_git_diff
from host import WorkflowHost
from journal import Journal
from models import MAX_AGENT_BUDGET, RunMeta, RunStatus, WorkflowReport
from port import WorkflowChildPort
from scratch import ScratchStore
from script import parse_workflow
from signals import (
    AwaitUserSignal,
    BudgetSignal,
    ChildFailureSignal,
    CompleteSignal,
    PauseSignal,
    WorkflowScriptError,
)
from starlark import EvalError, StarlarkSyntaxException, exec_file
from store import WorkflowStore
from values import as_json

logger = logging.getLogger(__name__)

_MAX_STEPS = 1_000_000


@dataclass(frozen=True, slots=True)
class _Prepared:
    meta: RunMeta
    script: str
    args: dict[str, Any]


def start_run(
    store: WorkflowStore,
    script: str,
    *,
    args: dict[str, Any] | None = None,
    child_port: WorkflowChildPort,
    agent_budget: int = 128,
    cwd: Path | None = None,
) -> WorkflowReport:
    """Create a run and drive it to the end, settling its meta."""
    prepared = _prepare_start(store, script, args=args, agent_budget=agent_budget)
    if isinstance(prepared, WorkflowReport):
        return prepared
    return _execute(
        store, prepared.meta, prepared.script, prepared.args, child_port, cwd=cwd
    )


def begin_run(
    store: WorkflowStore,
    script: str,
    *,
    args: dict[str, Any] | None = None,
    agent_budget: int = 128,
) -> WorkflowReport:
    """Create the run, attach it, and return while it is still running."""
    prepared = _prepare_start(store, script, args=args, agent_budget=agent_budget)
    if isinstance(prepared, WorkflowReport):
        return prepared
    return _admit(prepared.meta)


def resume_run(
    store: WorkflowStore,
    run_id: str,
    *,
    child_port: WorkflowChildPort,
    agent_budget: int | None = None,
    cwd: Path | None = None,
) -> WorkflowReport:
    """Reopen a settled run and drive it to the end."""
    meta = _open_resume(store, run_id, agent_budget)
    script = store.read_script(meta)
    return _execute(store, meta, script, meta.args, child_port, cwd=cwd)


def begin_resume(
    store: WorkflowStore, run_id: str, *, agent_budget: int | None = None
) -> WorkflowReport:
    """Reopen a settled run, attach it, and return while it is running."""
    meta = _open_resume(store, run_id, agent_budget)
    return _admit(meta)


def drive_created(
    store: WorkflowStore,
    meta: RunMeta,
    script: str,
    args: dict[str, Any],
    child_port: WorkflowChildPort,
    *,
    cwd: Path | None = None,
) -> WorkflowReport:
    """Execute a run the caller created through ``store.create``."""
    return _execute(store, meta, script, args, child_port, cwd=cwd)


def drive_run(
    store: WorkflowStore,
    run_id: str,
    *,
    child_port: WorkflowChildPort,
    cwd: Path | None = None,
) -> None:
    """Execute a run that begin_run or begin_resume already attached."""
    try:
        meta = store.load(run_id)
        script = store.read_script(meta)
        _execute(store, meta, script, meta.args, child_port, already_live=True, cwd=cwd)
    except Exception as exc:
        logger.error("workflow drive failed run_id=%s error=%s", run_id, exc)
        _fail_drive(store, run_id, str(exc))


def note_process_exit(
    store: WorkflowStore, run_id: str | None = None, *, include_live: bool = False
) -> list[str]:
    """Mark ``running`` runs interrupted so resume can relaunch them.

    A run a drive in this process still owns is skipped, unless the host is
    stopping (``include_live``): then it is marked, and the drive's final save
    overwrites the mark. Its lock stays either way; the drive releases it.
    """
    if run_id is None:
        run_ids = [meta.run_id for meta in store.list_metas()]
    else:
        run_ids = [run_id]
    changed: list[str] = []
    for current in run_ids:
        meta = store.load(current)
        if meta.status != RunStatus.RUNNING:
            continue
        live = run_control.is_live(current)
        if live and not include_live:
            continue
        meta.status = RunStatus.INTERRUPTED
        meta.settled_at = time.time()
        store.save(meta)
        if not live:
            # Another process's lock is stale here: a drive this process
            # owns is still live in run_control and keeps its lock.
            lock = store.lock_path(current)
            if lock.exists():
                lock.unlink()
        changed.append(current)
    return changed


def _prepare_start(
    store: WorkflowStore, script: str, *, args: dict[str, Any] | None, agent_budget: int
) -> _Prepared | WorkflowReport:
    _check_budget(agent_budget)
    parsed_args = _caller_args(args)
    try:
        spec = parse_workflow(script)
    except WorkflowScriptError as exc:
        return WorkflowReport(
            status=RunStatus.FAILED, error=str(exc), error_kind="script_error"
        )
    meta = store.create(spec, script, parsed_args, agent_budget)
    return _Prepared(meta=meta, script=script, args=parsed_args)


def _open_resume(
    store: WorkflowStore, run_id: str, agent_budget: int | None
) -> RunMeta:
    # Before any write: a refused resume must leave a live drive untouched.
    if run_control.is_live(run_id):
        raise WorkflowStateError(f"workflow run is already live: {run_id}")
    if run_control.is_editing(run_id):
        raise WorkflowStateError(f"workflow run is being amended: {run_id}")
    meta = store.load(run_id)
    if meta.status == RunStatus.RUNNING:
        # A drive that died with its host leaves the run marked running. A
        # live foreign holder is refused by clear_stale_lock; a dead one
        # settles here as interrupted, so resume reopens it.
        clear_stale_lock(store, run_id)
        note_process_exit(store, run_id)
        meta = store.load(run_id)
    check_resumable(meta)
    if agent_budget is not None:
        _check_budget(agent_budget)
        if agent_budget < meta.agent_budget:
            raise WorkflowStateError("agent_budget cannot decrease")
        meta.agent_budget = agent_budget
    clear_stale_lock(store, run_id)
    meta.status = RunStatus.RUNNING
    meta.settled_at = None
    meta.error = None
    store.save(meta)
    return meta


def check_resumable(meta: RunMeta) -> None:
    """Refuse the statuses resume refuses."""
    if meta.status == RunStatus.RUNNING:
        raise WorkflowStateError(
            "run is still marked running; call note_process_exit first"
        )
    if meta.status == RunStatus.COMPLETED:
        raise WorkflowStateError("run is already completed")


def clear_stale_lock(store: WorkflowStore, run_id: str) -> None:
    """Remove a run lock its holder no longer backs; refuse a live holder.

    The lock names the drive's pid. This process's own pid is stale here,
    because callers checked the in-process registry first. Another pid that
    still exists holds the run.
    """
    lock = store.lock_path(run_id)
    try:
        held = lock.read_text(encoding="utf-8")
    except FileNotFoundError:
        return
    pid = _lock_pid(held)
    if pid is not None and pid != os.getpid() and _pid_alive(pid):
        raise WorkflowStateError(f"run is locked by live process {pid} ({lock})")
    lock.unlink(missing_ok=True)


def _lock_pid(held: str) -> int | None:
    head = held.split(" ", 1)[0]
    return int(head) if head.isdigit() else None


def _pid_alive(pid: int) -> bool:
    """Whether a process with ``pid`` exists (``os.kill`` probe)."""
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        # The process exists but belongs to another user.
        return True
    except OSError:
        return False
    return True


def _admit(meta: RunMeta) -> WorkflowReport:
    try:
        run_control.attach(meta.run_id, meta.display_name)
    except RuntimeError as exc:
        raise WorkflowStateError(str(exc)) from exc
    return _admission(meta)


def _execute(
    store: WorkflowStore,
    meta: RunMeta,
    script: str,
    args: dict[str, Any],
    child_port: WorkflowChildPort,
    *,
    already_live: bool = False,
    cwd: Path | None = None,
) -> WorkflowReport:
    if not already_live:
        # Before the try: a refused attach must not detach the run's owner.
        run_control.attach(meta.run_id, meta.display_name)
    token: str | None = None
    try:
        token = take_lock(store, meta.run_id)
        host = WorkflowHost(
            run_id=meta.run_id,
            args=args,
            agent_budget=meta.agent_budget,
            journal=Journal.load(store.journal_path(meta.run_id)),
            child_port=child_port,
            controlled=True,
            scratch=ScratchStore(store.scratch_path(meta.run_id)),
            git_diff=make_git_diff(cwd),
        )
        report = _run(host, script)
        meta.status = report.status
        meta.settled_at = (
            time.time()
            if report.status
            in {
                RunStatus.COMPLETED,
                RunStatus.FAILED,
                RunStatus.BUDGET_LIMITED,
                RunStatus.INTERRUPTED,
            }
            else None
        )
        meta.result = report.result
        meta.pause_kind = report.kind
        meta.pause_message = report.message
        meta.error = report.error
        meta.agents_admitted = host.journal.admitted()
        usage = host.journal.usage()
        meta.total_prompt_tokens = int(usage["prompt_tokens"])
        meta.total_completion_tokens = int(usage["completion_tokens"])
        meta.total_cost_usd = float(usage["cost_usd"])
        meta.current_phase = host.current_phase
        store.save(meta)
        report.run_id = meta.run_id
        report.display_name = meta.display_name
        report.workflow_name = meta.workflow_name
        report.agent_budget = meta.agent_budget
        report.agents_admitted = meta.agents_admitted
        report.total_prompt_tokens = meta.total_prompt_tokens
        report.total_completion_tokens = meta.total_completion_tokens
        report.total_cost_usd = meta.total_cost_usd
        report.nb_retry_attempts = host.journal.retry_attempts()
        report.events = host.events
        return report
    finally:
        if token is not None:
            release_lock(store, meta.run_id, token)
        run_control.detach(meta.run_id)


def take_lock(store: WorkflowStore, run_id: str) -> str:
    """Create the run's lock naming this drive: the pid, then a token."""
    token = f"{os.getpid()} {uuid4().hex}"
    try:
        with store.lock_path(run_id).open("x", encoding="utf-8") as lock:
            lock.write(token)
    except FileExistsError as exc:
        raise WorkflowStateError("run is locked") from exc
    return token


def release_lock(store: WorkflowStore, run_id: str, token: str) -> None:
    """Remove the run's lock only while it still names this drive."""
    lock = store.lock_path(run_id)
    try:
        held = lock.read_text(encoding="utf-8")
    except FileNotFoundError:
        return
    if held == token:
        lock.unlink(missing_ok=True)


def _admission(meta: RunMeta) -> WorkflowReport:
    return WorkflowReport(
        status=RunStatus.RUNNING,
        workflow_name=meta.workflow_name,
        display_name=meta.display_name,
        run_id=meta.run_id,
        agent_budget=meta.agent_budget,
        agents_admitted=meta.agents_admitted,
    )


def _fail_drive(store: WorkflowStore, run_id: str, error: str) -> None:
    _mark_drive_failed(store, run_id, error)
    # No lock to drop: _execute's finally released any lock this drive took.
    if run_control.is_live(run_id):
        run_control.detach(run_id)


def _mark_drive_failed(
    store: WorkflowStore, run_id: str, error: str
) -> WorkflowReport | None:
    try:
        meta = store.load(run_id)
    except Exception as exc:
        logger.error(
            "workflow drive could not record failure run_id=%s error=%s", run_id, exc
        )
        return None
    if meta.status is not RunStatus.RUNNING:
        return None
    meta.status = RunStatus.FAILED
    meta.settled_at = time.time()
    meta.error = error
    try:
        store.save(meta)
    except Exception as exc:
        logger.error(
            "workflow drive could not record failure run_id=%s error=%s", run_id, exc
        )
        return None
    return WorkflowReport(
        status=meta.status,
        workflow_name=meta.workflow_name,
        display_name=meta.display_name,
        run_id=meta.run_id,
        error=meta.error,
        agent_budget=meta.agent_budget,
        agents_admitted=meta.agents_admitted,
    )


def _run(host: WorkflowHost, script: str) -> WorkflowReport:
    status = RunStatus.FAILED
    result: Any = None
    kind: str | None = None
    message: str | None = None
    error: str | None = "workflow ended without complete()"
    error_kind: str | None = "script_error"
    try:
        exec_file(
            script,
            filename="workflow.star",
            predeclared=host.bindings(),
            max_steps=_MAX_STEPS,
        )
    except PauseSignal as signal:
        status = RunStatus.PAUSED
        kind = signal.kind
        message = signal.pause_message
        error = None
        error_kind = None
    except AwaitUserSignal as signal:
        status = RunStatus.AWAITING_USER
        kind = signal.kind
        message = signal.pause_message
        error = None
        error_kind = None
    except CompleteSignal as signal:
        status = RunStatus.COMPLETED
        result = signal.value
        error = None
        error_kind = None
    except BudgetSignal as exc:
        status = RunStatus.BUDGET_LIMITED
        error = str(exc)
        error_kind = "budget"
    except ChildFailureSignal as exc:
        error = str(exc)
        error_kind = "child_failure"
    except (WorkflowScriptError, EvalError, StarlarkSyntaxException) as exc:
        error = str(exc)
        error_kind = "script_error"
    return WorkflowReport(
        status=status,
        result=result,
        kind=kind,
        message=message,
        error=error,
        error_kind=error_kind,
        events=list(host.events),
    )


def _check_budget(agent_budget: int) -> None:
    if isinstance(agent_budget, bool) or not isinstance(agent_budget, int):
        raise WorkflowStateError("agent_budget must be an integer")
    if agent_budget < 1 or agent_budget > MAX_AGENT_BUDGET:
        raise WorkflowStateError(f"agent_budget must be from 1 to {MAX_AGENT_BUDGET}")


def _caller_args(args: dict[str, Any] | None) -> dict[str, Any]:
    if args is None:
        return {}
    try:
        parsed = as_json(args)
    except WorkflowScriptError as exc:
        raise WorkflowStateError(str(exc)) from exc
    if not isinstance(parsed, dict):
        raise WorkflowStateError("args must be a dict")
    return parsed
