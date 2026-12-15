"""The mistty-enforcer hooks (MTY-1213): one script, three points of the turn.

pre_tool denies a call that breaks a judge-marked rule, post_agent sends the
turn back when the final answer breaks one, and pre_agent adds the digest of
the marked rules and the open verdicts. The script dispatches on the event's
hook_event_name.

Every path fails open: no config, no corpus, an unreachable judge or a crash
all let the turn through, and the judge being down is said once per session.
A refused step is denied at most MAX_REFUSALS times; a refusal past the cap
is allowed, so a misfiring judge cannot loop the model. Vibe's `strict` key
is not set: it would also deny every call on a timeout with the judge off.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import traceback
from typing import Any

# Vibe digests the installed folder; a __pycache__ written into it breaks the pin.
sys.dont_write_bytecode = True

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE.parent / "_shared"))
sys.path.insert(0, str(_HERE.parent / "lib"))

import enforcer  # noqa: E402
from vibe_hook import leaf_tool_name, read_event, respond  # noqa: E402


def _session_id(event: dict[str, Any]) -> str | None:
    raw = event.get("session_id")
    return raw if isinstance(raw, str) and raw else None


def _session_ids(event: dict[str, Any]) -> tuple[str, ...]:
    """The session, then its parent: a subagent reads its parent's rules record."""
    ids = (event.get("session_id"), event.get("parent_session_id"))
    return tuple(i for i in ids if isinstance(i, str) and i)


def _call_text(event: dict[str, Any]) -> str:
    tool = event.get("tool_name")
    tool_input = event.get("tool_input")
    try:
        args = json.dumps(tool_input, sort_keys=True, default=str) if tool_input else ""
    except (TypeError, ValueError):
        args = str(tool_input)
    return f"{tool or ''} {args}"


def _step_key(event: dict[str, Any], seam: str) -> str:
    """The refused step's key: tool name plus a hash of its arguments.

    Every retry of a denied call gets a new tool_call_id, so the id cannot
    key the cap; the arguments can. pre_tool events carry no turn_id, so the
    turn scope is the reset handle_pre_agent does at each new turn.
    """
    if seam == enforcer.PRE_TOOL:
        tool = leaf_tool_name(event) or str(event.get("tool_name") or "call")
        try:
            args = json.dumps(event.get("tool_input"), sort_keys=True, default=str)
        except (TypeError, ValueError):
            args = str(event.get("tool_input"))
        digest = hashlib.sha256(args.encode("utf-8")).hexdigest()[:16]
        return f"{seam}:{tool}:{digest}"
    turn_id = event.get("turn_id")
    if isinstance(turn_id, str) and turn_id:
        return f"{seam}:{turn_id}"
    digest = hashlib.sha256(_call_text(event).encode("utf-8")).hexdigest()[:12]
    return f"{seam}:{leaf_tool_name(event) or 'call'}:{digest}"


def _no_corpus_notice(state: dict[str, Any]) -> str | None:
    return enforcer.take_notice(
        state,
        "no-corpus",
        "no rules corpus found: the mistty-rules plugin is not installed, "
        "enforcement is off",
    )


def _judge_off_notice(state: dict[str, Any], config: enforcer.Config) -> str | None:
    return enforcer.take_notice(
        state,
        "judge-off",
        f"the judge server at {config.url} is unreachable; enforcement is off until it answers",
    )


def _disarmed_notice(state: dict[str, Any]) -> str | None:
    return enforcer.take_notice(
        state,
        "disarmed",
        "mistty-enforcer is off: no judge server configured "
        "(set url in the mistty-enforcer config.json or MISTTY_ENFORCER_URL)",
    )


def _off_notice(state: dict[str, Any], config: enforcer.Config | None) -> str | None:
    """The once-per-session notice for an unarmed plugin, or None when armed."""
    if config is None:
        return _disarmed_notice(state)
    if config.corpus is None:
        return _no_corpus_notice(state)
    return None


