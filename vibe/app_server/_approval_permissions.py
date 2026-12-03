from __future__ import annotations

from collections.abc import Sequence
import time

from vibe.app_server.models import (
    ApprovalCallbackDetail,
    ApprovalDecision,
    ApprovalDecisionType,
)
from vibe.permissions import (
    PathGrantScope,
    PermissionScope,
    RequiredPermission,
    path_grant_pattern,
    path_pattern_matches,
    scope_required_permissions,
)

# The timed scope the approval prompt offers, the 2.x scoped_grant_ttl_hours default.
DEFAULT_GRANT_TTL_HOURS = 8.0


def available_path_scopes(
    required_permissions: Sequence[RequiredPermission],
) -> list[PathGrantScope]:
    outside_permissions = [
        permission
        for permission in required_permissions
        if permission.scope is PermissionScope.OUTSIDE_DIRECTORY
    ]
    if not outside_permissions:
        return []
    if all(
        permission.path_scope_root is not None
        and path_pattern_matches(
            permission.path_scope_root,
            path_grant_pattern(permission.invocation_pattern, PathGrantScope.EXACT),
        )
        for permission in outside_permissions
    ):
        return [PathGrantScope.DIRECTORY_RECURSIVE]
    return [PathGrantScope.EXACT]


def approval_grant_permissions(
    detail: ApprovalCallbackDetail, decision: ApprovalDecision
) -> list[RequiredPermission]:
    """Validate the client's choice and derive the grant on the server."""
    _validate_grant_ttl(detail, decision)
    offered = detail.path_scope_choices
    if not offered:
        if decision.path_scope is not None:
            raise ValueError("A path scope was selected for an approval without paths")
        return list(detail.required_permissions)

    if decision.path_scope is None:
        return scope_required_permissions(
            detail.required_permissions, PathGrantScope.EXACT
        )

    selected = decision.path_scope
    if selected not in offered:
        raise ValueError(f"Path scope {selected.value!r} was not offered")
    return scope_required_permissions(detail.required_permissions, selected)


def _validate_grant_ttl(
    detail: ApprovalCallbackDetail, decision: ApprovalDecision
) -> None:
    """A timed grant is only valid with the expiry the prompt offered, session-scoped."""
    if decision.grant_ttl_hours is None:
        return
    if decision.type is not ApprovalDecisionType.APPROVE_FOR_SESSION:
        raise ValueError("A timed grant is only offered for the session scope")
    if (
        detail.grant_ttl_hours is None
        or decision.grant_ttl_hours != detail.grant_ttl_hours
    ):
        raise ValueError("The granted expiry was not the one offered")


def approval_grant_expires_at(
    detail: ApprovalCallbackDetail,
    decision: ApprovalDecision,
    *,
    now: float | None = None,
) -> float | None:
    """The epoch second a timed grant stops covering, or None for an untimed one."""
    if decision.grant_ttl_hours is None:
        return None
    clock = time.time() if now is None else now
    return clock + decision.grant_ttl_hours * 3600.0


def approval_grant_directory(
    detail: ApprovalCallbackDetail, decision: ApprovalDecision
) -> str | None:
    """The workspace grant root when the answer scopes paths to a folder."""
    if decision.path_scope is not PathGrantScope.DIRECTORY_RECURSIVE:
        return None
    outside = [
        permission
        for permission in detail.required_permissions
        if permission.scope is PermissionScope.OUTSIDE_DIRECTORY
    ]
    if not outside:
        return None
    return outside[0].path_scope_root or outside[0].invocation_pattern
