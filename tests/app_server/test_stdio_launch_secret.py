"""The launch-secret fd read at boot (MTY-1257).

The spawner names the fd in ``VIBE_LAUNCH_SECRET_FD``; the server pops that
variable at once, so no spawned tool inherits it. Without it the fd is never
touched, because any other launcher may hold an unrelated descriptor there.
With it, only a FIFO is read and closed.
"""

from __future__ import annotations

from collections.abc import Iterator
import os
from pathlib import Path

import pytest

from vibe.app_server.stdio import _LAUNCH_SECRET_FD_ENV, _launch_secret_from_env


def _fd_is_open(fd: int) -> bool:
    try:
        os.fstat(fd)
    except OSError:
        return False
    return True


@pytest.fixture
def preserve_fd3() -> Iterator[None]:
    """Keep the test process's own fd 3 across the test."""
    saved = os.dup(3) if _fd_is_open(3) else None
    try:
        yield
    finally:
        if saved is not None:
            os.dup2(saved, 3)
            os.close(saved)
        elif _fd_is_open(3):
            os.close(3)


def _pipe_on_fd3(payload: bytes) -> int:
    """Put a pipe's read end on fd 3 and write ``payload`` into it."""
    read_end, write_end = os.pipe()
    os.dup2(read_end, 3)
    os.close(read_end)
    os.write(write_end, payload)
    return write_end


def test_env_absent_leaves_fd3_untouched(
    preserve_fd3: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(_LAUNCH_SECRET_FD_ENV, raising=False)
    write_end = _pipe_on_fd3(b"payload")
    try:
        assert _launch_secret_from_env() is None
        assert _fd_is_open(3)
        assert os.read(3, 64) == b"payload"
    finally:
        os.close(write_end)


def test_env_with_a_pipe_reads_closes_and_pops(
    preserve_fd3: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_end = _pipe_on_fd3(b"launch-secret-bytes")
    os.close(write_end)
    monkeypatch.setenv(_LAUNCH_SECRET_FD_ENV, "3")
    assert _launch_secret_from_env() == b"launch-secret-bytes"
    assert not _fd_is_open(3)
    assert os.environ.get(_LAUNCH_SECRET_FD_ENV) is None


def test_env_with_a_non_fifo_fd_returns_none_and_leaves_it_open(
    preserve_fd3: None, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    regular = tmp_path / "regular"
    regular.write_bytes(b"not a pipe")
    fd = os.open(regular, os.O_RDONLY)
    os.dup2(fd, 3)
    os.close(fd)
    monkeypatch.setenv(_LAUNCH_SECRET_FD_ENV, "3")
    assert _launch_secret_from_env() is None
    assert _fd_is_open(3)
    assert os.environ.get(_LAUNCH_SECRET_FD_ENV) is None


def test_env_with_a_missing_fd_returns_none(
    preserve_fd3: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    if _fd_is_open(3):
        os.close(3)
    monkeypatch.setenv(_LAUNCH_SECRET_FD_ENV, "3")
    assert _launch_secret_from_env() is None
