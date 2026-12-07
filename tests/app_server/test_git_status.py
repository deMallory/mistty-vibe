"""Tests for GitStatusWatcher, lookup_pull_request and the watch protocol (MTY-1255)."""

from __future__ import annotations

import asyncio
from asyncio import base_subprocess
from collections.abc import Callable
import os
from pathlib import Path
import stat
import subprocess
import textwrap
import threading
from typing import Any, cast
from unittest.mock import AsyncMock

import pytest

import vibe.app_server._git_status as git_status_module
from vibe.app_server._git_status import (
    GitStatusWatcher,
    LookupPullRequest,
    Probe,
    lookup_pull_request,
)
from vibe.app_server._model import ProtocolModel, validate_wire
from vibe.app_server.protocol import (
    EXPERIMENTAL_SERVER_METHODS,
    SERVER_METHODS,
    GitStatusUpdatedParams,
    GitStatusWatchParams,
)
from vibe.core.git.statusline import StatusMarkers, WorkingTreeStatus

# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _fake_status(
    *,
    branch: str = "main",
    github_repo: str | None = "owner/repo",
    worktree: str | None = "main",
    insertions: int = 0,
    deletions: int = 0,
    markers: StatusMarkers | None = None,
) -> WorkingTreeStatus:
    return WorkingTreeStatus(
        branch=branch,
        worktree=worktree,
        insertions=insertions,
        deletions=deletions,
        markers=markers or StatusMarkers(),
        github_repo=github_repo,
    )


def _watcher_with_fake(
    notifications: list[tuple[str, ProtocolModel]],
    *,
    probe: Probe | None = None,
    pull_request_lookup: LookupPullRequest | None = None,
    pull_request_interval: float = 0,
) -> GitStatusWatcher:
    async def _notify(method: str, params: ProtocolModel) -> None:
        notifications.append((method, params))

    return GitStatusWatcher(
        _notify,
        probe=probe or (lambda _cwd: _fake_status()),
        pull_request_lookup=pull_request_lookup or AsyncMock(return_value=None),
        interval=0,
        pull_request_interval=pull_request_interval,
    )


async def _wait_until(condition: Callable[[], bool], timeout: float = 2.0) -> None:
    async with asyncio.timeout(timeout):
        while not condition():
            await asyncio.sleep(0.001)


def _updates(
    notifications: list[tuple[str, ProtocolModel]],
) -> list[GitStatusUpdatedParams]:
    return [
        params
        for method, params in notifications
        if method == "workspace/git/statusUpdated"
        and isinstance(params, GitStatusUpdatedParams)
    ]


# ---------------------------------------------------------------------------
# GitStatusWatcher emission
# ---------------------------------------------------------------------------


class TestGitStatusWatcherEmission:
    @pytest.mark.asyncio
    async def test_emits_first_view_immediately(self) -> None:
        notifications: list[tuple[str, ProtocolModel]] = []
        watcher = _watcher_with_fake(notifications)
        watcher.watch("s1", "/some/cwd")
        await _wait_until(lambda: len(_updates(notifications)) >= 1)
        await watcher.stop()

        params = _updates(notifications)[0]
        assert params.session_id == "s1"
        assert params.git is not None

    @pytest.mark.asyncio
    async def test_does_not_repeat_unchanged_view(self) -> None:
        notifications: list[tuple[str, ProtocolModel]] = []
        call_count = 0

        def _probe(_cwd: str) -> WorkingTreeStatus:
            nonlocal call_count
            call_count += 1
            return _fake_status()

        watcher = _watcher_with_fake(notifications, probe=_probe)
        watcher.watch("s1", "/cwd")
        await _wait_until(lambda: call_count >= 3)
        await watcher.stop()

        assert len(_updates(notifications)) == 1

    @pytest.mark.asyncio
    async def test_emits_again_when_view_changes(self) -> None:
        notifications: list[tuple[str, ProtocolModel]] = []
        probe_results = [_fake_status(insertions=0), _fake_status(insertions=5)]
        call_count = 0

        def _probe(_cwd: str) -> WorkingTreeStatus:
            nonlocal call_count
            status = probe_results[min(call_count, len(probe_results) - 1)]
            call_count += 1
            return status

        watcher = _watcher_with_fake(notifications, probe=_probe)
        watcher.watch("s1", "/cwd")
        await _wait_until(lambda: len(_updates(notifications)) >= 2)
        await watcher.stop()

        updates = _updates(notifications)
        assert updates[0].git is not None and updates[0].git.insertions == 0
        assert updates[1].git is not None and updates[1].git.insertions == 5

    @pytest.mark.asyncio
    async def test_cwd_none_emits_git_null_once_and_stops(self) -> None:
        notifications: list[tuple[str, ProtocolModel]] = []
        watcher = _watcher_with_fake(notifications)
        watcher.watch("s1", None)
        await _wait_until(lambda: len(_updates(notifications)) >= 1)
        await asyncio.sleep(0.01)
        await watcher.stop()

        updates = _updates(notifications)
        assert len(updates) == 1
        assert updates[0].git is None


