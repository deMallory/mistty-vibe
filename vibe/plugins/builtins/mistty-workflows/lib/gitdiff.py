from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
import subprocess

from signals import WorkflowScriptError

DIFF_TIMEOUT_SECONDS = 20
DIFF_CAP_BYTES = 256 * 1024
_TRUNCATED = "\n[diff truncated]"


def make_git_diff(cwd: Path | None) -> Callable[[str], str] | None:
    """Bind a git-diff callable to a working directory, or None when unset."""
    if cwd is None:
        return None
    return lambda commit: git_diff_since(cwd, commit)


def git_diff_since(cwd: Path, commit: str) -> str:
    require_commit(commit)
    try:
        completed = subprocess.run(
            ["git", "diff", commit],
            cwd=cwd,
            capture_output=True,
            timeout=DIFF_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise WorkflowScriptError("git diff timed out") from exc
    except OSError as exc:
        raise WorkflowScriptError(f"git diff failed to start: {exc}") from exc
    if completed.returncode != 0:
        stderr = completed.stderr.decode("utf-8", "replace").strip()
        raise WorkflowScriptError(
            f"git diff exited with {completed.returncode}: {stderr}"
        )
    text = completed.stdout.decode("utf-8", "replace")
    if len(text.encode("utf-8")) <= DIFF_CAP_BYTES:
        return text
    clipped = text.encode("utf-8")[:DIFF_CAP_BYTES].decode("utf-8", "ignore")
    return clipped + _TRUNCATED


def require_commit(commit: str) -> None:
    if not commit or not commit.isascii() or not commit.isalnum():
        raise WorkflowScriptError(
            f"git_diff_since expects a commit hash, got: {commit}"
        )
