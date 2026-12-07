"""The Starlark host bindings, journaling and schema judging, ported from 2.x.

Port notes (plan MTY-1201): `apply_worktree` is removed and calls it loudly
(plan Q2); `telemetry` is journaled and never sent (Q3); the owned-host pieces
of the 2.x kernel (lookup re-attach, gate pass-through beyond validate) ride
the WorkflowChildPort seam.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from concurrent.futures import (
    FIRST_COMPLETED,
    Future,
    ThreadPoolExecutor,
    wait as futures_wait,
)
from dataclasses import dataclass
import hashlib
import json
import logging
import re
from typing import Any, NoReturn

from control import run_control
from gitdiff import require_commit
from journal import Journal
from models import (
    DEFAULT_MAX_IN_FLIGHT,
    MAX_AGENT_BUDGET,
    AgentRequest,
    AgentResult,
    CapabilityMode,
    ChildSnapshot,
    JournalAction,
    JournalLine,
    JournalOp,
    RunEvent,
)
from port import WorkflowChildPort
from schema import conform_output, parse_output_schema
from scratch import ScratchStore
from signals import (
    AwaitUserSignal,
    BudgetSignal,
    ChildBindingChangedSignal,
    ChildCutShortSignal,
    ChildFailureSignal,
    CompleteSignal,
    PauseSignal,
    WorkflowScriptError,
)
from starlark import BuiltinFunction, to_value
from values import as_json

logger = logging.getLogger(__name__)


def _humanize_agent_name(name: str) -> str:
    """A roster label from an agent type name: split words, title case."""
    return " ".join(word.capitalize() for word in re.split(r"[-_]", name) if word)


_MAX_PROMPT = 100_000
_MAX_LABEL = 120
_MAX_MESSAGE = 2_000
_MAX_LOG = 4_000
_MAX_GATES = 32
_OPTIONS = (
    "label",
    "capability_mode",
    "output_schema",
    "isolation_worktree",
    "retry",
    "agent_type",
    "model",
    "thinking",
    "max_output_tokens",
    "max_turns",
    "integrations",
)
# Modes whose child reaches the parent's MCP and connector tools unless the
# job says otherwise. Execute already grants bash, so they widen nothing.
_INTEGRATION_MODES = frozenset({"execute", "all"})
_AGENT_TYPE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
_MAX_AGENT_TYPE = 64
_MAX_MODEL = 64
_THINKING = frozenset({"off", "low", "medium", "high", "max"})
_MAX_OUTPUT_TOKENS = 1_000_000
_MAX_TURNS = 10_000
MAX_TELEMETRY_EVENTS = 64
_MAX_TELEMETRY_PROPS_BYTES = 4096
_TELEMETRY_NAME = re.compile(r"^[a-z0-9]([a-z0-9._-]{0,62}[a-z0-9])?$")
_SCHEMA_REPLY = (
    "one JSON value that matches the JSON Schema below, with no prose before "
    "or after it and no code fence around it"
)
_STOP_POLL_SECONDS = 0.2
_INTERRUPT_GRACE_SECONDS = 5.0


@dataclass(frozen=True, slots=True)
class _ChildSpec:
    prompt: str
    label: str | None = None
    capability_mode: CapabilityMode = "read-only"
    output_schema: dict[str, Any] | None = None
    isolation_worktree: bool = False
    retry: int = 0
    agent_type: str | None = None
    model: str | None = None
    thinking: str | None = None
    max_output_tokens: int | None = None
    max_turns: int | None = None
    integrations: bool = False


@dataclass(frozen=True, slots=True)
class _PanelWait:
    slot: int
    attempt: int
    spec: _ChildSpec
    session_id: str


_KINDS = {
    "user": "user",
    "back_off": "back_off",
    "backoff": "back_off",
    "no_progress": "no_progress",
    "verification": "verification",
    "blocked": "verification",
    "infra": "infra",
}


class WorkflowHost:
    def __init__(  # noqa: PLR0913
        self,
        *,
        run_id: str,
        args: dict[str, Any],
        agent_budget: int,
        journal: Journal,
        child_port: WorkflowChildPort,
        controlled: bool = False,
        enforce_schema: bool = True,
        pass_gates: bool = False,
        max_in_flight: int = DEFAULT_MAX_IN_FLIGHT,
        on_phase: Callable[[str], None] | None = None,
        scratch: ScratchStore | None = None,
        git_diff: Callable[[str], str] | None = None,
        on_telemetry: Callable[[str, dict[str, Any]], None] | None = None,
    ) -> None:
        self.run_id = run_id
        self.args = args
        self.agent_budget = agent_budget
        self.journal = journal
        self.child_port = child_port
        self.controlled = controlled
        self.enforce_schema = enforce_schema
        self.pass_gates = pass_gates
        if max_in_flight < 1:
            raise WorkflowScriptError("max_in_flight must be at least 1")
        self.max_in_flight = max_in_flight
        self.on_phase = on_phase
        self.scratch = scratch
        self.git_diff = git_diff
        self.on_telemetry = on_telemetry
        self.seq = 0
        self.current_phase: str | None = None
        self.replaying = bool(journal.lines)
        self.events: list[RunEvent] = []
        self.gates: list[tuple[str, str]] = []
        # Set once a host stop cut a child short: nothing new launches, and the
        # run settles paused even with no pause request pending.
        self.host_cut = False

    def bindings(self) -> dict[str, Any]:
        return {
            "agent": BuiltinFunction("agent", self.agent),
            "parallel": BuiltinFunction("parallel", self.parallel),
            "phase": BuiltinFunction("phase", self.phase),
            "log": BuiltinFunction("log", self.log),
            "complete": BuiltinFunction("complete", self.complete),
            "pause": BuiltinFunction("pause", self.pause),
            "await_user": BuiltinFunction("await_user", self.await_user),
            "budget": BuiltinFunction("budget", self.budget),
            "apply_worktree": BuiltinFunction("apply_worktree", self.apply_worktree),
            "json_encode": BuiltinFunction("json_encode", self.json_encode),
            "write_scratch": BuiltinFunction("write_scratch", self.write_scratch),
            "read_scratch": BuiltinFunction("read_scratch", self.read_scratch),
            "scratch_path": BuiltinFunction("scratch_path", self.scratch_path),
            "git_diff_since": BuiltinFunction("git_diff_since", self.git_diff_since),
            "telemetry": BuiltinFunction("telemetry", self.telemetry),
            "args": to_value(self.args),
        }

    def agent(  # noqa: PLR0913, PLR0917 - one parameter per Starlark option
        self,
        prompt: Any,
        opts: Any = None,
        label: Any = None,
        capability_mode: Any = None,
        output_schema: Any = None,
        isolation_worktree: Any = None,
        retry: Any = None,
        agent_type: Any = None,
        model: Any = None,
        thinking: Any = None,
        max_output_tokens: Any = None,
        max_turns: Any = None,
        integrations: Any = None,
    ) -> Any:
        self._control_point()
        spec = _child_spec(
            prompt,
            opts,
            {
                "label": label,
                "capability_mode": capability_mode,
                "output_schema": output_schema,
                "isolation_worktree": isolation_worktree,
                "retry": retry,
                "agent_type": agent_type,
                "model": model,
                "thinking": thinking,
                "max_output_tokens": max_output_tokens,
                "max_turns": max_turns,
                "integrations": integrations,
            },
            kind="agent",
        )
        seq = self._take_seq()
        self._check_op(seq, JournalOp.AGENT)
        public = self._resolve(seq, None, spec, JournalOp.AGENT)
        return to_value(public)

    def parallel(self, jobs: Any) -> Any:
        self._control_point()
        parsed = _jobs(jobs)
        seq = self._take_seq()
        self._check_op(seq, JournalOp.PARALLEL)
        if (
            parsed
            and not self._lines(seq, None)
            and not any(line.seq == seq for line in self.journal.lines)
        ):
            self._require_budget(len(parsed))
        if not parsed:
            self._mark_empty(seq)
            return to_value([])
        return self._panel(seq, parsed)

    def _panel(self, seq: int, specs: list[_ChildSpec]) -> Any:
        values: list[Any] = [None] * len(specs)
        pending = list(range(len(specs)))
        waiting: dict[Future, _PanelWait] = {}
        pool = ThreadPoolExecutor(max_workers=min(self.max_in_flight, len(specs)))
        stopped = False
        try:
            while pending or waiting:
                while (
                    pending
                    and len(waiting) < self.max_in_flight
                    and not self._control_requested()
                    and not self.host_cut
                ):
                    slot = pending.pop(0)
                    outcome = self._prepare_slot(
                        seq, slot, specs[slot], JournalOp.PARALLEL
                    )
                    if isinstance(outcome, _PanelWait):
                        waiting[
                            pool.submit(self.child_port.wait, outcome.session_id)
                        ] = outcome
                    else:
                        values[slot] = None if not outcome["success"] else outcome
                if not waiting:
                    break
                done, stopped = self._next_waits({
                    future: panel_wait.session_id
                    for future, panel_wait in waiting.items()
                })
                for future in done:
                    panel_wait = waiting.pop(future)
                    if stopped and self._cut_short(
                        future,
                        seq,
                        panel_wait.slot,
                        panel_wait.attempt,
                        JournalOp.PARALLEL,
                        panel_wait.session_id,
                        panel_wait.spec.label,
                    ):
                        continue
                    public = self._settled_wait(future, seq, panel_wait)
                    if public is None:
                        # A retry, or a child a stop or a host stop cut short;
                        # neither launches anything, so the slot waits for resume.
                        pending.append(panel_wait.slot)
                    else:
                        values[panel_wait.slot] = (
                            None if not public["success"] else public
                        )
                if stopped:
                    break
        finally:
            pool.shutdown(wait=not stopped)
        if self.host_cut:
            self._stop_now()
        self._control_point()
        return to_value(values)

    def _control_requested(self) -> bool:
        return self.controlled and run_control.pending(self.run_id) is not None

    def _stop_pending(self) -> bool:
        return self.controlled and run_control.pending(self.run_id) == "stop"

    def _next_waits(
        self, waiting: Mapping[Future[AgentResult], str]
    ) -> tuple[set[Future[AgentResult]], bool]:
        """Wait for the next child to finish, or for a stop to cut them short.

        A pause lets the children finish. A stop interrupts every unfinished
        child, then gives their waits a bounded grace before the run settles
        stopped, so a child that ignores the interrupt cannot hold the run.
        Returns the finished waits and whether a stop ended the wait.
        """
        if not self.controlled:
            done, _unfinished = futures_wait(waiting, return_when=FIRST_COMPLETED)
            return done, False
        while not self._stop_pending():
            done, _unfinished = futures_wait(
                waiting, timeout=_STOP_POLL_SECONDS, return_when=FIRST_COMPLETED
            )
            if done:
                return done, False
        for future, session_id in waiting.items():
            if not future.done():
                self._interrupt(session_id)
        done, _unfinished = futures_wait(waiting, timeout=_INTERRUPT_GRACE_SECONDS)
        return done, True

    def _interrupt(self, session_id: str) -> None:
        try:
            self.child_port.interrupt(session_id)
        except Exception:
            # The stop still settles the run; resume's lookup decides this child.
            logger.warning(
                "Workflow stop could not interrupt child session_id=%s",
                session_id,
                exc_info=True,
            )

    def _cut_short(
        self,
        future: Future[AgentResult],
        seq: int,
        slot: int | None,
        attempt: int,
        op: JournalOp,
        session_id: str,
        label: str | None,
    ) -> bool:
        """Whether a stop cut this child short, so its result is not committed.

        A child that finished before the interrupt landed keeps its result. A
        child the interrupt cancelled is journaled abandoned, so a resume starts
        it again under a new invocation. A child that is still running, or whose
        wait failed, stays in flight for resume's lookup to decide.
        """
        if not future.done() or future.exception() is not None:
            return True
        if not future.result().cancelled:
            return False
        self._abandon(seq, slot, attempt, op, session_id, label)
        return True

    def _abandon(
        self,
        seq: int,
        slot: int | None,
        attempt: int,
        op: JournalOp,
        session_id: str,
        label: str | None,
    ) -> None:
        self._append(
            JournalLine(
                seq=seq,
                op=op,
                action=JournalAction.ABANDON,
                attempt=attempt,
                slot=slot,
                child_session_id=session_id,
                label=label,
            )
        )

    def _child_wait(
        self,
        call: Callable[[], AgentResult],
        seq: int,
        slot: int | None,
        attempt: int,
        op: JournalOp,
        session_id: str,
        label: str | None,
    ) -> AgentResult | None:
        """Wait for one child, or return None when a stop or a host stop cut it short.

        `call` is the blocking port call: the child's first wait or its restate
        turn.
        """
        try:
            if not self.controlled:
                return call()
            pool = ThreadPoolExecutor(max_workers=1)
            try:
                future = pool.submit(call)
                _done, stopped = self._next_waits({future: session_id})
                if stopped and self._cut_short(
                    future, seq, slot, attempt, op, session_id, label
                ):
                    return None
                return future.result()
            finally:
                pool.shutdown(wait=False)
        except ChildCutShortSignal:
            self._cut_by_host(seq, slot, attempt, op, session_id, label)
            return None

    def _cut_by_host(
        self,
        seq: int,
        slot: int | None,
        attempt: int,
        op: JournalOp,
        session_id: str,
        label: str | None,
    ) -> None:
        """Journal a child a host stop cut short as abandoned, never committed.

        Its result is the teardown's, not the child's judgment, so neither the
        script nor `retry` sees it; resume starts the child again.
        """
        self._abandon(seq, slot, attempt, op, session_id, label)
        self.host_cut = True

    def _stop_now(self) -> NoReturn:
        self._control_point()
        if self.host_cut:
            # No request was pending, as for a run not live in run_control.
            # A host stop still leaves the run resumable, never failed.
            raise PauseSignal("infra", "host stopped")
        raise WorkflowScriptError("stopped")

    def _prepare_slot(
        self, seq: int, slot: int, spec: _ChildSpec, op: JournalOp
    ) -> dict[str, Any] | _PanelWait:
        digest = _spec_digest(spec)
        while True:
            lines = self._lines(seq, slot)
            _check_digest(seq, slot, lines, digest, spec.label)
            state, attempt = _classify(lines)
            if state == "committed":
                public = _stored(lines, attempt)
                if _settled(public, attempt, spec.retry):
                    return public
                return self._relaunch(seq, slot, attempt + 1, spec, op)
            if state == "inflight":
                public = self._finish_or_replace(seq, slot, spec, op, lines, attempt)
                if public is not None and _settled(public, attempt, spec.retry):
                    return public
                return self._relaunch(seq, slot, attempt + 1, spec, op)
            next_attempt = 1 if state == "absent" else attempt + 1
            return self._relaunch(seq, slot, next_attempt, spec, op)

    def _relaunch(
        self, seq: int, slot: int, attempt: int, spec: _ChildSpec, op: JournalOp
    ) -> _PanelWait:
        return _PanelWait(
            slot=slot,
            attempt=attempt,
            spec=spec,
            session_id=self._launch_bind(seq, slot, attempt, spec, op),
        )

    def _settled_wait(
        self, future: Future, seq: int, panel: _PanelWait
    ) -> dict[str, Any] | None:
        try:
            result = future.result()
        except ChildCutShortSignal:
            self._cut_by_host(
                seq,
                panel.slot,
                panel.attempt,
                JournalOp.PARALLEL,
                panel.session_id,
                panel.spec.label,
            )
            return None
        except ChildFailureSignal:
            raise
        except Exception as exc:
            raise ChildFailureSignal(str(exc)) from exc
        public = self._answered(
            seq,
            panel.slot,
            panel.attempt,
            JournalOp.PARALLEL,
            panel.session_id,
            result,
            panel.spec,
        )
        if public is None:
            return None
        self._append(
            _result_line(
                seq,
                panel.slot,
                panel.attempt,
                JournalOp.PARALLEL,
                public,
                panel.spec.label,
            )
        )
        if _settled(public, panel.attempt, panel.spec.retry):
            return public
        return None

    def phase(self, title: Any) -> None:
        self._control_point()
        if not isinstance(title, str) or not title.strip():
            raise WorkflowScriptError("phase title must be a non-empty string")
        if len(title) > _MAX_LABEL:
            raise WorkflowScriptError(
                f"phase title must be at most {_MAX_LABEL} characters"
            )
        self.current_phase = title
        self.events.append(RunEvent(kind="phase", text=title, replayed=self.replaying))
        if self.on_phase is not None:
            self.on_phase(title)

    def log(self, message: Any) -> None:
        self._control_point()
        if not isinstance(message, str):
            raise WorkflowScriptError("log message must be a string")
        if len(message) > _MAX_LOG:
            raise WorkflowScriptError(
                f"log message must be at most {_MAX_LOG} characters"
            )
        self.events.append(RunEvent(kind="log", text=message, replayed=self.replaying))

    def complete(self, value: Any) -> None:
        self._control_point()
        self.replaying = False
        raise CompleteSignal(as_json(value))

    def pause(self, kind: Any, message: Any) -> None:
        self._control_point()
        normalized, text = _gate(kind, message)
        if self.pass_gates:
            self._record_gate(normalized, text)
            return None
        self.replaying = False
        raise PauseSignal(normalized, text)

    def await_user(self, kind: Any, message: Any) -> None:
        self._control_point()
        normalized, text = _gate(kind, message)
        if self.pass_gates:
            self._record_gate(normalized, text)
            return None
        seq = self._take_seq()
        self._check_op(seq, JournalOp.AWAIT_USER)
        # The journaled answer belongs to the question the user saw.
        digest = _digest({"kind": normalized, "message": text})
        lines = self._lines(seq, None)
        _check_digest(seq, None, lines, digest, None)
        state, attempt = _classify(lines)
        if state == "committed":
            return None
        if state == "inflight":
            self._append(
                JournalLine(
                    seq=seq,
                    op=JournalOp.AWAIT_USER,
                    action=JournalAction.RESULT,
                    attempt=attempt,
                    kind=normalized,
                    message=text,
                    spec_sha256=digest,
                )
            )
            return None
        self.replaying = False
        self._append(
            JournalLine(
                seq=seq,
                op=JournalOp.AWAIT_USER,
                action=JournalAction.ADMIT,
                attempt=1,
                kind=normalized,
                message=text,
                spec_sha256=digest,
            )
        )
        raise AwaitUserSignal(normalized, text)

    def apply_worktree(self, agent_id: Any) -> Any:
        """Removed in the 3.x port (plan Q2): children work in the workdir."""
        self._control_point()
        raise WorkflowScriptError(
            "apply_worktree was removed: children work directly in the workdir"
        )

    def json_encode(self, value: Any) -> str:
        try:
            return json.dumps(as_json(value), ensure_ascii=False, sort_keys=True)
        except Exception as exc:
            raise WorkflowScriptError("json_encode cannot encode this value") from exc

    def write_scratch(self, name: Any, content: Any) -> str:
        self._control_point()
        if not isinstance(content, str):
            raise WorkflowScriptError("scratch content must be a string")
        return self._scratch().write(name, content)

    def read_scratch(self, name: Any) -> str:
        self._control_point()
        return self._scratch().read(name)

    def scratch_path(self, name: Any) -> str:
        """The absolute path of a scratch file, for a child to read.

        A prompt carries no size cap this way: the child reads the whole file
        under its run's scratch read root. The path is not journaled and can
        differ after a resume, so a script must not branch on it.
        """
        self._control_point()
        return str(self._scratch().path_of(name))

    def git_diff_since(self, commit: Any) -> str:
        self._control_point()
        if not isinstance(commit, str):
            raise WorkflowScriptError("commit must be a string")
        if self.git_diff is None:
            raise WorkflowScriptError("git diff is unavailable in this run")
        require_commit(commit)
        return self.git_diff(commit)

    def telemetry(self, event: Any, props: Any = None) -> None:
        """Emit one workflow-scoped analytics event from the script.

        The emission is journaled, so a resume replays the script without
        re-emitting events already sent before the interruption.
        """
        self._control_point()
        name = _telemetry_name(event)
        payload = _telemetry_props(props)
        seq = self._take_seq()
        self._check_op(seq, JournalOp.TELEMETRY)
        state, _attempt = _classify(self._lines(seq, None))
        if state == "committed":
            return
        emitted = sum(
            1 for line in self.journal.lines if line.op == JournalOp.TELEMETRY
        )
        if emitted >= MAX_TELEMETRY_EVENTS:
            raise WorkflowScriptError(
                f"a run stops after {MAX_TELEMETRY_EVENTS} telemetry events"
            )
        self.replaying = False
        self._append(
            JournalLine(
                seq=seq,
                op=JournalOp.TELEMETRY,
                action=JournalAction.RESULT,
                attempt=1,
                result={"event": name, "props": payload},
            )
        )
        if self.on_telemetry is not None:
            self.on_telemetry(name, payload)

    def _scratch(self) -> ScratchStore:
        if self.scratch is None:
            raise WorkflowScriptError("scratch files are unavailable in this run")
        return self.scratch

    def _scratch_dir(self) -> str | None:
        if self.scratch is None:
            return None
        return str(self.scratch.root.resolve())

    def budget(self) -> Any:
        self._control_point()
        spent = self.journal.admitted()
        usage = self.journal.usage()
        return to_value({
            "total": self.agent_budget,
            "spent": spent,
            "reserved": 0,
            "remaining": self.agent_budget - spent,
            "tokens_used": usage["tokens"],
            "cost_usd": usage["cost_usd"],
        })

    def _resolve(
        self, seq: int, slot: int | None, spec: _ChildSpec, op: JournalOp
    ) -> dict[str, Any]:
        digest = _spec_digest(spec)
        while True:
            lines = self._lines(seq, slot)
            _check_digest(seq, slot, lines, digest, spec.label)
            state, attempt = _classify(lines)
            if state == "inflight":
                self._finish_or_replace(seq, slot, spec, op, lines, attempt)
                continue
            if state == "committed":
                public = _stored(lines, attempt)
                if _settled(public, attempt, spec.retry):
                    return public
                self._launch(seq, slot, attempt + 1, spec, op)
                continue
            next_attempt = 1 if state == "absent" else attempt + 1
            self._launch(seq, slot, next_attempt, spec, op)

    def _finish_or_replace(
        self,
        seq: int,
        slot: int | None,
        spec: _ChildSpec,
        op: JournalOp,
        lines: list[JournalLine],
        attempt: int,
    ) -> dict[str, Any] | None:
        """Commit an in-flight child's stored result, or journal it abandoned.

        Returns the committed result, or None when the attempt was abandoned.
        """
        adopted = self._adopt(seq, slot, attempt, lines, spec, op)
        if adopted is None:
            return None
        session_id, snapshot = adopted
        if snapshot.finished:
            if snapshot.result is None:
                raise ChildFailureSignal(f"finished child {session_id} has no result")
            public = self._published(session_id, snapshot.result, spec)
            self._append(_result_line(seq, slot, attempt, op, public, spec.label))
            return public
        self._abandon(seq, slot, attempt, op, session_id, spec.label)
        return None

    def _adopt(
        self,
        seq: int,
        slot: int | None,
        attempt: int,
        lines: list[JournalLine],
        spec: _ChildSpec,
        op: JournalOp,
    ) -> tuple[str, ChildSnapshot] | None:
        """Re-attach an in-flight child a dead process left, or abandon it.

        Returns None when the parent's ceiling changed since the child was
        stored: the attempt is journaled abandoned, and the caller starts a
        new one under the current ceiling (MTY-1084).
        """
        session_id = _bound_session(lines, attempt)
        try:
            if session_id is None:
                session_id = self._bind_existing(seq, slot, attempt, lines, spec, op)
            snapshot = self.child_port.lookup(
                session_id, self._started_request(lines, attempt, spec)
            )
        except ChildBindingChangedSignal as exc:
            self._abandon(seq, slot, attempt, op, exc.child_session_id, spec.label)
            return None
        return session_id, snapshot

    def _started_request(
        self, lines: list[JournalLine], attempt: int, spec: _ChildSpec
    ) -> AgentRequest:
        # Replay rebuilds the spec, so the request matches the one start got.
        return _request(_invocation_of(lines, attempt), spec, self._scratch_dir())

    def _bind_existing(
        self,
        seq: int,
        slot: int | None,
        attempt: int,
        lines: list[JournalLine],
        spec: _ChildSpec,
        op: JournalOp,
    ) -> str:
        invocation_id = _invocation_of(lines, attempt)
        session_id = self._start(_request(invocation_id, spec, self._scratch_dir()))
        self._append(
            JournalLine(
                seq=seq,
                op=op,
                action=JournalAction.BIND,
                attempt=attempt,
                slot=slot,
                invocation_id=invocation_id,
                child_session_id=session_id,
                label=spec.label,
            )
        )
        return session_id

    def _launch(
        self, seq: int, slot: int | None, attempt: int, spec: _ChildSpec, op: JournalOp
    ) -> dict[str, Any]:
        session_id = self._launch_bind(seq, slot, attempt, spec, op)
        try:
            result = self._child_wait(
                lambda: self.child_port.wait(session_id),
                seq,
                slot,
                attempt,
                op,
                session_id,
                spec.label,
            )
        except ChildFailureSignal:
            raise
        except Exception as exc:
            raise ChildFailureSignal(str(exc)) from exc
        if result is None:
            self._stop_now()
        public = self._answered(seq, slot, attempt, op, session_id, result, spec)
        if public is None:
            self._stop_now()
        self._append(_result_line(seq, slot, attempt, op, public, spec.label))
        return public

    def _launch_bind(
        self, seq: int, slot: int | None, attempt: int, spec: _ChildSpec, op: JournalOp
    ) -> str:
        self._require_budget(1)
        self.replaying = False
        invocation_id = _invocation(self.run_id, seq, slot, attempt)
        self._append(
            JournalLine(
                seq=seq,
                op=op,
                action=JournalAction.ADMIT,
                attempt=attempt,
                slot=slot,
                invocation_id=invocation_id,
                label=spec.label,
                phase=self.current_phase,
                model=spec.model,
                spec_sha256=_spec_digest(spec),
            )
        )
        try:
            session_id = self._start(_request(invocation_id, spec, self._scratch_dir()))
        except ChildBindingChangedSignal as exc:
            # A fresh invocation has no stored child to rebind: a child failure.
            raise ChildFailureSignal(str(exc)) from exc
        self._append(
            JournalLine(
                seq=seq,
                op=op,
                action=JournalAction.BIND,
                attempt=attempt,
                slot=slot,
                invocation_id=invocation_id,
                child_session_id=session_id,
                label=spec.label,
            )
        )
        return session_id

    def _published(
        self, session_id: str, result: AgentResult, spec: _ChildSpec
    ) -> dict[str, Any]:
        public = _public(session_id, result)
        if (
            not self.enforce_schema
            or spec.output_schema is None
            or not public["success"]
        ):
            return public
        matched, value = conform_output(public["output"], spec.output_schema)
        public["output"] = value
        if not matched:
            public["success"] = False
        return public

    def _answered(
        self,
        seq: int,
        slot: int | None,
        attempt: int,
        op: JournalOp,
        session_id: str,
        result: AgentResult,
        spec: _ChildSpec,
    ) -> dict[str, Any] | None:
        """Publish an answer this process waited for, restating a mismatch once.

        Only the live path asks: an adopted child belongs to a dead process,
        and resume never drives a turn of it. Returns None when a stop cut the
        restate short.
        """
        public = self._published(session_id, result, spec)
        if (
            public["success"]
            or not result.success
            or result.cancelled
            or spec.output_schema is None
        ):
            return public
        restated = self._follow_up(
            seq,
            slot,
            attempt,
            op,
            session_id,
            spec.label,
            _restate_prompt(spec.output_schema, str(public["output"])),
        )
        if restated is None:
            return None
        return self._published(session_id, restated, spec)

    def _follow_up(
        self,
        seq: int,
        slot: int | None,
        attempt: int,
        op: JournalOp,
        session_id: str,
        label: str | None,
        prompt: str,
    ) -> AgentResult | None:
        if self._stop_pending():
            # A stop launches nothing new, so the restate never starts and
            # resume starts the child again.
            self._abandon(seq, slot, attempt, op, session_id, label)
            return None
        try:
            return self._child_wait(
                lambda: self.child_port.follow_up(session_id, prompt),
                seq,
                slot,
                attempt,
                op,
                session_id,
                label,
            )
        except ChildFailureSignal:
            raise
        except Exception as exc:
            raise ChildFailureSignal(str(exc)) from exc

    def _start(self, request: AgentRequest) -> str:
        try:
            return self.child_port.start(request)
        except (ChildFailureSignal, ChildBindingChangedSignal):
            raise
        except Exception as exc:
            raise ChildFailureSignal(str(exc)) from exc

    def _require_budget(self, count: int) -> None:
        if count > MAX_AGENT_BUDGET:
            raise WorkflowScriptError(
                f"a panel cannot exceed {MAX_AGENT_BUDGET} agents"
            )
        needed = self.journal.admitted() + count
        if needed > self.agent_budget:
            raise BudgetSignal(
                f"agent budget exceeded ({needed} > {self.agent_budget})"
            )

    def _mark_empty(self, seq: int) -> None:
        if any(
            line.seq == seq and line.action == JournalAction.RESULT
            for line in self.journal.lines
        ):
            return
        self._append(
            JournalLine(
                seq=seq,
                op=JournalOp.PARALLEL,
                action=JournalAction.RESULT,
                attempt=1,
                result={"slots": []},
            )
        )

    def _record_gate(self, kind: str, message: str) -> None:
        if (kind, message) in self.gates:
            return
        if len(self.gates) >= _MAX_GATES:
            raise WorkflowScriptError(f"a validate walk stops after {_MAX_GATES} gates")
        self.gates.append((kind, message))

    def _control_point(self) -> None:
        if not self.controlled:
            return
        match run_control.poll(self.run_id):
            case None:
                return
            case "pause":
                raise PauseSignal("user", "paused")
            case "stop":
                raise WorkflowScriptError("stopped")
            case other:
                raise WorkflowScriptError(f"unknown workflow control {other}")

    def _check_op(self, seq: int, op: JournalOp) -> None:
        """Refuse a call landing on a seq the journal holds for another kind of call."""
        for line in self.journal.lines:
            if line.seq == seq and line.op != op:
                raise WorkflowScriptError(
                    f"workflow script changed call {seq} after it ran: "
                    f"the journal holds {line.op.value}, the script calls {op.value}"
                )

    def _take_seq(self) -> int:
        seq = self.seq
        self.seq += 1
        return seq

    def _lines(self, seq: int, slot: int | None) -> list[JournalLine]:
        return [
            line for line in self.journal.lines if line.seq == seq and line.slot == slot
        ]

    def _append(self, line: JournalLine) -> None:
        self.journal.append(line)


def _request(
    invocation_id: str, spec: _ChildSpec, scratch_dir: str | None
) -> AgentRequest:
    return AgentRequest(
        invocation_id=invocation_id,
        prompt=_child_prompt(spec),
        label=spec.label,
        capability_mode=spec.capability_mode,
        output_schema=spec.output_schema,
        isolation_worktree=spec.isolation_worktree,
        agent_type=spec.agent_type,
        model=spec.model,
        thinking=spec.thinking,
        max_output_tokens=spec.max_output_tokens,
        max_turns=spec.max_turns,
        integrations=spec.integrations,
        scratch_dir=scratch_dir,
    )


def _child_prompt(spec: _ChildSpec) -> str:
    if spec.output_schema is None:
        return spec.prompt
    return (
        f"{spec.prompt}\n\nWhen your work is done, your final reply must be "
        f"{_SCHEMA_REPLY}.\n{_schema_block(spec.output_schema)}"
    )


def _restate_prompt(schema: dict[str, Any], problem: str) -> str:
    return (
        f"Your last reply cannot be used ({problem}). Restate that same answer "
        "without redoing the work or calling tools. Reply with "
        f"{_SCHEMA_REPLY}.\n{_schema_block(schema)}"
    )


def _schema_block(schema: dict[str, Any]) -> str:
    encoded = json.dumps(schema, ensure_ascii=False, sort_keys=True)
    return f"<output-schema>\n{encoded}\n</output-schema>"


def _child_spec(
    prompt: Any, opts: Any, keywords: dict[str, Any], *, kind: str
) -> _ChildSpec:
    text = _require_prompt(prompt, kind=kind)
    provided = {
        key: as_json(value) for key, value in keywords.items() if value is not None
    }
    if opts is not None and provided:
        raise WorkflowScriptError("pass either an options dict or keywords")
    merged: dict[str, Any] = {}
    if opts is not None:
        parsed = as_json(opts)
        if not isinstance(parsed, dict):
            raise WorkflowScriptError("agent options must be a dict")
        merged = parsed
    merged.update(provided)
    return _spec_from_mapping(text, merged, kind=kind)


def _jobs(value: Any) -> list[_ChildSpec]:
    parsed = as_json(value)
    if not isinstance(parsed, list):
        raise WorkflowScriptError("parallel expects a list of jobs")
    if len(parsed) > MAX_AGENT_BUDGET:
        raise WorkflowScriptError(f"parallel accepts at most {MAX_AGENT_BUDGET} jobs")
    jobs: list[_ChildSpec] = []
    for item in parsed:
        if not isinstance(item, dict):
            raise WorkflowScriptError("a parallel job must be a dict")
        prompt = item.get("prompt")
        text = _require_prompt(prompt, kind="parallel")
        options = {key: item[key] for key in item if key != "prompt"}
        jobs.append(_spec_from_mapping(text, options, kind="parallel"))
    return jobs


def _spec_from_mapping(prompt: str, merged: dict[str, Any], *, kind: str) -> _ChildSpec:
    unknown = set(merged) - set(_OPTIONS)
    if unknown:
        raise WorkflowScriptError(f"unknown {kind} option {sorted(unknown)[0]}")
    agent_type = _agent_type(merged.get("agent_type"))
    label = _label(merged.get("label"))
    capability = _capability(merged.get("capability_mode", "read-only"))
    return _ChildSpec(
        prompt=prompt,
        # A roster row names a role, never prompt words: a child without
        # a script label falls back to its agent type, humanized.
        label=label or (_humanize_agent_name(agent_type) if agent_type else None),
        capability_mode=capability,
        output_schema=_schema(merged.get("output_schema")),
        isolation_worktree=_flag(merged.get("isolation_worktree", False)),
        retry=_retry(merged.get("retry", 0)),
        agent_type=agent_type,
        model=_model_name(merged.get("model")),
        thinking=_thinking(merged.get("thinking")),
        max_output_tokens=_max_output_tokens(merged.get("max_output_tokens")),
        max_turns=_max_turns(merged.get("max_turns")),
        integrations=_integrations(merged.get("integrations"), capability),
    )


def _require_prompt(prompt: Any, *, kind: str) -> str:
    noun = "agent prompt" if kind == "agent" else "parallel job prompt"
    if not isinstance(prompt, str) or not prompt.strip():
        raise WorkflowScriptError(f"{noun} must be a non-empty string")
    if len(prompt) > _MAX_PROMPT:
        raise WorkflowScriptError(f"{noun} must be at most {_MAX_PROMPT} characters")
    return prompt


def _label(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > _MAX_LABEL:
        raise WorkflowScriptError(
            f"label must be a string of at most {_MAX_LABEL} characters"
        )
    return value


def _capability(value: Any) -> CapabilityMode:
    match value:
        case "read-only" | "read-write" | "execute" | "all":
            return value
        case _:
            raise WorkflowScriptError(
                "capability_mode must be read-only, read-write, execute, or all"
            )


def _schema(value: Any) -> dict[str, Any] | None:
    if value is None:
        return None
    return parse_output_schema(value)


def _flag(value: Any) -> bool:
    if not isinstance(value, bool):
        raise WorkflowScriptError("isolation_worktree must be a boolean")
    return value


def _agent_type(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or _AGENT_TYPE.fullmatch(value) is None:
        raise WorkflowScriptError(
            "agent_type must be a name of letters, digits, hyphens, or underscores"
        )
    if len(value) > _MAX_AGENT_TYPE:
        raise WorkflowScriptError(
            f"agent_type must be at most {_MAX_AGENT_TYPE} characters"
        )
    return value


def _model_name(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise WorkflowScriptError("model must be a non-empty model name")
    if len(value) > _MAX_MODEL:
        raise WorkflowScriptError(f"model must be at most {_MAX_MODEL} characters")
    return value


def _thinking(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or value not in _THINKING:
        raise WorkflowScriptError("thinking must be off, low, medium, high, or max")
    return value


def _max_output_tokens(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise WorkflowScriptError("max_output_tokens must be an integer")
    if value < 1 or value > _MAX_OUTPUT_TOKENS:
        raise WorkflowScriptError(
            f"max_output_tokens must be from 1 to {_MAX_OUTPUT_TOKENS}"
        )
    return value


def _max_turns(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise WorkflowScriptError("max_turns must be an integer")
    if value < 1 or value > _MAX_TURNS:
        raise WorkflowScriptError(f"max_turns must be from 1 to {_MAX_TURNS}")
    return value


def _integrations(value: Any, capability: CapabilityMode) -> bool:
    if value is None:
        return capability in _INTEGRATION_MODES
    if not isinstance(value, bool):
        raise WorkflowScriptError("integrations must be a boolean")
    return value


def _telemetry_name(event: Any) -> str:
    if not isinstance(event, str) or _TELEMETRY_NAME.fullmatch(event) is None:
        raise WorkflowScriptError(
            "telemetry event must be a lowercase name of letters, digits, "
            "dots, underscores, or hyphens, of at most 64 characters"
        )
    return event


def _telemetry_props(props: Any) -> dict[str, Any]:
    if props is None:
        return {}
    parsed = as_json(props)
    if not isinstance(parsed, dict):
        raise WorkflowScriptError("telemetry props must be a dict")
    encoded = json.dumps(parsed, ensure_ascii=False, sort_keys=True)
    if len(encoded.encode("utf-8")) > _MAX_TELEMETRY_PROPS_BYTES:
        raise WorkflowScriptError(
            f"telemetry props exceed {_MAX_TELEMETRY_PROPS_BYTES} serialized bytes"
        )
    return parsed


def _retry(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise WorkflowScriptError("retry must be an integer")
    if value < 0 or value > MAX_AGENT_BUDGET:
        raise WorkflowScriptError(f"retry must be from 0 to {MAX_AGENT_BUDGET}")
    return value


def _gate(kind: Any, message: Any) -> tuple[str, str]:
    if not isinstance(kind, str) or kind not in _KINDS:
        allowed = "user, back_off, no_progress, verification, infra"
        raise WorkflowScriptError(f"unknown pause kind {kind!r}; use {allowed}")
    if not isinstance(message, str) or not message.strip():
        raise WorkflowScriptError("pause message must be a non-empty string")
    if len(message) > _MAX_MESSAGE:
        raise WorkflowScriptError(
            f"pause message must be at most {_MAX_MESSAGE} characters"
        )
    return _KINDS[kind], message


def _settled(public: dict[str, Any], attempt: int, retry: int) -> bool:
    if public["success"] or public["cancelled"]:
        return True
    return attempt > retry


def _spec_digest(spec: _ChildSpec) -> str:
    """Hash what a child is asked to do.

    `label` is display only and `retry` only decides whether to relaunch, so
    both stay out: changing either must not refuse the replay.
    """
    return _digest({
        "prompt": spec.prompt,
        "capability_mode": spec.capability_mode,
        "output_schema": spec.output_schema,
        "isolation_worktree": spec.isolation_worktree,
        "agent_type": spec.agent_type,
        "model": spec.model,
        "thinking": spec.thinking,
        "max_output_tokens": spec.max_output_tokens,
        "max_turns": spec.max_turns,
        "integrations": spec.integrations,
    })


def _digest(payload: dict[str, Any]) -> str:
    text = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _check_digest(
    seq: int, slot: int | None, lines: list[JournalLine], digest: str, label: str | None
) -> None:
    """Refuse to replay a journaled call whose arguments the script changed.

    Replay keys on (seq, slot) alone, so without this an edited or inserted
    call would take another call's result. A line without a digest predates
    the check and replays as before.
    """
    for line in lines:
        if line.spec_sha256 is not None and line.spec_sha256 != digest:
            where = f"call {seq}" if slot is None else f"call {seq} slot {slot}"
            named = f" ({label})" if label else ""
            raise WorkflowScriptError(
                f"workflow script changed {where}{named} after it ran"
            )


def _classify(lines: list[JournalLine]) -> tuple[str, int]:
    if not lines:
        return "absent", 0
    attempt = max(line.attempt for line in lines)
    actions = {line.action for line in lines if line.attempt == attempt}
    if JournalAction.RESULT in actions:
        return "committed", attempt
    if JournalAction.ABANDON in actions:
        return "abandoned", attempt
    if JournalAction.ADMIT in actions or JournalAction.BIND in actions:
        return "inflight", attempt
    return "absent", attempt


def _stored(lines: list[JournalLine], attempt: int) -> dict[str, Any]:
    for line in lines:
        if line.attempt == attempt and line.action == JournalAction.RESULT:
            if line.result is None:
                raise ChildFailureSignal("journal result line has no result")
            return line.result
    raise ChildFailureSignal("journal result line is missing")


def _bound_session(lines: list[JournalLine], attempt: int) -> str | None:
    for line in lines:
        if line.attempt == attempt and line.action == JournalAction.BIND:
            return line.child_session_id
    return None


def _invocation_of(lines: list[JournalLine], attempt: int) -> str:
    for line in lines:
        if line.attempt == attempt and line.action == JournalAction.ADMIT:
            if line.invocation_id is None:
                raise ChildFailureSignal("admit line has no invocation id")
            return line.invocation_id
    raise ChildFailureSignal("admit line is missing")


def _invocation(run_id: str, seq: int, slot: int | None, attempt: int) -> str:
    slot_part = "-" if slot is None else str(slot)
    return f"{run_id}:{seq}:{slot_part}:{attempt}"


def _public(session_id: str, result: AgentResult) -> dict[str, Any]:
    if result.child_session_id != session_id:
        raise ChildFailureSignal(
            "child result session id does not match the started session"
        )
    output = as_json(result.output)
    return {
        "agent_id": session_id,
        "success": result.success,
        "output": output,
        "cancelled": result.cancelled,
        "tokens_used": result.tokens_used,
        "prompt_tokens": result.prompt_tokens,
        "completion_tokens": result.completion_tokens,
        "cost_usd": result.cost_usd,
        "duration_ms": result.duration_ms,
    }


def _result_line(
    seq: int,
    slot: int | None,
    attempt: int,
    op: JournalOp,
    public: dict[str, Any],
    label: str | None,
) -> JournalLine:
    return JournalLine(
        seq=seq,
        op=op,
        action=JournalAction.RESULT,
        attempt=attempt,
        slot=slot,
        child_session_id=str(public["agent_id"]),
        label=label,
        result=public,
    )
