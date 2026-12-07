"""The Claude PreToolUse shim: exit code preserved, stdout JSON translated.

Run from the repo root: uv run --no-sync pytest tests/core/plugins/test_claude_hook_shim.py
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

from vibe.core.hooks.models import HookType
from vibe.core.plugins._claude import _adapt_claude_hook_action

SHIM = (
    Path(__file__).resolve().parents[3]
    / "vibe"
    / "core"
    / "plugins"
    / "_claude_hook_shim.py"
)


def run_shim(command: str, stdin: str = "") -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SHIM), "--", command],
        input=stdin,
        capture_output=True,
        text=True,
        timeout=30,
    )


def adapt_command(hook_type: HookType, command: str) -> str:
    adapted = _adapt_claude_hook_action(
        Path("/tmp/settings.json"),
        "PreToolUse" if hook_type is HookType.PRE_TOOL else "PostToolUse",
        hook_type,
        "*",
        0,
        0,
        {"type": "command", "command": command},
        [],
        [],
    )
    assert adapted is not None
    return adapted.config.command


def test_hook_exiting_two_stays_denied() -> None:
    result = run_shim(
        "echo denied-by-hook >&2; exit 2", stdin='{"hook_event_name":"pre_tool"}'
    )
    assert result.returncode == 2
    assert result.stdout == ""
    assert "denied-by-hook" in result.stderr


def test_ask_maps_to_the_ask_outcome() -> None:
    result = run_shim(
        """echo '{"permissionDecision":"ask","permissionDecisionReason":"needs a person"}'"""
    )
    assert result.returncode == 0
    assert json.loads(result.stdout) == {"decision": "ask", "reason": "needs a person"}


def test_deny_keeps_a_default_reason() -> None:
    result = run_shim("""echo '{"permissionDecision":"deny"}'""")
    assert result.returncode == 0
    assert json.loads(result.stdout) == {
        "decision": "deny",
        "reason": "Blocked by a pre_tool hook.",
    }


def test_allow_prints_nothing() -> None:
    result = run_shim("""echo '{"permissionDecision":"allow"}'""")
    assert result.returncode == 0
    assert result.stdout == ""


def test_stdin_reaches_the_hook() -> None:
    result = run_shim("cat", stdin='{"hook_event_name":"pre_tool"}')
    assert result.returncode == 0
    assert json.loads(result.stdout) == {"hook_event_name": "pre_tool"}


def test_pre_tool_command_is_wrapped_and_post_tool_is_not() -> None:
    wrapped = adapt_command(HookType.PRE_TOOL, "echo hi")
    assert "_claude_hook_shim.py" in wrapped
    assert "--" in wrapped
    assert "echo hi" in wrapped
    untouched = adapt_command(HookType.POST_TOOL, "echo hi")
    assert untouched == "echo hi"
