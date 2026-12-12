"""Read a Vibe hook event from stdin. Stdlib only.

Each plugin gets a copy of this file under _shared/ at build time. A hook runs
with its working directory set to the plugin's pinned, read-only copy, so the
project folder must come from the event's `cwd` field, never os.getcwd().
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any


def read_event() -> dict[str, Any]:
    """The event Vibe wrote to stdin, or {} when stdin is empty or not an object."""
    try:
        event = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        return {}
    return event if isinstance(event, dict) else {}


def project_dir(event: dict[str, Any]) -> Path | None:
    cwd = event.get("cwd")
    return Path(cwd) if isinstance(cwd, str) and cwd else None


def parent_session_id(event: dict[str, Any]) -> str | None:
    """Set only in a subagent's session: agent_name is the same for both."""
    parent = event.get("parent_session_id")
    return parent if isinstance(parent, str) and parent else None


def leaf_tool_name(event: dict[str, Any]) -> str | None:
    """`write_file` for `file_system.write_file`: Vibe sends the qualified name."""
    name = event.get("tool_name")
    if not isinstance(name, str) or not name:
        return None
    return name.rsplit(".", 1)[-1]


def respond(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload))
