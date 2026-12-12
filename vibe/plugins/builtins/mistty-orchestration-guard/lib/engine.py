"""Evaluate one hook event against the rule set.

Three entry points mirror the three hook bindings: pre_tool (deny and warn),
post_tool (K6 warn) and pre_agent (K4 warn). Each returns a verdict the hook
script prints in the protocol the host reads: pre_tool answers
{"decision": "deny", "reason": ...} on deny and {"system_message": ...} on a
warn, pre_agent and post_tool answer
{"hook_specific_output": {"additional_context": ...}} on a warn. An allow
prints nothing. Every deny and warn lands in the audit log first.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from fnmatch import fnmatch
import os
from pathlib import Path
import time
from typing import Any

import matchers
from paths import home_dir
import rules as rules_mod
from rules import Rule, RuleSet
import state

HARNESS_MISTTY = "mistty"
HARNESS_CLAUDE = "claude"
PRE_AGENT_TOOL = "pre_agent"


@dataclass(frozen=True)
class Event:
    """The hook event fields, read once; nothing downstream touches the dict."""

    point: str
    session_id: str | None
    cwd: str
    tool: str
    tool_input: dict[str, Any]
    tool_status: str
    tool_output_text: str

    @classmethod
    def from_raw(cls, raw: dict[str, Any]) -> Event:
        point = raw.get("hook_event_name")
        tool_name = raw.get("tool_name")
        tool_input = raw.get("tool_input")
        status = raw.get("tool_status")
        output_text = raw.get("tool_output_text")
        output = raw.get("tool_output")
        output_error = raw.get("tool_error")
        cwd = raw.get("cwd")
        session_id = raw.get("session_id")
        if point == "pre_agent":
            tool = PRE_AGENT_TOOL
        else:
            tool = rules_mod.leaf_tool_name(tool_name)
        text = output_text if isinstance(output_text, str) else ""
        if not text and isinstance(output, str):
            text = output
        if not text and isinstance(output_error, str):
            text = output_error
        return cls(
            point=point if isinstance(point, str) else "",
            session_id=session_id
            if isinstance(session_id, str) and session_id
            else None,
            cwd=cwd if isinstance(cwd, str) else "",
            tool=tool,
            tool_input=tool_input if isinstance(tool_input, dict) else {},
            tool_status=status if isinstance(status, str) else "",
            tool_output_text=text,
        )


@dataclass
class Verdict:
    """What the hook should print: the first deny, plus every warn."""

    point: str = "pre_tool"
    deny: str | None = None
    deny_rule: str | None = None
    warns: list[tuple[str, str]] = field(default_factory=list)

    def output(self) -> dict[str, Any] | None:
        if self.deny is not None:
            return {"decision": "deny", "reason": self.deny}
        if self.warns:
            if self.point == "pre_tool":
                return {"system_message": " ".join(text for _, text in self.warns)}
            return {
                "hook_specific_output": {
                    "additional_context": " ".join(text for _, text in self.warns)
                }
            }
        return None


def _audit(
    verdict_rule: str, severity: str, event: Event, harness: str, role: str | None
) -> None:
    state.audit(
        harness=harness,
        session_id=event.session_id,
        rule_id=verdict_rule,
        severity=severity,
        tool_name=event.tool,
        cwd=event.cwd,
        role=role,
    )


def _role(event: Event) -> str | None:
    return state.role_of(event.session_id)


def pre_tool(event: Event, rule_set: RuleSet, harness: str) -> Verdict:
    """Deny rules first, then warn rules; the first deny wins."""
    verdict = Verdict(point="pre_tool")
    role = _role(event)
    for rule in rule_set.for_tool(event.tool):
        if not rule.applies_to_role(role):
            continue
        outcome = _match_rule(rule, event, role)
        if outcome is None:
            continue
        severity, text = outcome
        if severity == "deny":
            _audit(rule.id, "deny", event, harness, role)
            verdict.deny = text
            verdict.deny_rule = rule.id
            return verdict
        _audit(rule.id, "warn", event, harness, role)
        verdict.warns.append((rule.id, text))
    return verdict


def post_tool(event: Event, rule_set: RuleSet, harness: str) -> Verdict:
    """Only K6 lives here: a warn appended as additional context."""
    verdict = Verdict(point="post_tool")
    role = _role(event)
    for rule in rule_set.for_tool(event.tool):
        if not rule.applies_to_role(role):
            continue
        if rule.matcher.get("kind") != "gh_network_failure":
            continue
        if event.tool_status != "failure":
            continue
        command = event.tool_input.get("command")
        if not matchers.command_runs_gh(command):
            continue
        patterns = rule.matcher.get("network_patterns")
        patterns = patterns if isinstance(patterns, list) else []
        if matchers.text_has_network_error(event.tool_output_text, patterns):
            _audit(rule.id, "warn", event, harness, role)
            verdict.warns.append((rule.id, rule.reason))
    return verdict


def pre_agent(event: Event, rule_set: RuleSet, harness: str) -> Verdict:
    """K4: stale handover injected as additional context on the main agent."""
    verdict = Verdict(point="pre_agent")
    role = _role(event)
    for rule in rule_set.for_tool(PRE_AGENT_TOOL):
        if not rule.applies_to_role(role):
            continue
        if rule.matcher.get("kind") != "stale_handover":
            continue
        stale = stale_handover(event.cwd, rule)
        if stale is not None:
            _audit(rule.id, "warn", event, harness, role)
            verdict.warns.append((rule.id, f"STALE-HANDOVER {stale}. {rule.reason}"))
    return verdict


def _match_rule(  # noqa: PLR0911 - one return per rule kind
    rule: Rule, event: Event, role: str | None
) -> tuple[str, str] | None:
    """Run one rule's matcher; None when it does not fire."""
    kind = rule.matcher.get("kind")
    if kind == "pane_index_target":
        if event.tool == "send_to_session":
            fired = matchers.send_target_is_pane_index(event.tool_input)
        else:
            fired = matchers.pane_index_target(event.tool_input.get("command"))
        return (rule.severity, rule.reason) if fired else None
    if kind == "tmp_write":
        if event.tool in {"write_file", "edit"}:
            fired = matchers.file_write_hits_os_tmp(event.tool_input, event.cwd)
        else:
            fired = matchers.shell_writes_to_os_tmp(
                event.tool_input.get("command"), event.cwd
            )
        return (rule.severity, rule.reason) if fired else None
    if kind == "nudge":
        return _nudge(rule, event)
    if kind == "orchestrator_source_edit":
        if role != "orchestrator":
            return None
        if orchestration_path_allowed(
            matchers.file_write_path(event.tool_input), event.cwd, rule
        ):
            return None
        return (rule.severity, rule.reason)
    if kind == "secret":
        return _secret(rule, event)
    if kind == "stale_handover":
        if event.tool != "send_to_session":
            return None
        stale = stale_handover(event.cwd, rule)
        return (
            (rule.severity, f"STALE-HANDOVER {stale}. {rule.reason}") if stale else None
        )
    if kind == "banned_model":
        patterns = rule.matcher.get("banned_patterns")
        patterns = patterns if isinstance(patterns, list) else []
        if matchers.banned_model_name(
            matchers.model_field_in(event.tool_input), patterns
        ):
            return (rule.severity, rule.reason)
        return None
    return None


