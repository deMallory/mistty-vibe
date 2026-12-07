from __future__ import annotations

from enum import StrEnum, auto

from pydantic import BaseModel, Field

from vibe.permissions import PermissionScope, RequiredPermission


class ToolPermissionError(Exception):
    pass


class ToolPermission(StrEnum):
    ALWAYS = auto()
    NEVER = auto()
    ASK = auto()

    @classmethod
    def by_name(cls, name: str) -> ToolPermission:
        try:
            return ToolPermission(name.upper())
        except ValueError:
            raise ToolPermissionError(
                f"Invalid tool permission: {name}. Must be one of {list(cls)}"
            )


class PermissionContext(BaseModel):
    permission: ToolPermission
    required_permissions: list[RequiredPermission] = Field(default_factory=list)
    reason: str | None = None


class ApprovedRule(BaseModel):
    tool_name: str
    scope: PermissionScope
    session_pattern: str
    expires_at: float | None = None
    """Epoch seconds after which the rule stops covering; None never expires."""
    directory: str | None = None
    """The workspace grant root this rule belongs to.

    A rule with a directory or an expiry persists in the per-workspace grant
    file under the Vibe home; a plain session or call grant stays in memory.
    """
    literal: bool = False
    # A command grant earned by a read covers only later reads.
    reads_only: bool = False
