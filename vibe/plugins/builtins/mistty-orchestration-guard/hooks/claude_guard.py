"""Claude Code PreToolUse wrapper: the same engine, the same rules.json.

Reads the Claude Code PreToolUse JSON on stdin (session_id, cwd, tool_name,
tool_input), maps the Claude tool name onto the MISTTy leaf name, runs the
pre_tool evaluation with harness "claude", and on deny prints the reason to
stderr and exits 2. On allow it exits 0 with no output. A malformed event
exits 0: a broken wrapper must never block an unrelated call.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_shared"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import config  # noqa: E402
import engine  # noqa: E402
from paths import rules_path, state_dir  # noqa: E402
import rules as rules_mod  # noqa: E402

TOOL_MAP = {
    "Bash": "bash",
    "Read": "read_file",
    "Write": "write_file",
    "Edit": "edit",
    "MultiEdit": "edit",
    "NotebookEdit": "edit",
    "Grep": "grep",
}


def read_claude_event() -> dict[str, object]:
    """The PreToolUse event on stdin, or {} when it is empty or not an object."""
    try:
        event = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return {}
    return event if isinstance(event, dict) else {}


def main() -> int:
    if not config.enabled(state_dir()):
        return 0
    raw = read_claude_event()
    tool_name = raw.get("tool_name")
    mapped = TOOL_MAP.get(tool_name if isinstance(tool_name, str) else "")
    if mapped is None:
        return 0
    event = engine.Event.from_raw({
        "hook_event_name": "pre_tool",
        "session_id": raw.get("session_id"),
        "cwd": raw.get("cwd"),
        "tool_name": mapped,
        "tool_input": raw.get("tool_input"),
    })
    rule_set = rules_mod.load(rules_path())
    verdict = engine.pre_tool(event, rule_set, engine.HARNESS_CLAUDE)
    if verdict.deny is not None:
        print(verdict.deny, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
