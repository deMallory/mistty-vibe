"""MISTTy hook entry: pre_tool guard, post_tool K6, pre_agent K4.

One script keyed on hook_event_name, as mistty-steer does. pre_tool denies
print {"decision": "deny", "reason": ...} and exit 0 (the mistty-gates
contract); warns print {"system_message": ...}; pre_agent and post_tool warns
print hook_specific_output.additional_context. An allow prints nothing.

A malformed event (empty stdin, non-object JSON, unknown hook point) exits 0
with no output, so the call is allowed. Any other internal error is logged to
the audit file as an error line without input contents and the call is allowed:
a broken guard must never break unrelated calls. With strict = true in
hooks.toml the host denies the call on a hook crash or timeout instead, which
is the fail-closed the guard wants; the fail-open below only covers events the
hook itself reads as malformed.
"""

from __future__ import annotations

from pathlib import Path
import sys
import traceback

sys.dont_write_bytecode = True

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_shared"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import config  # noqa: E402
import engine  # noqa: E402
from paths import rules_path, state_dir  # noqa: E402
import rules as rules_mod  # noqa: E402
import state  # noqa: E402
from vibe_hook import read_event, respond  # noqa: E402

POINTS = {"pre_tool", "post_tool", "pre_agent"}


def main() -> None:
    if not config.enabled(state_dir()):
        return
    event = engine.Event.from_raw(read_event())
    if event.point not in POINTS:
        return
    rule_set = rules_mod.load(rules_path())
    match event.point:
        case "pre_tool":
            verdict = engine.pre_tool(event, rule_set, engine.HARNESS_MISTTY)
        case "post_tool":
            verdict = engine.post_tool(event, rule_set, engine.HARNESS_MISTTY)
        case "pre_agent":
            verdict = engine.pre_agent(event, rule_set, engine.HARNESS_MISTTY)
        case _:
            return
    output = verdict.output()
    if output is not None:
        respond(output)


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001 - any crash allows the call and logs
        try:
            state.audit(
                harness=engine.HARNESS_MISTTY,
                session_id=None,
                rule_id="internal",
                severity="error",
                tool_name="",
                cwd="",
            )
        except Exception:  # noqa: BLE001 - the audit itself must never block
            pass
        traceback.print_exc(file=sys.stderr)
