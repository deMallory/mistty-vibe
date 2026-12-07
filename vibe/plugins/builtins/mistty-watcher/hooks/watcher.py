"""Session card and notices for the MISTTY watcher.

pre_agent injects the card as turn context. pre_agent, post_tool and post_agent
also raise the notices that are live, one line per episode, as the hook's
`system_message`, and post_agent never returns a `decision`: the checks plugin
owns the three post_agent retries and the watcher spends none of them.
notification stamps the minute a condition opened and replies with nothing,
because the host fires it in the background and discards its output.

Everything is read at an event point: there is no timer and no poller, so a wait
that opens and then sees no event is noticed at the next event, not at its tenth
minute. A broken watcher must never block a turn: every error exits 0 with no
captured reply, and the traceback goes to stderr.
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

import card
from config import WatcherConfig, load_config
import git_facts
import incidents
import ledger_line
import notices
import phone
import store
from store_root import home_dir, store_root
from vibe_hook import parent_session_id, project_dir, read_event, respond

STORE_NAME = "mistty-watcher"
CLOCK_ENV = "MISTTY_WATCHER_NOW_MS"
POINTS = ("pre_agent", "post_agent", "post_tool", "notification")


@dataclass(frozen=True)
class Reads:
    """What one point reads, so a point pays only for the files it uses."""

    waits: bool
    peers: bool
    git: bool
    ledger: bool


READS = {
    "pre_agent": Reads(waits=True, peers=True, git=True, ledger=True),
    "post_agent": Reads(waits=False, peers=False, git=True, ledger=True),
    "post_tool": Reads(waits=True, peers=False, git=False, ledger=False),
    "notification": Reads(waits=True, peers=False, git=False, ledger=False),
}


@dataclass(frozen=True)
class Call:
    """The hook event, parsed once at the boundary; nothing downstream sees the dict."""

    point: str
    session_id: str | None
    cwd: str
    subagent: bool
    notification_type: str

    @classmethod
    def from_event(cls, event: dict[str, Any]) -> Call:
        point = event.get("hook_event_name")
        session_id = event.get("session_id")
        folder = project_dir(event)
        kind = event.get("notification_type")
        return cls(
            point=point if isinstance(point, str) else "",
            session_id=(
                session_id if isinstance(session_id, str) and session_id else None
            ),
            cwd=str(folder) if folder is not None else "",
            subagent=parent_session_id(event) is not None,
            notification_type=kind if isinstance(kind, str) else "",
        )


@dataclass(frozen=True)
class Run:
    """Where one hook call reads and writes: store, config and the pinned clock."""

    call: Call
    session_id: str
    store: Path
    hub_root: Path
    config: WatcherConfig
    now_ms: int


def clock_ms() -> int:
    """Wall clock by default; a replay fixture pins it through CLOCK_ENV."""
    raw = os.environ.get(CLOCK_ENV)
    if raw and raw.isdigit():
        return int(raw)
    return int(time.time() * 1000)


def open_run(call: Call, session_id: str) -> Run:
    store_path = store_root(STORE_NAME)
    return Run(
        call=call,
        session_id=session_id,
        store=store_path,
        hub_root=store_path.parent,
        config=load_config(store_path),
        now_ms=clock_ms(),
    )


def payload(point: str, text: str, lines: tuple[str, ...]) -> dict[str, Any] | None:
    """One reply per point: the card rides additional_context, notices the message."""
    message = "\n".join(lines)
    match point:
        case "pre_agent":
            reply: dict[str, Any] = {
                "hook_specific_output": {"additional_context": text}
            }
            if message:
                reply["system_message"] = message
            return reply
        case "post_agent" | "post_tool":
            return {"system_message": message} if message else None
        case _:
            return None


def deliver(
    run: Run, state: dict[str, Any], raised: tuple[notices.Notice, ...]
) -> tuple[str, ...]:
    """Record each notice, push its line when a channel and its budget allow."""
    recent = phone.prune(state["phone"], run.now_ms)
    lines: list[str] = []
    for notice in raised:
        outcome = phone.OFF
        if run.config.phone_command and len(recent) < run.config.phone_budget_per_hour:
            outcome = phone.send(
                run.config.phone_command, notice.line, run.config.phone_timeout_s
            )
            if outcome.state == "sent":
                recent.append(run.now_ms)
        incidents.append(
            run.store,
            {
                "at": card.format_stamp(run.now_ms),
                "session": run.session_id,
                "condition": notice.condition,
                "episode": notice.episode,
                "evidence": notice.evidence,
                "phone": phone.text(outcome),
            },
        )
        lines.append(notice.line)
    state["phone"] = recent
    return tuple(lines)


@dataclass(frozen=True)
class Reading:
    """What this event read before notice logic runs: store facts, git, ledger."""

    facts: store.SessionFacts
    head: git_facts.Head | None
    ledger: ledger_line.LedgerFacts


def snapshot(run: Run, reading: Reading, state: dict[str, Any]) -> notices.Snapshot:
    summary = reading.facts.summary
    return notices.Snapshot(
        point=run.call.point,
        mind=summary.mind if summary is not None else "unknown",
        head=reading.head,
        waits=reading.facts.waits,
        last_turn=reading.facts.last_turn,
        ledger=reading.ledger,
        silence=int(state.get("ledger_silence") or 0),
        seen=state["first_seen"],
        now_ms=run.now_ms,
    )


def main() -> None:
    call = Call.from_event(read_event())
    if call.session_id is None or call.subagent or call.point not in POINTS:
        return
    run = open_run(call, call.session_id)
    if not run.config.enabled:
        return
    needs = READS[call.point]
    reading = Reading(
        facts=store.collect(
            home_dir(),
            run.session_id,
            call.cwd,
            with_waits=needs.waits,
            with_peers=needs.peers,
        ),
        head=git_facts.read(call.cwd) if needs.git else None,
        ledger=(
            ledger_line.read(run.hub_root, run.session_id)
            if needs.ledger
            else ledger_line.NO_LEDGER
        ),
    )
    state = notices.load_state(run.store, run.session_id)
    mind = reading.facts.summary
    mind_since = notices.observe_mind(
        state, mind.mind if mind is not None else "unknown", run.now_ms
    )
    if call.point == "post_agent":
        notices.count_silence(state, reading.ledger.entry_count)
    now = snapshot(run, reading, state)
    found = notices.detect(now, run.config)
    if call.point == "notification":
        notices.stamp_seen(
            state,
            [
                *(notice.episode for notice in found),
                *notices.opened_episodes(now, call.notification_type),
            ],
            run.now_ms,
        )
        notices.save_state(run.store, run.session_id, state)
        return
    raised = notices.raise_once(
        state, found, run.now_ms, notices.conditions_at(call.point)
    )
    lines = deliver(run, state, raised)
    notices.save_state(run.store, run.session_id, state)
    text = ""
    if call.point == "pre_agent":
        text = card.render(
            card.build(
                card.CardInput(
                    session_id=run.session_id,
                    facts=reading.facts,
                    head=reading.head,
                    ledger=reading.ledger,
                    mind_since=mind_since,
                    now_ms=run.now_ms,
                )
            )
        )
        recap = ledger_line.recap_line(reading.ledger)
        if recap and recap in text.splitlines():
            incidents.append(
                run.store,
                incidents.recap_record(
                    at=card.format_stamp(run.now_ms),
                    session=run.session_id,
                    index=int(reading.ledger.last_index),
                    entries=reading.ledger.entry_count,
                    phone=phone.text(phone.OFF),
                ),
            )
    reply = payload(call.point, text, lines)
    if reply is not None:
        respond(reply)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc(file=sys.stderr)
