#!/usr/bin/env python3
"""Leak guard for the this fork fork (branch mistty-3.x).

The pre-push hook wires this in through the committed scripts/denylist-pre-push.sh:

    .git/hooks/pre-push: exec sh <repo>/scripts/denylist-pre-push.sh

It scans added lines, file names and commit identities against the denylist,
then runs gitleaks on the same scope. Any hit refuses the commit or the push.

The denylist is never read from inside the repo: it names the strings it
guards, so committing it would publish them. It comes from the path in
$MISTTY_DENYLIST, default the mistty3 home/denylist.txt. When that file is missing
the guard prints a warning and skips the scan, so a clone without the private
denylist can still commit and push.
"""

from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

REPO = Path(__file__).resolve().parent.parent
GITLEAKS_CONFIG = REPO / ".gitleaks.toml"
ZERO = "0" * 40


def external_path(env_var: str, name: str) -> Path:
    """Path of a private config file: $<env_var>, default the mistty3 home/<name>."""
    env = os.environ.get(env_var)
    return Path(env) if env else Path.home() / ".mistty3" / name


DENYLIST = external_path("MISTTY_DENYLIST", "denylist.txt")


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], check=True, capture_output=True, text=True
    ).stdout


def patterns() -> list[re.Pattern[str]]:
    lines = DENYLIST.read_text().splitlines()
    return [
        re.compile(line, re.IGNORECASE)
        for line in lines
        if line.strip() and not line.startswith("#")
    ]


def added_lines(diff: str) -> list[str]:
    # File names count too: a path can leak as easily as content.
    out = []
    for line in diff.splitlines():
        if line.startswith("+++ b/"):
            out.append(line[6:])
        elif line.startswith("+") and not line.startswith("+++"):
            out.append(line[1:])
    return out


def scan(label: str, lines: list[str]) -> int:
    hits = 0
    for pattern in patterns():
        for line in lines:
            if pattern.search(line):
                print(
                    f"leak guard: {label}: /{pattern.pattern}/ in: {line[:160]}",
                    file=sys.stderr,
                )
                hits += 1
    return hits


def gitleaks(args: list[str]) -> int:
    if shutil.which("gitleaks") is None:
        print("leak guard: gitleaks not installed, refusing", file=sys.stderr)
        return 1
    result = subprocess.run([
        "gitleaks",
        *args,
        "--config",
        str(GITLEAKS_CONFIG),
        "--no-banner",
        "--redact",
    ])
    return 1 if result.returncode else 0


def staged() -> int:
    hits = scan(
        "staged diff", added_lines(git("diff", "--cached", "-U0", "--no-color"))
    )
    for var in ("GIT_AUTHOR_IDENT", "GIT_COMMITTER_IDENT"):
        hits += scan(var, [git("var", var).rsplit(">", 1)[0]])
    return hits + gitleaks(["protect", "--staged"])


def push() -> int:
    hits = 0
    for line in sys.stdin.read().splitlines():
        _, local_sha, _, remote_sha = line.split()
        if local_sha == ZERO:
            continue  # a branch delete sends nothing
        if remote_sha == ZERO:
            revs = git("rev-list", local_sha, "--not", "--remotes").split()
            if not revs:
                continue
            log_range = (
                f"{revs[-1]}^..{local_sha}"
                if git("rev-list", "--parents", "-n1", revs[-1]).split()[1:]
                else local_sha
            )
        else:
            log_range = f"{remote_sha}..{local_sha}"
        meta = git("log", "--format=%an <%ae>%n%cn <%ce>%n%B", log_range).splitlines()
        hits += scan(f"push {log_range} identity or message", meta)
        hits += scan(
            f"push {log_range}",
            added_lines(git("log", "-p", "--no-color", "--format=", log_range)),
        )
        hits += gitleaks(["detect", f"--log-opts={log_range}"])
    return hits


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode not in {"staged", "push"}:
        print("usage: leak_guard.py staged|push", file=sys.stderr)
        return 2
    if not DENYLIST.is_file():
        print(
            f"leak guard: denylist not found at {DENYLIST}, skipping the scan",
            file=sys.stderr,
        )
        return 0
    hits = staged() if mode == "staged" else push()
    if hits:
        print(f"leak guard: refused, {hits} hit(s)", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
