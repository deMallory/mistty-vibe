"""Working-tree facts for a ccstatusline-style git row."""

from __future__ import annotations

from dataclasses import dataclass
import re

_CONFLICT = re.compile(r"^(DD|AU|UD|UA|DU|AA|UU)")
_STAGED = re.compile(r"^[MADRCTU]")
_UNSTAGED = re.compile(r"^.[MADRCTU]")
_INSERTIONS = re.compile(r"(\d+) insertions?\(\+\)")
_DELETIONS = re.compile(r"(\d+) deletions?\(-\)")
_STATUS_CODE_WIDTH = 2


@dataclass(frozen=True)
class StatusMarkers:
    conflicts: bool = False
    staged: bool = False
    unstaged: bool = False
    untracked: bool = False


@dataclass(frozen=True)
class WorkingTreeStatus:
    branch: str | None
    worktree: str | None
    insertions: int
    deletions: int
    markers: StatusMarkers
    github_repo: str | None


def parse_porcelain(output: str) -> StatusMarkers:
    """Read `git status --porcelain -z`; a rename or copy entry skips its source path."""
    conflicts = staged = unstaged = untracked = False
    skip = False
    for entry in output.split("\0"):
        if skip:
            skip = False
            continue
        if len(entry) < _STATUS_CODE_WIDTH:
            continue
        code = entry[:_STATUS_CODE_WIDTH]
        untracked = untracked or code == "??"
        conflicts = conflicts or _CONFLICT.match(code) is not None
        staged = staged or _STAGED.match(code) is not None
        unstaged = unstaged or _UNSTAGED.match(code) is not None
        skip = "R" in code or "C" in code
    return StatusMarkers(conflicts, staged, unstaged, untracked)


def parse_shortstat(output: str) -> tuple[int, int]:
    insertions = _INSERTIONS.search(output)
    deletions = _DELETIONS.search(output)
    return (
        int(insertions.group(1)) if insertions else 0,
        int(deletions.group(1)) if deletions else 0,
    )


def worktree_name(git_dir: str) -> str | None:
    """`main` for the primary checkout, the linked worktree's name otherwise."""
    git_dir = git_dir.strip()
    if git_dir == ".git" or git_dir.endswith("/.git"):
        return "main"
    for marker in (".git/worktrees/", "/worktrees/"):
        if marker in git_dir:
            return git_dir.rsplit(marker, 1)[1] or None
    return None
