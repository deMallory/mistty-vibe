"""What the symbols tool asks of a language server host (ADR 0036).

Ported from 2.x `vibe/core/codeintel/_nav_port.py` onto stdlib dataclasses: the
MCP server runs on the bare interpreter Vibe starts it with, so a row a daemon
sent is parsed by hand, tolerating missing keys.

No field carries text from a server: a reason is a fixed word, and the tool
owns the sentence.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal

NavKind = Literal["definition", "references", "incoming", "outgoing"]
NavLanguage = Literal["python", "rust"]
NavStatus = Literal["ok", "indexing", "server_missing", "needs_fetch", "unavailable"]
NavReason = Literal[
    "cache_in_root",
    "daemon_failed",
    "no_cargo_root",
    "no_sandbox",
    "not_built",
    "queue_full",
    "server_failed",
    "server_in_workspace",
    "socket_path_too_long",
    "toolchain_refused",
    "workspace_failed",
]


@dataclass(frozen=True, slots=True)
class LspLocation:
    """One place a server named: ``file`` absolute, lines 0-based.

    Columns are UTF-8 bytes inside the root. The tool clears them on an external
    row, whose columns the daemon never converted.
    """

    file: str
    line: int
    column: int | None = None
    end_line: int = 0
    end_column: int | None = None

    @classmethod
    def from_dict(cls, raw: Any) -> LspLocation | None:
        """One location from a daemon row, or None when it is not one."""
        if not isinstance(raw, dict):
            return None
        file = raw.get("file")
        line = raw.get("line")
        if not isinstance(file, str) or not isinstance(line, int):
            return None
        column = raw.get("column")
        end_line = raw.get("end_line", 0)
        end_column = raw.get("end_column")
        return cls(
            file=file,
            line=line,
            column=column if isinstance(column, int) else None,
            end_line=end_line if isinstance(end_line, int) else 0,
            end_column=end_column if isinstance(end_column, int) else None,
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "file": self.file,
            "line": self.line,
            "column": self.column,
            "end_line": self.end_line,
            "end_column": self.end_column,
        }


@dataclass(frozen=True, slots=True)
class LspRow:
    """One answer row. No name: the tool names a row from its AST index."""

    call: LspLocation | None = None
    target: LspLocation | None = None

    @classmethod
    def from_dict(cls, raw: Any) -> LspRow | None:
        if not isinstance(raw, dict):
            return None
        return cls(
            call=LspLocation.from_dict(raw.get("call")),
            target=LspLocation.from_dict(raw.get("target")),
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "call": self.call.as_dict() if self.call is not None else None,
            "target": self.target.as_dict() if self.target is not None else None,
        }


@dataclass(frozen=True, slots=True)
class NavAnswer:
    status: NavStatus
    rows: tuple[LspRow, ...] = ()
    truncated: bool = False
    reason: NavReason | None = None
    partial: bool = False


@dataclass(frozen=True, slots=True)
class NavServer:
    """A language server's identity for one root.

    ``known_generation`` is the AST generation last sent to it, or None for a
    server new to this client, which gets no backlog since it reads the disk at
    start. ``replaced`` means that generation came from another index, so it says
    nothing about this one. ``events_root`` is what an event's relative path starts
    from, when that is not ``root``: a Cargo root sits below the session's index.
    """

    root: Path
    spec: dict[str, Any]
    spec_hash: str
    known_generation: int | None = None
    replaced: bool = False
    language: NavLanguage = "python"
    events_root: Path | None = None


def replaced_location(location: LspLocation, **changes: Any) -> LspLocation:
    """A copy with changed fields, standing in for pydantic's model_copy."""
    return replace(location, **changes)
