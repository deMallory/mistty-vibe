"""The mistty-memory store read, mirrored for ``internal_tools/read`` (MTY-1253).

One writer owns the store files' shape: the mistty-memory plugin
(``vibe/plugins/builtins/mistty-memory/lib/memory_store.py``). The app server
does not import plugin code (ADR 0002/0007 containment: the plugin folder is
hyphenated and its code is not a package), so this module mirrors the store
path derivation (``vibe_home``, ``memory_root``, ``repo_root``,
``main_checkout``, ``repo_hash``, ``for_scope``) and the record list read.
The contract test writes through the plugin's own ``Store`` and reads back
through this mirror, so any drift fails a test.

Every figure the module reports derives from the store files. The 2.x report
also counted sessions and a mean recall block; the 3.x store holds neither,
so this module prints neither.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any, NamedTuple

from vibe.app_server.protocol import InternalToolModule, InternalToolsReadResponse

__all__ = [
    "SCOPES",
    "StoreRead",
    "default_vibe_home",
    "memory_module",
    "memory_read_response",
    "read_store",
    "repo_hash",
    "store_path",
]

RECORDS_FILE = "records.jsonl"
GLOBAL_DIR = "global"
SCOPES = ("repo", "global")

_HASH_CHARS = 16
_GITDIR = "gitdir:"

_NOTHING_YET = "Nothing stored yet. Stored records appear here as they are added."


def default_vibe_home() -> Path:
    """The plugin's ``vibe_home``, mirrored: the env var, else the home dir."""
    return Path(os.environ.get("VIBE_HOME") or Path.home() / ".vibe").expanduser()


def memory_root(vibe_home: Path) -> Path:
    return vibe_home / "mistty-hub" / "memory"


def repo_root(cwd: Path) -> Path:
    """The nearest directory holding ``.git``, else ``cwd`` itself."""
    resolved = cwd.expanduser().resolve()
    for directory in (resolved, *resolved.parents):
        if (directory / ".git").exists():
            return directory
    return resolved


def main_checkout(root: Path) -> Path:
    """The checkout a linked worktree was added from, else the path itself."""
    dot_git = root / ".git"
    if not dot_git.is_file():
        return root
    pointer = dot_git.read_text(encoding="utf-8").strip()
    if not pointer.startswith(_GITDIR):
        return root
    gitdir = Path(pointer[len(_GITDIR) :].strip())
    if not gitdir.is_absolute():
        gitdir = root / gitdir
    gitdir = gitdir.resolve()
    if gitdir.parent.name != "worktrees" or gitdir.parent.parent.name != ".git":
        return root
    return gitdir.parent.parent.parent


def repo_hash(cwd: Path) -> str:
    resolved = str(main_checkout(repo_root(cwd)))
    return hashlib.sha256(resolved.encode()).hexdigest()[:_HASH_CHARS]


def store_path(scope: str, cwd: Path, vibe_home: Path) -> Path:
    """The plugin's ``Store.for_scope`` path: one log per repo hash or global."""
    name = GLOBAL_DIR if scope == "global" else repo_hash(cwd)
    return memory_root(vibe_home) / name / RECORDS_FILE


class StoreRead(NamedTuple):
    """One store log's read: the fold the plugin's ``records()`` returns, plus
    the counts the hub reports (a damaged line is skipped, never fatal).
    """

    path: Path
    lines: int
    damaged: int
    records: list[dict[str, Any]]

    @property
    def current(self) -> list[dict[str, Any]]:
        return [r for r in self.records if r.get("status") == "current"]

    @property
    def live(self) -> list[dict[str, Any]]:
        return [r for r in self.records if r.get("status") != "superseded"]


def read_store(path: Path) -> StoreRead:
    """The plugin's ``Store.records`` fold, mirrored, with the line counts.

    The log is append-only and folds to the latest snapshot per
    ``content_hash``; a line that does not parse, or parses to something
    without a string ``content_hash``, is skipped and counted.
    """
    try:
        # Not splitlines: it also breaks on U+2028, which JSON keeps raw.
        lines = path.read_text(encoding="utf-8").split("\n")
    except OSError:
        return StoreRead(path=path, lines=0, damaged=0, records=[])
    latest: dict[str, dict[str, Any]] = {}
    damaged = 0
    seen = 0
    for line in lines:
        if not line.strip():
            continue
        seen += 1
        try:
            record = json.loads(line)
        except ValueError:
            damaged += 1
            continue
        if isinstance(record, dict) and isinstance(record.get("content_hash"), str):
            latest[record["content_hash"]] = record
        else:
            damaged += 1
    return StoreRead(
        path=path, lines=seen, damaged=damaged, records=list(latest.values())
    )


def _scope_line(label: str, read: StoreRead) -> str:
    return (
        f"{label} store: {read.lines} lines, {len(read.records)} records after "
        f"the fold, {len(read.current)} current, {len(read.live)} live"
    )


def memory_module(vibe_home: Path, cwd: Path) -> InternalToolModule:
    """The Memory module: both scopes' stores, folded, counted and listed.

    A missing or empty store is a normal state: the module still appears.
    """
    reads = [(scope, read_store(store_path(scope, cwd, vibe_home))) for scope in SCOPES]
    records = [record for _, read in reads for record in read.records]
    current_rules = [
        r for r in records if r.get("status") == "current" and r.get("type") == "rule"
    ]
    live = [r for r in records if r.get("status") != "superseded"]
    damaged = sum(read.damaged for _, read in reads)
    if not records and damaged == 0:
        return InternalToolModule(
            id="memory", title="Memory", summary=_NOTHING_YET, body=_NOTHING_YET
        )
    summary = f"Rules current {len(current_rules)}, live records {len(live)}"
    if damaged:
        summary += f", damaged lines skipped {damaged}"
    body_lines = [_scope_line(scope.capitalize(), read) for scope, read in reads]
    if damaged:
        body_lines.append(f"Damaged lines skipped: {damaged}")
    if current_rules:
        body_lines.append("")
        body_lines.append(f"Current rules ({len(current_rules)}):")
        body_lines.extend(f"- {r['statement']}" for r in current_rules)
    return InternalToolModule(
        id="memory", title="Memory", summary=summary, body="\n".join(body_lines)
    )


def memory_read_response(vibe_home: Path, cwd: Path) -> InternalToolsReadResponse:
    """The ``internal_tools/read`` response: the server's internal tool modules.

    Each read goes to the files again, so the caller runs it off the event loop.
    """
    return InternalToolsReadResponse(modules=[memory_module(vibe_home, cwd)])