def _nudge(rule: Rule, event: Event) -> tuple[str, str] | None:  # noqa: PLR0911
    """K3: count this queue-steer; deny at the cap; a start_turn resets."""
    if event.tool != "send_to_session":
        return None
    target = event.tool_input.get("session_id")
    if not isinstance(target, str) or not target:
        return None
    sender = event.session_id or ""
    delivery = event.tool_input.get("delivery")
    if delivery == "start_turn":
        state.reset_nudge(sender, target)
        return None
    if delivery != rule.matcher.get("delivery", "queue"):
        return None
    cap = rule.matcher.get("cap", 3)
    window = rule.matcher.get("window_ms", 3600000)
    if not isinstance(cap, int) or not isinstance(window, int):
        return None
    count = state.bump_nudge(sender, target, int(time.time() * 1000), window)
    if count >= cap:
        return (rule.severity, rule.reason)
    return None


def _secret(rule: Rule, event: Event) -> tuple[str, str] | None:
    """The secrets file or a token literal; the reason names the kind only."""
    secrets_file = rule.matcher.get("secrets_file", "~/.secrets.zsh")
    if not isinstance(secrets_file, str):
        secrets_file = "~/.secrets.zsh"
    if event.tool in {"read_file", "grep"}:
        if matchers.file_read_hits_secrets_file(
            event.tool_input, event.cwd, secrets_file
        ):
            return (rule.severity, rule.reason)
    elif event.tool in {"bash", "git_bash", "experimental_bash", "process_start"}:
        if matchers.references_secrets_file(
            event.tool_input.get("command"), secrets_file
        ):
            return (rule.severity, rule.reason)
    prefixes = rule.matcher.get("token_prefixes", list(matchers.TOKEN_PREFIXES))
    body_min = rule.matcher.get("token_body_min", 16)
    if not isinstance(prefixes, list) or not isinstance(body_min, int):
        return None
    if (
        matchers.scan_tool_input_for_token(event.tool_input, prefixes, body_min)
        is not None
    ):
        return (rule.severity, rule.reason)
    return None