def _judge_and_act(
    session_id: str,
    state: dict[str, Any],
    config: enforcer.Config,
    seam: str,
    marks: list[enforcer.Mark],
    document: str,
    step: str,
    render_deny: Any,
) -> None:
    """Judge one document and act on the verdict, capped per step.

    A capped refusal is logged with action allow, not deny: the step already
    used its retry budget. A failed judge call fails open with one notice.
    """
    checks = enforcer.judge_marks(config, seam, marks, document)
    violations = [check for check in checks if check.violation]
    if violations:
        if enforcer.refusal_capped(state, step):
            enforcer.append_verdict(session_id, seam, checks, "allow", step)
            return
        enforcer.append_verdict(session_id, seam, checks, "deny", step)
        enforcer.note_refusal(state, step)
        enforcer.save_state(session_id, state)
        respond(render_deny(violations))
        return
    enforcer.append_verdict(session_id, seam, checks, "none", step)
    if any(check.failed for check in checks):
        notice = _judge_off_notice(state, config)
        if notice is not None:
            enforcer.save_state(session_id, state)
            respond({"system_message": notice})


def handle_pre_tool(event: dict[str, Any]) -> None:
    session_id = _session_id(event)
    if session_id is None:
        return
    state = enforcer.load_state(session_id)
    config = enforcer.load_config(session_ids=_session_ids(event))
    notice = _off_notice(state, config)
    if notice is not None:
        enforcer.save_state(session_id, state)
        respond({"system_message": notice})
        return
    if config is None or config.corpus is None:
        return
    call_text = _call_text(event)
    marks = enforcer.pretool_marks_matching(
        enforcer.load_marks(config.corpus), call_text
    )
    if not marks:
        return
    _judge_and_act(
        session_id,
        state,
        config,
        enforcer.PRE_TOOL,
        marks,
        call_text,
        _step_key(event, enforcer.PRE_TOOL),
        lambda violations: {
            "decision": "deny",
            "reason": enforcer.deny_reason(violations[0]),
        },
    )


def handle_post_agent(event: dict[str, Any]) -> None:
    session_id = _session_id(event)
    if session_id is None:
        return
    response_text = event.get("response_text")
    if not isinstance(response_text, str) or not response_text.strip():
        return
    state = enforcer.load_state(session_id)
    config = enforcer.load_config(session_ids=_session_ids(event))
    notice = _off_notice(state, config)
    if notice is not None:
        enforcer.save_state(session_id, state)
        respond({"system_message": notice})
        return
    if config is None or config.corpus is None:
        return
    marks = [
        mark
        for mark in enforcer.load_marks(config.corpus)
        if mark.enforcement == enforcer.TURN_END
    ]
    if not marks:
        return
    _judge_and_act(
        session_id,
        state,
        config,
        enforcer.TURN_END,
        marks,
        response_text,
        _step_key(event, enforcer.TURN_END),
        lambda violations: {
            "decision": "deny",
            "reason": enforcer.feedback_text(violations),
        },
    )


def handle_pre_agent(event: dict[str, Any]) -> None:
    session_id = _session_id(event)
    if session_id is None:
        return
    state = enforcer.load_state(session_id)
    # A new turn starts with a fresh refusal cap.
    enforcer.reset_refusals(state)
    config = enforcer.load_config(session_ids=_session_ids(event))
    notice = _off_notice(state, config)
    if notice is not None or config is None or config.corpus is None:
        enforcer.save_state(session_id, state)
        if notice is not None:
            respond({"hook_specific_output": {"additional_context": notice}})
        return
    marks = enforcer.load_marks(config.corpus)
    enforcer.save_state(session_id, state)
    digest = enforcer.build_digest_text(marks, enforcer.read_verdicts(session_id))
    if digest:
        respond({"hook_specific_output": {"additional_context": digest}})


_HANDLERS = {
    "pre_tool": handle_pre_tool,
    "post_agent": handle_post_agent,
    "pre_agent": handle_pre_agent,
}


def main() -> None:
    event = read_event()
    handler = _HANDLERS.get(str(event.get("hook_event_name")))
    if handler is not None:
        handler(event)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # Fail open: a broken hook must never block a turn or a call.
        traceback.print_exc(file=sys.stderr)
