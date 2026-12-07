"""Parse the rule corpus shipped inside the plugin (MTY-1208, port of 2.x _corpus.py).

The corpus is the set of files under ``corpus/`` ported from the 2.x
``vibe/core/governance/corpus`` export: the writ-native nodes of the user's
own Apache-2.0 repo. Third-party nodes were excluded at port time; no shipped
file references them. Two formats live there:

* one ``rules.md`` per domain dir, rules delimited by
  ``<!-- RULE START: ID -->`` / ``<!-- RULE END: ID -->`` markers;
* one YAML-frontmatter file per node under ``methodology/``.

Plain parsing only: no index, no ranking, no I/O beyond reading corpus files.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import Any

CORPUS_DIR = Path(__file__).resolve().parent.parent / "corpus"

_RULE_BLOCK = re.compile(
    r"<!-- RULE START: (?P<rule_id>[A-Z0-9-]+) -->(?P<body>.*?)<!-- RULE END:",
    re.DOTALL,
)
_FIELD = re.compile(
    r"^\*\*(?P<name>Domain|Category|Severity|Scope|Mandatory|Judge_Enforcement|Judge_Policy|Judge_Pretool_Trigger)\*\*:\s*(.+)$",
    re.MULTILINE,
)
_SECTION_NAMES = ("Trigger", "Statement", "Rationale")
_SECTION = {
    name: re.compile(
        rf"^### {name}\s*\n(?P<body>.*?)(?=^### |\Z)", re.MULTILINE | re.DOTALL
    )
    for name in _SECTION_NAMES
}
_RELATED = re.compile(r"^Related rules:\s*(.+)$", re.MULTILINE)

_NODE_ID_KEYS = (
    "rule_id",
    "antipattern_id",
    "playbook_id",
    "skill_id",
    "technique_id",
    "phase_id",
    "category_id",
    "role_id",
    "forbidden_id",
    "example_id",
    "scenario_id",
    "rationalization_id",
)

_QUOTE_CHARS = "'\""
_INDENT_CHARS = {" ", "\t"}
_MIN_QUOTED_LEN = 2
_TRUE_LITERALS = {"true", "True"}
_FALSE_LITERALS = {"false", "False"}


@dataclass
class CorpusRule:
    """One injectable rule, with the links the retrieval graph reads."""

    rule_id: str
    domain: str
    severity: str
    scope: str
    trigger: str
    statement: str
    category: str | None = None
    mandatory: bool = False
    confidence: str | None = None
    rationale: str | None = None
    tags: list[str] = field(default_factory=list)
    related: list[str] = field(default_factory=list)
    counter_nodes: list[str] = field(default_factory=list)
    abstraction_ids: list[str] = field(default_factory=list)
    applicability_scope: list[str] = field(default_factory=list)
    trigger_keywords: list[str] = field(default_factory=list)
    judge_enforcement: str | None = None
    judge_policy: str | None = None
    judge_pretool_trigger: str | None = None
    source_path: Path = field(default_factory=lambda: Path("rules.md"))


def _clean(text: str) -> str:
    return " ".join(text.split())


def _split_ids(text: str) -> list[str]:
    return [part.strip().rstrip(".") for part in text.split(",") if part.strip()]


def _unquote(value: str) -> str:
    value = value.strip()
    quoted = len(value) >= _MIN_QUOTED_LEN and value[0] == value[-1]
    if quoted and value[0] in _QUOTE_CHARS:
        return value[1:-1]
    return value


def _scalar(value: str) -> Any:
    if value in _TRUE_LITERALS:
        return True
    if value in _FALSE_LITERALS:
        return False
    return value


def _parse_frontmatter(lines: list[str]) -> dict[str, Any]:
    """Parse the YAML subset the corpus frontmatter uses, stdlib only.

    The shipped nodes need exactly: ``key: value`` scalars with indented,
    space-folded continuation lines, quoted scalars and plain ``- item``
    string lists. List items that start a mapping (the ``edges`` entries)
    are skipped: no shipped rule reads them.
    """
    meta: dict[str, Any] = {}
    index = 0
    while index < len(lines):
        line = lines[index]
        index += 1
        if not line.strip():
            continue
        match = re.match(r"^([A-Za-z_][\w-]*):(?:\s+(.*))?$", line)
        if match is None:
            continue
        key, value = match.group(1), match.group(2) or ""
        if value:
            parts = [value]
            while index < len(lines) and lines[index][:1] in _INDENT_CHARS:
                parts.append(lines[index].strip())
                index += 1
            meta[key] = _scalar(_unquote(" ".join(parts)))
            continue
        items: list[str] = []
        while index < len(lines) and lines[index].lstrip().startswith("- "):
            item = lines[index].lstrip()[2:].strip()
            index += 1
            if ": " in item or item.endswith(":"):
                while index < len(lines) and lines[index][:1] in _INDENT_CHARS:
                    index += 1
                continue
            items.append(_unquote(item))
        if items:
            meta[key] = items
    return meta


def parse_domain_rules(
    text: str, source_path: Path = Path("rules.md")
) -> list[CorpusRule]:
    """Parse one domain ``rules.md`` into rules, in file order."""
    rules: list[CorpusRule] = []
    for match in _RULE_BLOCK.finditer(text):
        body = match.group("body")
        fields = {m.group("name"): _clean(m.group(2)) for m in _FIELD.finditer(body)}
        sections: dict[str, str] = {}
        for name in _SECTION_NAMES:
            section_match = _SECTION[name].search(body)
            sections[name] = (
                _clean(section_match.group("body")) if section_match else ""
            )
        related_match = _RELATED.search(body)
        rules.append(
            CorpusRule(
                rule_id=match.group("rule_id"),
                domain=fields.get("Domain", "").lower(),
                category=fields.get("Category"),
                severity=fields.get("Severity", "").lower(),
                scope=fields.get("Scope", "").lower(),
                mandatory=fields.get("Mandatory", "").lower() == "true",
                trigger=sections["Trigger"],
                statement=sections["Statement"],
                rationale=sections["Rationale"] or None,
                related=_split_ids(related_match.group(1)) if related_match else [],
                judge_enforcement=(
                    fields["Judge_Enforcement"].lower()
                    if "Judge_Enforcement" in fields
                    else None
                ),
                judge_policy=fields.get("Judge_Policy"),
                judge_pretool_trigger=fields.get("Judge_Pretool_Trigger"),
                source_path=source_path,
            )
        )
    return rules


def parse_methodology_file(
    text: str, source_path: Path | None = None
) -> CorpusRule | None:
    """Parse one YAML-frontmatter methodology node. ``None`` when it is not one."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if end is None:
        return None
    meta = _parse_frontmatter(lines[1:end])
    if not meta:
        return None
    rule_id = next((meta[key] for key in _NODE_ID_KEYS if meta.get(key)), None)
    if not rule_id or not meta.get("trigger") or not meta.get("statement"):
        return None
    return CorpusRule(
        rule_id=str(rule_id),
        domain=str(meta.get("domain", "")).lower(),
        category=(str(meta["category"]) if meta.get("category") else None),
        severity=str(meta.get("severity", "")).lower(),
        scope=str(meta.get("scope", "")).lower(),
        mandatory=bool(meta.get("mandatory", False)),
        confidence=(
            str(meta["confidence"]).lower() if meta.get("confidence") else None
        ),
        trigger=_clean(str(meta["trigger"])),
        statement=_clean(str(meta["statement"])),
        rationale=_clean(str(meta["rationale"])) if meta.get("rationale") else None,
        tags=[str(tag) for tag in meta.get("tags") or []],
        related=[str(node) for node in meta.get("counter_nodes") or []],
        counter_nodes=[str(node) for node in meta.get("counter_nodes") or []],
        applicability_scope=[str(s) for s in meta.get("applicability_scope") or []],
        trigger_keywords=[str(k) for k in meta.get("trigger_keywords") or []],
        judge_enforcement=(
            str(meta["judge_enforcement"]).lower()
            if meta.get("judge_enforcement")
            else None
        ),
        judge_policy=(str(meta["judge_policy"]) if meta.get("judge_policy") else None),
        judge_pretool_trigger=(
            str(meta["judge_pretool_trigger"])
            if meta.get("judge_pretool_trigger")
            else None
        ),
        source_path=source_path or Path("methodology"),
    )


