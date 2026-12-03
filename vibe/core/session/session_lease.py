"""Which sessions a live process holds, written to and read from their leases
on disk.

``SessionLease`` takes and releases the lease of a session this process runs;
``held_session_ids`` answers which of a store's sessions any live process
holds.
"""

from __future__ import annotations

from collections.abc import Collection, Iterator
from contextlib import contextmanager, suppress
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import re
from typing import Any, Self

from vibe.core.utils.file_lock import acquire_file_lock, release_file_lock
from vibe.utils.platform import PRIVATE_DIRECTORY_MODE

# The lease format (seed byte, {id}.lock, {id}.lock.json, .registry) is shared
# with the twin in
# harness/runtimes/python/python/mistralai_vibe_local_harness/vibe/_storage.py
# and with the reader below and in vibe/app_server/_storage_usage/live.py.
# Change them together.
_SESSION_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
_LEASES_DIR = "active"
_LEASE_SUFFIX = ".lock"
_REGISTRY = ".registry"


class SessionBusyError(RuntimeError):
    def __init__(self, session_id: str) -> None:
        self.session_id = session_id
        super().__init__(f"Session is already open: {session_id}")


class SessionLease:
    """The lease of one session, held while this process runs it.

    ``acquire`` fails with ``SessionBusyError`` when another live process holds
    the same session; ``release``, or leaving the ``with`` block, gives it up.
    """

    def __init__(self, root: Path, session_id: str) -> None:
        if _SESSION_ID_PATTERN.fullmatch(session_id) is None:
            raise ValueError(f"invalid session ID: {session_id!r}")
        self._path = root / _LEASES_DIR / f"{session_id}{_LEASE_SUFFIX}"
        self._diagnostic_path = root / _LEASES_DIR / f"{session_id}{_LEASE_SUFFIX}.json"
        self._session_id = session_id
        self._file: Any | None = None

    @property
    def path(self) -> Path:
        return self._path

    @property
    def diagnostic_path(self) -> Path:
        return self._diagnostic_path

    def acquire(self) -> Self:
        if self._file is not None:
            raise RuntimeError("session lease is already acquired")
        if self._path.parents[1].is_symlink() or self._path.parent.is_symlink():
            raise ValueError("session lease path cannot contain a symbolic link")
        self._path.parent.mkdir(
            mode=PRIVATE_DIRECTORY_MODE, parents=True, exist_ok=True
        )
        with lease_directory_lock(self._path.parent):
            self._path.touch(mode=0o600, exist_ok=True)
            file = self._path.open("a+b")
            try:
                acquire_file_lock(file)
            except BlockingIOError as exc:
                file.close()
                raise SessionBusyError(self._session_id) from exc
            try:
                diagnostic = {
                    "lease_version": 1,
                    "session_id": self._session_id,
                    "process_id": os.getpid(),
                    "acquired_at": _timestamp(),
                }
                # The diagnostic sits beside the lock, not inside it: Windows
                # byte-range locks make the lock file unreadable while held.
                # Readers must tolerate a torn read during acquire.
                self._diagnostic_path.touch(mode=0o600, exist_ok=True)
                with self._diagnostic_path.open("wb") as diagnostic_file:
                    diagnostic_file.write(
                        json.dumps(
                            diagnostic,
                            ensure_ascii=False,
                            separators=(",", ":"),
                            sort_keys=True,
                        ).encode()
                        + b"\n"
                    )
                    diagnostic_file.flush()
                    os.fsync(diagnostic_file.fileno())
            except BaseException:
                # A lease that cannot publish its diagnostic is not acquired:
                # undo the lock so the caller can retry. BaseException, not
                # OSError: the guarded block also runs non-OS code (_timestamp,
                # getpid, json.dumps), and a Ctrl-C there must roll back too —
                # lease_directory_lock uses the same width for that reason.
                # The unlock can itself fail on Windows; the close must still
                # run — closing the descriptor releases the OS-level lock on
                # every platform, so the lease cannot stay stuck.
                try:
                    release_file_lock(file)
                finally:
                    file.close()
                with suppress(OSError):
                    self._path.unlink(missing_ok=True)
                raise
            self._file = file
        return self

    def release(self) -> None:
        if self._file is None:
            return
        file = self._file
        self._file = None
        with lease_directory_lock(self._path.parent):
            try:
                release_file_lock(file)
            finally:
                file.close()
            # An out-of-band reader can hold either file open on Windows and
            # make unlink fail; leftovers are harmless (the next acquire
            # reuses the lock file and overwrites the diagnostic).
            with suppress(OSError):
                self._path.unlink(missing_ok=True)
            with suppress(OSError):
                self._diagnostic_path.unlink(missing_ok=True)

    def __enter__(self) -> Self:
        return self.acquire()

    def __exit__(self, *_exc: object) -> None:
        self.release()


