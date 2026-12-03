"""The subprocess child port: every child is a `mistty3` session.

Each child starts as ``mistty3 -p <prompt> --output json --output-dir
<run>/children/<invocation_id> --workdir <cwd>`` with an EXPLICIT
``--approval-policy``: never the home config, and clamped to at most
``accept-edits`` (the 11:20 ruling). ``auto-approve`` and ``smart-approve``
are refused for children. The child env carries ``MISTTY_WORKFLOW_CHILD=1``,
the nesting guard `workflows_start` refuses.

The reply text comes from the child's JSON stdout; usage, cost, stop reason
and the real session id come from the export.json the child itself wrote in
its output dir. Nothing is inferred: a child that wrote no export and exited
nonzero is a failed child. The session handle the host journals is the
invocation id; the real session id stays in the child's export.json.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import signal
import subprocess
import threading
import time
from typing import Any

from errors import WorkflowStateError
from models import AgentRequest, AgentResult, ChildSnapshot

CHILD_ENV_MARKER = "MISTTY_WORKFLOW_CHILD"
DEFAULT_APPROVAL_POLICY = "accept-edits"
_CHILD_POLICIES = frozenset({"ask", "accept-edits"})
_REJECTED_POLICIES = frozenset({"auto-approve", "smart-approve"})
_REPLY_KEYS = ("answer", "reply", "text", "output", "result")


def clamp_policy(value: str | None) -> str:
    """The child's --approval-policy: explicit, never above accept-edits."""
    if value is None:
        return DEFAULT_APPROVAL_POLICY
    if value in _REJECTED_POLICIES:
        raise WorkflowStateError(f"children cannot run with approval policy {value}")
    if value not in _CHILD_POLICIES:
        raise WorkflowStateError(f"unknown child approval policy {value}")
    return value


def inside_child() -> bool:
    """True inside a process a workflow child port started."""
    return os.environ.get(CHILD_ENV_MARKER) == "1"


class _Child:
    def __init__(self, process: subprocess.Popen, out_dir: Path) -> None:
        self.process = process
        self.out_dir = out_dir
        self.started = time.monotonic()


