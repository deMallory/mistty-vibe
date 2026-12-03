"""Run a Claude PreToolUse hook and translate its exit-0 stdout.

Usage: ``python3 _claude_hook_shim.py -- <command>``. The command runs
through the shell with the hook event on stdin; its stderr passes through
unchanged and its exit code is preserved, so a hook that blocks by exiting
non-zero still blocks. Only an exit-0 stdout holding a JSON object with a
``permissionDecision`` is rewritten into the Vibe response
``{"decision": "deny"|"ask", "reason": ...}``; an ``allow`` prints nothing
(empty stdout allows). Stdlib only: hooks run under bare system python3.
"""

from __future__ import annotations

import json
import subprocess
import sys

_USAGE_ARGV_LEN = 3


def main() -> int:
    if len(sys.argv) != _USAGE_ARGV_LEN or sys.argv[1] != "--":
        sys.stderr.write("usage: python3 _claude_hook_shim.py -- <command>\n")
        return 2
    completed = subprocess.run(
        sys.argv[2],
        shell=True,
        stdin=sys.stdin,
        stdout=subprocess.PIPE,
        text=True,
    )
    raw = completed.stdout
    out = _translate(raw) if completed.returncode == 0 else raw
    sys.stdout.write(out)
    return completed.returncode


def _translate(raw: str) -> str:
    text = raw.strip()
    if not text:
        return raw
    try:
        parsed = json.loads(text)
    except ValueError:
        return raw
    if not isinstance(parsed, dict):
        return raw
    decision = parsed.get("permissionDecision")
    if decision not in {"allow", "deny", "ask"}:
        return raw
    if decision == "allow":
        return ""
    reason = parsed.get("permissionDecisionReason")
    if not isinstance(reason, str) or not reason:
        reason = (
            "Blocked by a pre_tool hook."
            if decision == "deny"
            else "A pre_tool hook asked for this call."
        )
    return json.dumps({"decision": decision, "reason": reason})


if __name__ == "__main__":
    sys.exit(main())