def orchestration_path_allowed(raw_path: object, cwd: str, rule: Rule) -> bool:
    """K9 allowlist: run folders under the vibe home and orchestration files."""
    matcher = rule.matcher
    names = matcher.get("orchestration_names", [])
    patterns = matcher.get("orchestration_name_patterns", [])
    dirs = matcher.get("orchestration_dirs", [])
    resolved = matchers.resolve_path(raw_path, cwd)
    if resolved is None:
        return False
    home = str(home_dir())
    for template in dirs if isinstance(dirs, list) else []:
        if not isinstance(template, str):
            continue
        base = template.replace("<home>", home)
        base = os.path.normpath(os.path.expanduser(base))
        if resolved == base or resolved.startswith(base + os.sep):
            return True
    name = os.path.basename(resolved)
    if isinstance(names, list) and name in names:
        return True
    if isinstance(patterns, list) and any(
        isinstance(p, str) and fnmatch(name, p) for p in patterns
    ):
        return True
    return False


def stale_handover(cwd: str, rule: Rule) -> str | None:
    """K4: handover.md older than the run folder's newest event, or None.

    A run folder is any project folder that keeps a handover.md. The newer
    signals are STATUS.md, events.jsonl, the inbox directory and every other
    markdown brief in the folder.
    """
    if not cwd:
        return None
    root = Path(cwd)
    handover = root / rule.matcher.get("handover_name", "handover.md")
    if not handover.is_file():
        return None
    try:
        handover_mtime = handover.stat().st_mtime
    except OSError:
        return None
    newest: float | None = None
    names = rule.matcher.get("newer_names", [])
    globs = rule.matcher.get("newer_globs", [])
    candidates: list[Path] = []
    if isinstance(names, list):
        candidates.extend(root / name for name in names if isinstance(name, str))
    if isinstance(globs, list):
        for pattern in globs:
            if isinstance(pattern, str):
                candidates.extend(root.glob(pattern))
    for candidate in candidates:
        if candidate == handover or not candidate.is_file():
            continue
        try:
            mtime = candidate.stat().st_mtime
        except OSError:
            continue
        newest = mtime if newest is None else max(newest, mtime)
    if newest is not None and newest > handover_mtime:
        return str(handover)
    return None
