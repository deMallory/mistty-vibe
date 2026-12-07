"""Pushes the attached session's git status to a client that asked for it."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
import json
import os
from pathlib import Path
import shutil
import subprocess
import time

from vibe.app_server._model import ProtocolModel
from vibe.app_server.protocol import GitStatusUpdatedParams, GitStatusView
from vibe.core.git.errors import GitError
from vibe.core.git.repo import GitRepo
from vibe.core.git.statusline import WorkingTreeStatus
from vibe.observability.logging import logger

GIT_STATUS_UPDATED = "workspace/git/statusUpdated"
PROBE_INTERVAL_SECONDS = 5.0
PR_INTERVAL_SECONDS = 30.0
PR_TIMEOUT_SECONDS = 5.0

type Notify = Callable[[str, ProtocolModel], Awaitable[None]]
type Probe = Callable[[str], WorkingTreeStatus | None]
type LookupPullRequest = Callable[[str, str], Awaitable[int | None]]


def probe_working_tree(cwd: str) -> WorkingTreeStatus | None:
    try:
        with GitRepo.open(Path(cwd)) as repo:
            return repo.working_tree_status()
    except GitError:
        return None


async def lookup_pull_request(repo: str, branch: str) -> int | None:
    gh = shutil.which("gh")
    if gh is None:
        return None
    # A thread, not an asyncio subprocess: an asyncio spawn cancelled before
    # its pipe-connect task runs waits on its exit forever (MTY-1006). A
    # cancelled thread still kills and reaps gh at the timeout.
    try:
        result = await asyncio.to_thread(
            subprocess.run,
            [gh, "pr", "view", branch, "--repo", repo, "--json", "number"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env={**os.environ, "GH_PROMPT_DISABLED": "1"},
            timeout=PR_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return _pull_request_number(result.stdout) if result.returncode == 0 else None


class GitStatusWatcher:
    """One background probe of the root session's checkout, started on request."""

    def __init__(
        self,
        notify: Notify,
        *,
        probe: Probe = probe_working_tree,
        pull_request_lookup: LookupPullRequest = lookup_pull_request,
        interval: float = PROBE_INTERVAL_SECONDS,
        pull_request_interval: float = PR_INTERVAL_SECONDS,
    ) -> None:
        self._notify = notify
        self._probe = probe
        self._lookup = pull_request_lookup
        self._interval = interval
        self._pull_request_interval = pull_request_interval
        self._task: asyncio.Task[None] | None = None

    def watch(self, session_id: str, cwd: str | None) -> None:
        self._restart(session_id, cwd)

    def retarget(self, session_id: str, cwd: str | None) -> None:
        if self._task is not None:
            self._restart(session_id, cwd)

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is None:
            return
        task.cancel()
        await asyncio.wait([task])

    def _restart(self, session_id: str, cwd: str | None) -> None:
        if self._task is not None:
            self._task.cancel()
        self._task = asyncio.create_task(self._run(session_id, cwd))
        self._task.add_done_callback(_log_failure)

    async def _run(self, session_id: str, cwd: str | None) -> None:
        if cwd is None:
            await self._notify(
                GIT_STATUS_UPDATED, GitStatusUpdatedParams(session_id=session_id)
            )
            return
        sent: GitStatusView | None = None
        first = True
        pull_request: int | None = None
        looked_up: tuple[str, str] | None = None
        looked_up_at = 0.0
        while True:
            status = await asyncio.to_thread(self._probe, cwd)
            key = _pull_request_key(status)
            stale = time.monotonic() - looked_up_at >= self._pull_request_interval
            if key != looked_up or (key is not None and stale):
                pull_request = None if key is None else await self._lookup(*key)
                looked_up, looked_up_at = key, time.monotonic()
            view = _view(status, pull_request)
            if first or view != sent:
                await self._notify(
                    GIT_STATUS_UPDATED,
                    GitStatusUpdatedParams(session_id=session_id, git=view),
                )
                first, sent = False, view
            await asyncio.sleep(self._interval)


def _pull_request_key(status: WorkingTreeStatus | None) -> tuple[str, str] | None:
    if status is None or status.github_repo is None or status.branch is None:
        return None
    return status.github_repo, status.branch


def _view(
    status: WorkingTreeStatus | None, pull_request: int | None
) -> GitStatusView | None:
    if status is None:
        return None
    markers = status.markers
    return GitStatusView(
        branch=status.branch,
        worktree=status.worktree,
        insertions=status.insertions,
        deletions=status.deletions,
        conflicts=markers.conflicts,
        staged=markers.staged,
        unstaged=markers.unstaged,
        untracked=markers.untracked,
        pull_request=pull_request,
    )


def _pull_request_number(stdout: bytes) -> int | None:
    try:
        payload = json.loads(stdout)
    except ValueError:
        return None
    number = payload.get("number") if isinstance(payload, dict) else None
    return number if isinstance(number, int) else None


def _log_failure(task: asyncio.Task[None]) -> None:
    if not task.cancelled() and (exc := task.exception()) is not None:
        logger.warning("Git status watch failed", exc_info=exc)