class SubprocessChildPort:
    """The WorkflowChildPort seam over mistty3 subprocesses."""

    def __init__(
        self,
        *,
        children_root: Path,
        workdir: Path,
        command: list[str] | None = None,
        approval_policy: str | None = None,
        max_price: float | None = None,
        time_limit_s: float | None = None,
    ) -> None:
        self.children_root = children_root
        self.workdir = workdir
        self.command = command or ["mistty3"]
        self.approval_policy = clamp_policy(approval_policy)
        self.max_price = max_price
        self.time_limit_s = time_limit_s
        self._children: dict[str, _Child] = {}
        self._finished: dict[str, Path] = {}
        self._lock = threading.Lock()

    def start(self, request: AgentRequest) -> str:
        out_dir = self.children_root / request.invocation_id
        out_dir.mkdir(parents=True, exist_ok=True)
        child = _Child(
            process=subprocess.Popen(
                self._command(request, out_dir),
                cwd=str(self.workdir),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                start_new_session=True,
                env={**os.environ, CHILD_ENV_MARKER: "1"},
            ),
            out_dir=out_dir,
        )
        with self._lock:
            self._children[request.invocation_id] = child
        return request.invocation_id

    def wait(self, session_id: str) -> AgentResult:
        child = self._registered(session_id)
        stdout, stderr = child.process.communicate()
        self._settle(session_id, child)
        return self._result(session_id, child, stdout, stderr)

    def follow_up(self, session_id: str, prompt: str) -> AgentResult:
        """One more turn of a waited-on child, resumed by its real id."""
        with self._lock:
            out_dir = self._finished.get(session_id)
        if out_dir is None:
            raise WorkflowStateError(f"child {session_id} has no finished run")
        real_id = _export_field(out_dir, "session_id")
        if not isinstance(real_id, str) or not real_id:
            raise WorkflowStateError(f"child {session_id} wrote no session id")
        child = _Child(
            process=subprocess.Popen(
                [
                    *self.command,
                    "--resume",
                    real_id,
                    "-p",
                    prompt,
                    "--output",
                    "json",
                    "--output-dir",
                    str(out_dir),
                    "--workdir",
                    str(self.workdir),
                    "--approval-policy",
                    self.approval_policy,
                ],
                cwd=str(self.workdir),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                start_new_session=True,
                env={**os.environ, CHILD_ENV_MARKER: "1"},
            ),
            out_dir=out_dir,
        )
        with self._lock:
            self._children[session_id] = child
        stdout, stderr = child.process.communicate()
        self._settle(session_id, child)
        return self._result(session_id, child, stdout, stderr)

    def lookup(
        self, session_id: str, request: AgentRequest | None = None
    ) -> ChildSnapshot:
        """Slice-3 rule: an in-flight child of a dead process is abandoned."""
        del request
        return ChildSnapshot(session_id=session_id, finished=False)

    def apply(self, session_id: str) -> dict[str, Any]:
        del session_id
        raise WorkflowStateError("apply_worktree was removed in the 3.x port")

    def interrupt(self, session_id: str) -> None:
        """SIGTERM the child's process group; its exit 3 is `terminated`."""
        with self._lock:
            child = self._children.get(session_id)
        if child is None:
            return
        try:
            os.killpg(os.getpgid(child.process.pid), signal.SIGTERM)
        except OSError:
            return

    def _command(self, request: AgentRequest, out_dir: Path) -> list[str]:
        command = [
            *self.command,
            "-p",
            request.prompt,
            "--output",
            "json",
            "--output-dir",
            str(out_dir),
            "--workdir",
            str(self.workdir),
            "--approval-policy",
            self.approval_policy,
        ]
        if request.agent_type is not None:
            command += ["--agent", request.agent_type]
        if request.max_turns is not None:
            command += ["--max-turns", str(request.max_turns)]
        if request.max_output_tokens is not None:
            command += ["--max-tokens", str(request.max_output_tokens)]
        if self.max_price is not None:
            command += ["--max-price", str(self.max_price)]
        if self.time_limit_s is not None:
            command += ["--time-limit", str(self.time_limit_s)]
        return command

    def _registered(self, session_id: str) -> _Child:
        """The running child: it stays registered while ``wait`` blocks, so
        ``interrupt`` can still signal it.
        """
        with self._lock:
            child = self._children.get(session_id)
        if child is None:
            raise WorkflowStateError(f"unknown child {session_id}")
        return child

    def _settle(self, session_id: str, child: _Child) -> None:
        """Move a waited-on child from running to finished, for follow_up."""
        with self._lock:
            if self._children.get(session_id) is child:
                del self._children[session_id]
                self._finished[session_id] = child.out_dir

    def _result(
        self, session_id: str, child: _Child, stdout: str, stderr: str
    ) -> AgentResult:
        export = _read_export(child.out_dir)
        if export is None:
            return AgentResult(
                agent_id=session_id,
                success=False,
                output=(stderr or stdout).strip()[-2_000:] or "child wrote no export",
                child_session_id=session_id,
                duration_ms=_elapsed_ms(child.started),
            )
        usage = export.get("usage") or {}
        outcome = str(export.get("outcome") or "infrastructure_failure")
        return AgentResult(
            agent_id=session_id,
            success=outcome == "finished",
            output=_reply(stdout),
            cancelled=outcome == "terminated",
            tokens_used=int(usage.get("total_tokens", 0) or 0),
            prompt_tokens=int(usage.get("input_tokens", 0) or 0),
            completion_tokens=int(usage.get("output_tokens", 0) or 0),
            cost_usd=float(export.get("cost_usd") or 0.0),
            duration_ms=_elapsed_ms(child.started),
            child_session_id=session_id,
        )


def _reply(stdout: str) -> Any:
    """The child's reply text from its JSON stdout, however it was wrapped."""
    text = stdout.strip()
    if not text:
        return ""
    try:
        parsed = json.loads(text)
    except ValueError:
        return text
    if isinstance(parsed, list):
        # `--output json` prints the run's entries array; the reply is the
        # last assistant message, not the first entry that holds `text`.
        return _reply_from_entries(parsed)
    if isinstance(parsed, dict):
        for key in _REPLY_KEYS:
            if key in parsed:
                return parsed[key]
        return parsed
    return parsed


def _reply_from_entries(entries: list[Any]) -> Any:
    """The last assistant message's text parts, joined.

    A reasoning entry never answers, however its text reads: only an entry
    with role assistant is the reply, and its content parts are joined in
    order. An array with no assistant message has no reply.
    """
    for entry in reversed(entries):
        if not isinstance(entry, dict) or entry.get("type") == "reasoning":
            continue
        if entry.get("role") != "assistant":
            continue
        content = entry.get("content")
        if isinstance(content, str) and content:
            return content
        if isinstance(content, list):
            parts = [
                part["text"]
                for part in content
                if isinstance(part, dict)
                and part.get("type") == "text"
                and part.get("text")
            ]
            if parts:
                return "\n".join(parts)
    return ""


def _read_export(out_dir: Path) -> dict[str, Any] | None:
    path = out_dir / "export.json"
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _export_field(out_dir: Path, key: str) -> Any:
    return (_read_export(out_dir) or {}).get(key)


def _elapsed_ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)
