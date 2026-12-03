from __future__ import annotations

import asyncio
from collections.abc import Callable
import fnmatch
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time

from pydantic import ValidationError

from vibe.core.tools.models import (
    ApprovedRule,
    PermissionContext as PermissionContext,
    PermissionScope as PermissionScope,
    RequiredPermission,
    ToolPermission,
)
from vibe.permissions import path_pattern_matches

_GRANTS_FILE_VERSION = 1


def grants_file_for(workspace_root: str, directory: Path) -> Path:
    """The per-workspace grant file, named as in 2.x: sha256 of the root."""
    digest = hashlib.sha256(workspace_root.encode()).hexdigest()
    return directory / f"{digest}.json"


def wildcard_match(text: str, pattern: str) -> bool:
    """If pattern ends with " *", trailing args are optional (match with or without)."""
    if fnmatch.fnmatch(text, pattern):
        return True
    if pattern.endswith(" *") and fnmatch.fnmatch(text, pattern[:-2]):
        return True
    return False


class PermissionStore:
    def __init__(
        self, grants_file: Path | None = None, *, clock: Callable[[], float] = time.time
    ) -> None:
        self._rules: list[ApprovedRule] = []
        self._tool_permissions: dict[str, ToolPermission] = {}
        self.lock = asyncio.Lock()
        self._grants_file = grants_file
        self._clock = clock
        if grants_file is not None:
            self._load()

    def _load(self) -> None:
        """Load the workspace's persisted grants into memory.

        A store that cannot be read or parsed counts as empty, so every call
        asks; expired entries are purged on load and the purge is written back.
        """
        assert self._grants_file is not None
        rules: list[ApprovedRule] = []
        try:
            raw = json.loads(self._grants_file.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and raw.get("version") == _GRANTS_FILE_VERSION:
                entries = raw.get("rules", [])
                if isinstance(entries, list):
                    rules = [ApprovedRule.model_validate(entry) for entry in entries]
        except (OSError, ValueError, ValidationError):
            rules = []
        live, expired = self._split_expired(rules)
        self._rules.extend(live)
        if expired:
            self._save()

    def _split_expired(
        self, rules: list[ApprovedRule]
    ) -> tuple[list[ApprovedRule], list[ApprovedRule]]:
        now = self._clock()
        live = [
            rule for rule in rules if rule.expires_at is None or rule.expires_at > now
        ]
        expired = [
            rule
            for rule in rules
            if rule.expires_at is not None and rule.expires_at <= now
        ]
        return live, expired

    def _persistent(self, rule: ApprovedRule) -> bool:
        return rule.expires_at is not None or rule.directory is not None

    def _save(self) -> None:
        """Write the persistent rules atomically; readers see a whole file."""
        if self._grants_file is None:
            return
        payload = {
            "version": _GRANTS_FILE_VERSION,
            "rules": [
                rule.model_dump(mode="json")
                for rule in self._rules
                if self._persistent(rule)
            ],
        }
        self._grants_file.parent.mkdir(parents=True, exist_ok=True)
        handle, temp_name = tempfile.mkstemp(
            dir=self._grants_file.parent, prefix=self._grants_file.name, suffix=".tmp"
        )
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                json.dump(payload, stream)
            os.replace(temp_name, self._grants_file)
        except BaseException:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
            raise

    def reset(self) -> None:
        """Drop all session-scoped approvals so they never leak across sessions."""
        self._rules.clear()
        self._tool_permissions.clear()

    def add_rule(self, rule: ApprovedRule) -> None:
        self._rules.append(rule)
        if self._grants_file is not None and self._persistent(rule):
            self._save()

    def covers(self, tool_name: str, rp: RequiredPermission) -> bool:
        live, expired = self._split_expired(self._rules)
        if expired:
            self._rules[:] = live
            self._save()

        def matches(rule: ApprovedRule) -> bool:
            if rp.scope is PermissionScope.OUTSIDE_DIRECTORY:
                return path_pattern_matches(rp.invocation_pattern, rule.session_pattern)
            if rp.literal:
                return rule.session_pattern == rp.invocation_pattern
            return wildcard_match(rp.invocation_pattern, rule.session_pattern)

        return any(
            rule.tool_name == tool_name and rule.scope == rp.scope and matches(rule)
            for rule in live
        )

    def set_tool_permission(self, tool_name: str, permission: ToolPermission) -> None:
        self._tool_permissions[tool_name] = permission

    def get_tool_permission(self, tool_name: str) -> ToolPermission | None:
        return self._tool_permissions.get(tool_name)
