from __future__ import annotations

import json
import os
from pathlib import Path

from errors import WorkflowStateError
from models import JournalAction, JournalChildRow, JournalLine, JournalOp


class Journal:
    def __init__(self, path: Path | None) -> None:
        self.path = path
        self.lines: list[JournalLine] = []

    @classmethod
    def load(cls, path: Path) -> Journal:
        journal = cls(path)
        if not path.exists():
            return journal
        text = path.read_text(encoding="utf-8")
        for raw in text.splitlines():
            if not raw.strip():
                continue
            try:
                journal.lines.append(JournalLine.from_json(json.loads(raw)))
            except (ValueError, KeyError, TypeError) as exc:
                raise WorkflowStateError(f"corrupt journal line: {exc}") from exc
        return journal

    def append(self, line: JournalLine) -> None:
        self.lines.append(line)
        if self.path is None:
            return
        payload = json.dumps(line.to_json(), separators=(",", ":"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(self.path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o600)
        try:
            with os.fdopen(descriptor, "a", encoding="utf-8") as handle:
                handle.write(payload + "\n")
                handle.flush()
                os.fsync(handle.fileno())
        except Exception:
            if self.lines and self.lines[-1] is line:
                self.lines.pop()
            raise

    def admitted(self) -> int:
        return sum(
            1
            for line in self.lines
            if line.action == JournalAction.ADMIT
            and line.op in {JournalOp.AGENT, JournalOp.PARALLEL}
        )

    def retry_attempts(self) -> int:
        """Count child attempts a script retry launched after a judged failure.

        A result at attempt N only counts when the same slot already has a
        result at a lower attempt, so a crash-recovery relaunch (attempt N
        with no earlier result) is not mistaken for a script-decided retry.
        """
        seen: dict[tuple[int, int | None], set[int]] = {}
        count = 0
        for line in self.lines:
            if line.action != JournalAction.RESULT:
                continue
            attempts = seen.setdefault((line.seq, line.slot), set())
            if line.attempt > 1 and any(attempt < line.attempt for attempt in attempts):
                count += 1
            attempts.add(line.attempt)
        return count

    def children(self) -> list[JournalChildRow]:
        """The roster of admitted children, one row per slot's latest attempt.

        A RESULT line's payload says whether the child succeeded; an ABANDON
        line marks a slot the script gave up on. Children that died without a
        journaled result keep the ADMIT row's `running` status: only committed
        attempts are knowable, the same stance as `usage()`.
        """
        rows: dict[tuple[int, int | None], JournalChildRow] = {}
        for line in self.lines:
            key = (line.seq, line.slot)
            if line.action == JournalAction.ADMIT and line.op in {
                JournalOp.AGENT,
                JournalOp.PARALLEL,
            }:
                rows[key] = JournalChildRow(
                    seq=line.seq,
                    slot=line.slot,
                    attempt=line.attempt,
                    invocation_id=line.invocation_id or "",
                    label=line.label,
                    phase=line.phase,
                    model=line.model,
                )
            elif line.action == JournalAction.BIND and key in rows:
                rows[key].child_session_id = line.child_session_id
            elif (
                line.action == JournalAction.RESULT
                and line.op in {JournalOp.AGENT, JournalOp.PARALLEL}
                and key in rows
            ):
                row = rows[key]
                row.attempt = line.attempt
                result = line.result or {}
                row.status = "completed" if result.get("success") else "failed"
                row.prompt_tokens = int(result.get("prompt_tokens", 0))
                row.completion_tokens = int(result.get("completion_tokens", 0))
                row.duration_ms = int(result.get("duration_ms") or 0)
                if line.child_session_id:
                    row.child_session_id = line.child_session_id
            elif line.action == JournalAction.ABANDON and key in rows:
                rows[key].status = "abandoned"
        return list(rows.values())

    def usage(self) -> dict[str, int | float]:
        """Sum token usage and cost over every committed child result.

        Attempts whose child crashed without a journaled result contributed
        real spend that is gone with the process; only committed attempts
        are knowable, so only they are counted.
        """
        prompt = 0
        completion = 0
        cost = 0.0
        for line in self.lines:
            if line.action != JournalAction.RESULT or line.result is None:
                continue
            prompt += int(line.result.get("prompt_tokens", 0))
            completion += int(line.result.get("completion_tokens", 0))
            cost += float(line.result.get("cost_usd", 0.0))
        return {
            "prompt_tokens": prompt,
            "completion_tokens": completion,
            "tokens": prompt + completion,
            "cost_usd": cost,
        }