def _load_abstractions(path: Path) -> list[dict[str, Any]]:
    import json

    with path.open(encoding="utf-8") as handle:
        return json.load(handle).get("abstractions") or []


def _attach_abstractions(rules: list[CorpusRule]) -> None:
    """Fold ``abstractions.json`` cluster membership into each rule."""
    path = CORPUS_DIR / "abstractions.json"
    if not path.is_file():
        return
    by_id = {rule.rule_id: rule for rule in rules}
    for abstraction in _load_abstractions(path):
        for rule_id in abstraction.get("rule_ids") or []:
            rule = by_id.get(str(rule_id))
            if rule is not None:
                rule.abstraction_ids.append(str(abstraction["abstraction_id"]))


def load_corpus() -> list[CorpusRule]:
    """Every rule in the shipped corpus, domain files then methodology nodes."""
    rules: list[CorpusRule] = []
    for path in sorted(CORPUS_DIR.glob("*/rules.md")):
        rules.extend(
            parse_domain_rules(path.read_text(encoding="utf-8"), source_path=path)
        )
    for path in sorted(CORPUS_DIR.glob("methodology/*.md")):
        rule = parse_methodology_file(
            path.read_text(encoding="utf-8"), source_path=path
        )
        if rule is not None:
            rules.append(rule)
    _attach_abstractions(rules)
    return rules