# ---------------------------------------------------------------------------
# GitStatusWatcher PR lookup
# ---------------------------------------------------------------------------


class TestGitStatusWatcherPRLookup:
    @pytest.mark.asyncio
    async def test_lookup_called_once_per_repo_branch(self) -> None:
        notifications: list[tuple[str, ProtocolModel]] = []
        lookup_calls: list[tuple[str, str]] = []
        probe_calls = 0

        def _probe(_cwd: str) -> WorkingTreeStatus:
            nonlocal probe_calls
            probe_calls += 1
            return _fake_status()

        async def _lookup(repo: str, branch: str) -> int | None:
            lookup_calls.append((repo, branch))
            return 7

        watcher = _watcher_with_fake(
            notifications,
            probe=_probe,
            pull_request_lookup=_lookup,
            pull_request_interval=3600,
        )
        watcher.watch("s1", "/cwd")
        await _wait_until(lambda: probe_calls >= 3)
        await watcher.stop()

        assert lookup_calls == [("owner/repo", "main")]

    @pytest.mark.asyncio
    async def test_lookup_called_again_on_branch_change(self) -> None:
        notifications: list[tuple[str, ProtocolModel]] = []
        probe_results = [_fake_status(branch="main"), _fake_status(branch="feature")]
        call_count = 0

        def _probe(_cwd: str) -> WorkingTreeStatus:
            nonlocal call_count
            status = probe_results[min(call_count, len(probe_results) - 1)]
            call_count += 1
            return status

        lookup_calls: list[tuple[str, str]] = []

        async def _lookup(repo: str, branch: str) -> int | None:
            lookup_calls.append((repo, branch))
            return None

        watcher = _watcher_with_fake(
            notifications,
            probe=_probe,
            pull_request_lookup=_lookup,
            pull_request_interval=3600,
        )
        watcher.watch("s1", "/cwd")
        await _wait_until(lambda: ("owner/repo", "feature") in lookup_calls)
        await watcher.stop()

        assert lookup_calls[0] == ("owner/repo", "main")

    @pytest.mark.asyncio
    async def test_lookup_called_again_after_pr_interval(self) -> None:
        notifications: list[tuple[str, ProtocolModel]] = []
        lookup_calls: list[int] = []

        async def _lookup(_repo: str, _branch: str) -> int | None:
            lookup_calls.append(1)
            return 42

        # pull_request_interval=0 means every probe is past the interval
        watcher = _watcher_with_fake(notifications, pull_request_lookup=_lookup)
        watcher.watch("s1", "/cwd")
        await _wait_until(lambda: len(lookup_calls) >= 2)
        await watcher.stop()

        assert len(lookup_calls) >= 2


# ---------------------------------------------------------------------------
# GitStatusWatcher retarget and stop
# ---------------------------------------------------------------------------


class TestGitStatusWatcherLifecycle:
    @pytest.mark.asyncio
    async def test_retarget_before_watch_does_nothing(self) -> None:
        notifications: list[tuple[str, ProtocolModel]] = []
        watcher = _watcher_with_fake(notifications)
        watcher.retarget("s1", "/cwd")
        await asyncio.sleep(0.01)
        await watcher.stop()
        assert notifications == []

    @pytest.mark.asyncio
    async def test_retarget_after_watch_sends_new_session_id(self) -> None:
        notifications: list[tuple[str, ProtocolModel]] = []
        watcher = _watcher_with_fake(notifications)
        watcher.watch("s1", "/cwd")
        await _wait_until(lambda: len(_updates(notifications)) >= 1)
        watcher.retarget("s2", "/cwd")
        await _wait_until(
            lambda: any(u.session_id == "s2" for u in _updates(notifications))
        )
        await watcher.stop()

        assert _updates(notifications)[0].session_id == "s1"

    @pytest.mark.asyncio
    async def test_stop_halts_emission(self) -> None:
        notifications: list[tuple[str, ProtocolModel]] = []
        probe_calls: list[int] = []

        def _probe(_cwd: str) -> WorkingTreeStatus:
            probe_calls.append(1)
            return _fake_status()

        watcher = _watcher_with_fake(notifications, probe=_probe)
        watcher.watch("s1", "/cwd")
        await _wait_until(lambda: len(probe_calls) >= 1)
        await watcher.stop()
        count_after_stop = len(probe_calls)

        await asyncio.sleep(0.05)

        assert len(probe_calls) == count_after_stop


# ---------------------------------------------------------------------------
# lookup_pull_request
# ---------------------------------------------------------------------------


