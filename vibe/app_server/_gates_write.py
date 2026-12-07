"""The mistty-gates write path, mirrored for the owner-only approve RPC (MTY-1257).

One writer owns the gates state file's shape: the mistty-gates plugin
(``vibe/plugins/builtins/mistty-gates/hooks/gates.py``). The app server does
not import plugin hook code (ADR 0002/0007 containment: the hooks dir is not a
package, and ``gates.py`` mutates ``sys.path`` at import), so this module
mirrors the plugin's ``load``/``save``/``encoded_state`` and the approve
command's state transition. The contract test writes through the RPC and reads
back through the plugin's own ``load()``, so any drift fails a test.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
from typing import Any

from vibe.app_server import _governance_feed as feed

__all__ = ["GateWriteError", "approve", "encoded_state", "load_raw", "save"]


class GateWriteError(Exception):
    """The approve cannot be applied; ``reason`` is the wire-safe tag."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


def load_raw(project: Path) -> dict[str, Any] | None:
    """The plugin's ``load``, mirrored: None with no state file; a damaged
    file fails closed to review, so the writer never builds on a broken file.
    """
    try:
        raw = json.loads(feed.state_path(project).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def encoded_state(
    project: Path, mode: str, approved: list[str], root_cause: str
) -> dict[str, object]:
    """The plugin's ``encoded_state``: the same four keys the format has always used."""
    return {
        "project": str(Path(os.path.realpath(project))),
        "mode": mode,
        "approved": list(approved),
        "root_cause": root_cause,
    }


def save(project: Path, mode: str, approved: list[str], root_cause: str) -> Path:
    """The plugin's ``save``: temp file plus ``os.replace``, so a hook never
    reads half a file.
    """
    path = feed.state_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", dir=path.parent, suffix=".tmp", delete=False, encoding="utf-8"
    ) as handle:
        json.dump(encoded_state(project, mode, approved, root_cause), handle, indent=2)
    os.replace(handle.name, path)
    return path


def approve(project: Path, gate: str | None, root_cause: str | None) -> Path:
    """The plugin's approve command (``_approved_state`` + ``save``), mirrored:
    add the named gate, or every gate of the mode when ``gate`` is None, to
    ``approved``; ``root-cause`` requires the root cause text.
    """
    raw = load_raw(project)
    if raw is None:
        raise GateWriteError(
            "gate_off", "No gate state for this project; set a mode first"
        )
    if gate is not None and gate not in feed.GATES:
        raise GateWriteError("unknown_gate", f"Unknown gate {gate!r}")
    mode = raw.get("mode")
    if not (isinstance(mode, str) and mode in feed.MODE_GATES):
        mode = "review"
    raw_approved = raw.get("approved")
    approved = [
        g
        for g in (raw_approved if isinstance(raw_approved, list) else ())
        if isinstance(g, str) and g in feed.GATES
    ]
    raw_cause = raw.get("root_cause")
    cause = raw_cause if isinstance(raw_cause, str) else ""
    if gate == "root-cause":
        if root_cause is None or not root_cause.strip():
            raise GateWriteError(
                "root_cause_required", 'Approving "root-cause" needs rootCause text'
            )
        cause = root_cause
    elif root_cause is not None:
        raise GateWriteError(
            "root_cause_without_gate", 'rootCause is only valid with gate "root-cause"'
        )
    wanted = [gate] if gate is not None else list(feed.MODE_GATES[mode])
    approved = [*approved, *(g for g in wanted if g not in approved)]
    return save(project, mode, approved, cause)
