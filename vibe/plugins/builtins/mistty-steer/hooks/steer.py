"""A steer needs a live grant, and either way it leaves one record line.

A steer is a `send_to_session` call with `delivery: queue`: the word that joins
the target at its next tool boundary. The tool schema has three fields and
forbids others, so the steer is read from `delivery` and no new model argument
is needed.

pre_tool denies the call when the target holds no live grant or the caps are
spent, and records the attempt. post_tool counts the steps of the turn the call
belongs to, and records where the app server put the word: a steer that joined
a hold answers `queued: false` and is a join, one that waited behind a turn
answers true and is `queued_only`, so the kill line counts no queue landing as
a join. A refusal the app server makes is recorded by the app server, which is
where the step comparison lives.

A broken plugin must never block a turn except to deny: every other error exits
0 with no output and the traceback on stderr.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import sys
import time
import traceback
from typing import Any

sys.dont_write_bytecode = True

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_shared"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import config  # noqa: E402
import grants  # noqa: E402
from paths import store_root  # noqa: E402
import record  # noqa: E402
import steps  # noqa: E402
from vibe_hook import (  # noqa: E402
    leaf_tool_name,
    parent_session_id,
    read_event,
    respond,
)

STEER_TOOL = "send_to_session"
QUEUE = "queue"
POINTS = ("pre_tool", "post_tool")
CLOCK_ENV = "MISTTY_STEER_NOW_MS"

NO_GRANT_REASON = (
    "No live steer grant for that session, so this steer was recorded and not "
    "delivered. The user runs `mistty-steer grant <session-id>` in their own "
    "terminal, then you may send again."
)
RATE_REASON = (
    "The steer caps are spent: one steer per five minutes and eight per hour. "
    "This one was recorded and not delivered. Tell the user, or do the work "
    "here."
)
NO_TARGET_REASON = (
    "A steer names the session it steers. Add `session_id`, or send with "
    "`delivery: start_turn` when the target must act on the message."
)


@dataclass(frozen=True)
class Call:
    """The event's fields, read once; nothing downstream touches the dict."""

    point: str
    session_id: str | None
    cwd: str
    transcript: str
    subagent: bool
    tool: str | None
    tool_input: dict[str, Any]
    tool_output: dict[str, Any]
    tool_status: str

    @classmethod
    def from_event(cls, event: dict[str, Any]) -> Call:
        point = event.get("hook_event_name")
        session_id = event.get("session_id")
        cwd = event.get("cwd")
        transcript = event.get("transcript_path")
        status = event.get("tool_status")
        tool_input = event.get("tool_input")
        tool_output = event.get("tool_output")
        return cls(
            point=point if isinstance(point, str) else "",
            session_id=(
                session_id if isinstance(session_id, str) and session_id else None
            ),
            cwd=cwd if isinstance(cwd, str) else "",
            transcript=transcript if isinstance(transcript, str) else "",
            subagent=parent_session_id(event) is not None,
            tool=leaf_tool_name(event),
            tool_input=tool_input if isinstance(tool_input, dict) else {},
            tool_output=tool_output if isinstance(tool_output, dict) else {},
            tool_status=status if isinstance(status, str) else "",
        )


def clock_ms() -> int:
    """Wall clock by default; a fixture pins it through CLOCK_ENV."""
    raw = os.environ.get(CLOCK_ENV)
    if raw and raw.isdigit():
        return int(raw)
    return int(time.time() * 1000)


def steer_target(call: Call) -> tuple[bool, str | None]:
    """Whether this call is a steer, and the session it steers when it names one."""
    if call.tool != STEER_TOOL or call.tool_input.get("delivery") != QUEUE:
        return False, None
    target = call.tool_input.get("session_id")
    return True, target if isinstance(target, str) and target else None


def main() -> None:
    call = Call.from_event(read_event())
    if call.session_id is None or call.subagent or call.point not in POINTS:
        return
    store = store_root()
    if not config.enabled(store):
        return
    now_ms = clock_ms()
    match call.point:
        case "pre_tool":
            before(call, store, now_ms)
        case "post_tool":
            after(call, store, now_ms)


def before(call: Call, store: Path, now_ms: int) -> None:
    """Deny the steer when it has no grant or the caps are spent."""
    steering, target = steer_target(call)
    if not steering:
        return
    if target is None:
        record.append(
            store,
            record.attempt(
                now_ms=now_ms,
                holder=call.session_id,
                target=None,
                grant=None,
                step=None,
                outcome=record.RECORDED_ONLY,
            ),
        )
        respond({"decision": "deny", "reason": NO_TARGET_REASON})
        return
    grant = grants.live_for(store, target, now_ms)
    step = steps.read(store, target, now_ms)
    if grant is None:
        record.append(
            store,
            record.attempt(
                now_ms=now_ms,
                holder=call.session_id,
                target=target,
                grant=None,
                step=step,
                outcome=record.RECORDED_ONLY,
            ),
        )
        respond({"decision": "deny", "reason": NO_GRANT_REASON})
        return
    if record.is_rate_limited(record.read(store), call.session_id, now_ms):
        record.append(
            store,
            record.attempt(
                now_ms=now_ms,
                holder=call.session_id,
                target=target,
                grant=grant,
                step=step,
                outcome=record.RATE_LIMITED,
            ),
        )
        respond({"decision": "deny", "reason": RATE_REASON})


def after(call: Call, store: Path, now_ms: int) -> None:
    """Count this call's step, and record where the app server put the word."""
    count_step(call, store, now_ms)
    steering, target = steer_target(call)
    if not steering or target is None or call.tool_status != "success":
        return
    step = steps.read(store, target, now_ms)
    record.append(
        store,
        record.attempt(
            now_ms=now_ms,
            holder=call.session_id,
            target=target,
            grant=grants.live_for(store, target, now_ms),
            step=step,
            outcome=record.QUEUED_ONLY if took_the_queue(call) else record.JOINED,
        ),
    )


def took_the_queue(call: Call) -> bool:
    """Whether the app server answered that the word waited behind a turn.

    The tool answers the route it took: a steer that joined a hold answers
    `queued: false`, and a word that waited for the next turn answers true. A
    response with no route reads as delivered, as the line always did.
    """
    return call.tool_output.get("queued") is True


def count_step(call: Call, store: Path, now_ms: int) -> None:
    """One more call in this turn; the journal names the turn, the payload not."""
    root = Path(call.transcript) if call.transcript else None
    turn_id = steps.journal_turn(root)
    if turn_id is None or call.session_id is None:
        return
    try:
        steps.observe(store, call.session_id, turn_id, now_ms)
    except OSError:
        return


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc(file=sys.stderr)