class TestLookupPullRequest:
    @pytest.mark.asyncio
    async def test_returns_none_when_gh_not_on_path(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("PATH", "")
        result = await lookup_pull_request("owner/repo", "main")
        assert result is None

    @pytest.mark.asyncio
    async def test_returns_number_from_fake_gh_script(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        gh = tmp_path / "gh"
        gh.write_text(
            textwrap.dedent("""\
                #!/bin/sh
                echo '{"number":42}'
            """)
        )
        gh.chmod(gh.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        monkeypatch.setenv("PATH", str(tmp_path))
        result = await lookup_pull_request("owner/repo", "main")
        assert result == 42

    @pytest.mark.asyncio
    async def test_returns_none_on_non_zero_exit(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        gh = tmp_path / "gh"
        gh.write_text("#!/bin/sh\nexit 1\n")
        gh.chmod(gh.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        monkeypatch.setenv("PATH", str(tmp_path))
        result = await lookup_pull_request("owner/repo", "main")
        assert result is None

    @pytest.mark.asyncio
    async def test_returns_none_on_timeout_and_kills_child(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        gh = tmp_path / "gh"
        gh.write_text("#!/bin/sh\nexec /bin/sleep 60\n")
        gh.chmod(gh.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        monkeypatch.setenv("PATH", str(tmp_path))
        monkeypatch.setattr(git_status_module, "PR_TIMEOUT_SECONDS", 0.05)
        result = await lookup_pull_request("owner/repo", "main")
        assert result is None


# ---------------------------------------------------------------------------
# stop() during a pull request lookup
# ---------------------------------------------------------------------------


def _watcher_with_real_lookup(notified: asyncio.Event) -> GitStatusWatcher:
    async def _notify(_method: str, _params: ProtocolModel) -> None:
        notified.set()

    return GitStatusWatcher(
        _notify,
        probe=lambda _cwd: _fake_status(),
        pull_request_lookup=lookup_pull_request,
        interval=0,
        pull_request_interval=60,
    )


class TestStopDuringLookup:
    @pytest.mark.skipif(os.name == "nt", reason="the hang is in the Unix transport")
    @pytest.mark.asyncio
    async def test_stop_returns_when_the_lookup_is_cancelled_mid_spawn(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Patches ``_connect_pipes``, a CPython 3.12 private, to hold a spawn open."""
        gh = tmp_path / "gh"
        gh.write_text("#!/bin/sh\necho '{\"number\":42}'\n")
        gh.chmod(gh.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        monkeypatch.setenv("PATH", str(tmp_path))
        entered = asyncio.Event()
        release = asyncio.Event()
        notified = asyncio.Event()
        held: list[asyncio.Task[Any]] = []
        connect = base_subprocess.BaseSubprocessTransport._connect_pipes

        async def hold(
            self: base_subprocess.BaseSubprocessTransport, waiter: asyncio.Future[Any]
        ) -> None:
            held.append(cast(asyncio.Task[Any], asyncio.current_task()))
            entered.set()
            await release.wait()
            await connect(self, waiter)

        monkeypatch.setattr(
            base_subprocess.BaseSubprocessTransport, "_connect_pipes", hold
        )
        watcher = _watcher_with_real_lookup(notified)
        watcher.watch("s1", "/cwd")
        run = watcher._task
        assert run is not None
        spawned = asyncio.create_task(entered.wait())
        sent = asyncio.create_task(notified.wait())
        try:
            await asyncio.wait({spawned, sent}, return_when=asyncio.FIRST_COMPLETED)
            for task in held:
                # What the runner's cancel-all does at teardown: the pipe never
                # connects, so a spawn cancelled now waits on its exit forever.
                task.cancel()
            async with asyncio.timeout(5):
                await watcher.stop()
        finally:
            release.set()
            leftovers = {spawned, sent, run, *held}
            for task in leftovers:
                task.cancel()
            await asyncio.wait(leftovers, timeout=5)

    @pytest.mark.asyncio
    async def test_stop_does_not_wait_for_a_running_gh(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        gh = tmp_path / "gh"
        gh.write_text("#!/bin/sh\nexit 0\n")
        gh.chmod(gh.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        monkeypatch.setenv("PATH", str(tmp_path))
        entered = threading.Event()
        release = threading.Event()
        returned = threading.Event()

        def blocked(args: list[str], **_kwargs: object) -> None:
            try:
                entered.set()
                release.wait(5)
                raise subprocess.TimeoutExpired(args, 0)
            finally:
                returned.set()

        monkeypatch.setattr(subprocess, "run", blocked)
        watcher = _watcher_with_real_lookup(asyncio.Event())
        watcher.watch("s1", "/cwd")
        try:
            assert await asyncio.to_thread(entered.wait, 5)
            async with asyncio.timeout(5):
                await watcher.stop()
            assert not returned.is_set()
        finally:
            release.set()
            async with asyncio.timeout(5):
                await watcher.stop()
            # An executor worker outlives its call, so wait for the call, not
            # the thread.
            if entered.is_set():
                assert await asyncio.to_thread(returned.wait, 5)


# ---------------------------------------------------------------------------
# Protocol contract
# ---------------------------------------------------------------------------


def test_protocol_declares_the_watch() -> None:
    assert "workspace/git/status/watch" in SERVER_METHODS
    assert "workspace/git/status/watch" in EXPERIMENTAL_SERVER_METHODS
    params = validate_wire(GitStatusWatchParams, {"sessionId": "s1"})
    assert params.session_id == "s1"
    with pytest.raises(Exception, match="sessionId"):
        validate_wire(GitStatusWatchParams, {})
