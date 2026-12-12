"""Load rules/rules.json and normalize tool names onto the rules' vocabulary.

A rule applies to a call when the call's normalized tool name is in the rule's
`tools` list, or the list is empty (every tool). `pre_agent` is a pseudo-tool:
the pre_agent hook event carries no tool_name, so the engine maps the event
name itself onto it. A missing or malformed rules file loads as no rules, which
allows every call: a broken rules file must never deny by accident.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Any

SCHEMA = 1


@dataclass(frozen=True)
class Rule:
    """One rule from rules.json; the matcher kind drives the engine."""

    id: str
    title: str
    tools: tuple[str, ...]
    matcher: dict[str, Any]
    roles: tuple[str, ...]
    severity: str
    reason: str

    def applies_to_tool(self, tool: str) -> bool:
        return not self.tools or tool in self.tools

    def applies_to_role(self, role: str | None) -> bool:
        return not self.roles or role in self.roles


@dataclass(frozen=True)
class RuleSet:
    rules: tuple[Rule, ...] = field(default_factory=tuple)

    def for_tool(self, tool: str) -> list[Rule]:
        return [rule for rule in self.rules if rule.applies_to_tool(tool)]


def leaf_tool_name(tool_name: object) -> str:
    """`write_file` for `file_system.write_file`: Vibe sends the qualified name."""
    if not isinstance(tool_name, str) or not tool_name:
        return ""
    return tool_name.rsplit(".", 1)[-1]


def load(path: Path) -> RuleSet:
    """The rule set in the file; a broken file is an empty set, never an error."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return RuleSet()
    entries = raw.get("rules") if isinstance(raw, dict) else raw
    if not isinstance(entries, list):
        return RuleSet()
    rules: list[Rule] = []
    for entry in entries:
        rule = _read_one(entry)
        if rule is not None:
            rules.append(rule)
    return RuleSet(tuple(rules))


def _read_one(entry: object) -> Rule | None:
    if not isinstance(entry, dict):
        return None
    rule_id = entry.get("id")
    severity = entry.get("severity")
    reason = entry.get("reason")
    if not isinstance(rule_id, str) or not rule_id:
        return None
    if severity not in {"deny", "warn"}:
        return None
    if not isinstance(reason, str) or not reason:
        return None
    matcher = entry.get("matcher")
    tools = entry.get("tools", [])
    roles = entry.get("roles", [])
    title_value = entry.get("title")
    return Rule(
        id=rule_id,
        title=title_value if isinstance(title_value, str) else rule_id,
        tools=tuple(tools) if isinstance(tools, list) else (),
        matcher=matcher if isinstance(matcher, dict) else {},
        roles=tuple(roles) if isinstance(roles, list) else (),
        severity=severity,
        reason=reason,
    )
