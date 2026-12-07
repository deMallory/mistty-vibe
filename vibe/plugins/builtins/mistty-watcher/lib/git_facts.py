"""One bounded git probe, as an argv list with a timeout.

`status --porcelain=v2 --branch` answers the sha, the branch and every changed
path in a single call, so a turn pays one subprocess at most. The probe never
prompts, never runs a shell and never raises: a missing repository yields None.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import subprocess

GIT_TIMEOUT_S = 5.0
MAX_PATHS = 20
# Fewer space-separated fields than this cannot carry a porcelain v2 path.
PORCELAIN_V2_FIELDS = 9


@dataclass(frozen=True)
class Head:
    """What the probe found: the commit, the branch and the changed paths."""

    sha: str
    branch: str
    staged: int
    unstaged: int
    untracked: int
    changed: int
    paths: tuple[str, ...]


def _report(sha: str, branch: str, counters: dict[str, int], paths: list[str]) -> Head:
    return Head(
        sha=sha,
        branch=branch,
        staged=counters["staged"],
        unstaged=counters["unstaged"],
        untracked=counters["untracked"],
        changed=counters["changed"],
        paths=tuple(sorted(paths)[:MAX_PATHS]),
    )


def _path(kind: str, fields: list[str]) -> str:
    """The path column of a v2 row; each row kind keeps it in its own slot."""
    match kind:
        case "1":
            return " ".join(fields[8:])
        case "2":
            return " ".join(fields[9:])
        case "u":
            return " ".join(fields[10:])
        case _:
            return ""


def parse(text: str) -> Head | None:
    """Read porcelain v2 text; None when it holds no branch header at all."""
    sha = ""
    branch = ""
    counters = {"staged": 0, "unstaged": 0, "untracked": 0, "changed": 0}
    paths: list[str] = []
    for line in text.splitlines():
        if line.startswith("# branch.oid "):
            sha = line.removeprefix("# branch.oid ")
            continue
        if line.startswith("# branch.head "):
            branch = line.removeprefix("# branch.head ")
            continue
        if line.startswith("#"):
            continue
        kind = line[:1]
        if kind == "?":
            counters["untracked"] += 1
            counters["changed"] += 1
            paths.append(line[2:])
            continue
        fields = line.split("\t")[0].split(" ")
        if len(fields) < PORCELAIN_V2_FIELDS:
            continue
        counters["changed"] += 1
        mark = fields[1]
        if mark[:1] != ".":
            counters["staged"] += 1
        if mark[1:2] != ".":
            counters["unstaged"] += 1
        paths.append(_path(kind, fields))
    if not sha and not branch:
        return None
    return _report(sha, branch, counters, paths)


def read(cwd: str | None) -> Head | None:
    """The probe's reading of `cwd`, or None when git cannot answer there."""
    if not cwd or not Path(cwd).is_dir():
        return None
    try:
        done = subprocess.run(
            ["git", "-C", cwd, "status", "--porcelain=v2", "--branch"],
            check=False,
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_S,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode != 0:
        return None
    return parse(done.stdout)