@contextmanager
def lease_directory_lock(directory: Path) -> Iterator[None]:
    """Hold ``directory``'s registry lock, the one lease owners acquire and
    release under. Creates the registry file when missing but never touches
    it, so its mtime stays unchanged for readers polling it; never creates
    ``directory`` itself. Raises ``FileNotFoundError`` when it is missing.
    """
    flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0)
    file = os.fdopen(os.open(directory / _REGISTRY, flags, 0o600), "r+b")
    try:
        acquire_file_lock(file, blocking=True)
    except BaseException:
        file.close()
        raise
    try:
        yield
    finally:
        try:
            release_file_lock(file)
        finally:
            file.close()


def held_session_ids(
    root: Path, *, only: Collection[str] | None = None
) -> frozenset[str]:
    """The sessions of the store at ``root`` whose lease a live process holds;
    with ``only``, just those of them, without listing the lease folder.

    One pass under the registry lock, taken blocking, trying each lease file
    without blocking, as the Runtime's ``session_is_live`` does for one. It
    never creates, deletes or touches a file, so it cannot make an open fail
    or let a second owner in. Fails toward held, so a session in use is never
    treated as closed: a lease that exists but cannot be opened or locked is
    held, and when the registry cannot be opened every lease file is (also
    when its blocking lock gives up, which only Windows does, after about
    ten seconds).
    No lease folder means no session is held; names that are no session id
    are ignored.
    """
    directory = root / _LEASES_DIR
    wanted = (
        None
        if only is None
        else [item for item in dict.fromkeys(only) if _is_session_id(item)]
    )
    try:
        with lease_directory_lock(directory):
            return frozenset(_probe(directory, wanted))
    except FileNotFoundError:
        return frozenset()
    except OSError:
        return frozenset(_existing_leases(directory, wanted))


def _is_session_id(name: str) -> bool:
    return _SESSION_ID_PATTERN.fullmatch(name) is not None


def _lease_names(directory: str) -> list[str]:
    try:
        names = os.listdir(directory)
    except OSError:
        return []
    return [
        name.removesuffix(_LEASE_SUFFIX)
        for name in names
        if name.endswith(_LEASE_SUFFIX)
        and _is_session_id(name.removesuffix(_LEASE_SUFFIX))
    ]


def _existing_leases(directory: Path, wanted: list[str] | None) -> set[str]:
    folder = os.fspath(directory)
    if wanted is None:
        return set(_lease_names(folder))
    return {
        session_id
        for session_id in wanted
        if os.path.lexists(os.path.join(folder, session_id + _LEASE_SUFFIX))
    }


def _probe(directory: Path, wanted: list[str] | None) -> set[str]:
    # Plain strings and raw descriptors: a read probes every lease, and the
    # pathlib and buffering overhead per file was most of a read's time.
    folder = os.fspath(directory)
    session_ids = _lease_names(folder) if wanted is None else wanted
    flags = os.O_RDWR | getattr(os, "O_BINARY", 0)
    held: set[str] = set()
    for session_id in session_ids:
        try:
            descriptor = os.open(
                os.path.join(folder, session_id + _LEASE_SUFFIX), flags
            )
        except FileNotFoundError:
            continue
        except OSError:
            # A folder in its place, or access denied: held, the safe side.
            held.add(session_id)
            continue
        with os.fdopen(descriptor, "r+b", buffering=0) as file:
            try:
                acquire_file_lock(file)
            except OSError:
                held.add(session_id)
                continue
            release_file_lock(file)
    return held


def _timestamp() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


__all__ = [
    "SessionBusyError",
    "SessionLease",
    "held_session_ids",
    "lease_directory_lock",
]
