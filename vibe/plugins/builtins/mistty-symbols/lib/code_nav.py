"""One client of the ``vibe-lsp`` daemon per server process (ADR 0036).

Ported from 2.x `vibe/app_server/_code_nav.py`. The policy lives here and the
daemon holds none: this module decides the argv, the env and the sandbox, and
the daemon spawns what it is told. The 2.x supervisor served an asyncio loop;
this one serves a synchronous MCP request thread, so the pool and the async
backstop are gone and the caller's own deadline does the waiting.

Locks, never two at once and never across a wait for an answer:

- the index lock belongs to the caller, and ``prepare`` runs outside it;
- ``_state_lock`` covers dict operations;
- ``_connect_lock`` covers adopt or spawn, up to 4 s, with a timeout on the
  acquire;
- each connection's send lock covers one ``sendall``, up to 1 s.

The ``vibe-lsp`` host ships as a PREBUILT binary per platform, never built on
first run: a missing binary is the ``not_built`` refusal, a clear message and
no hang. ``MISTTY_SYMBOLS_LSP_HOST`` points at a development binary instead,
for the orchestrator's live checks.
"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import CancelledError, Future
from dataclasses import dataclass
from fnmatch import fnmatchcase
import hashlib
import json
import logging
import math
import os
from pathlib import Path, PurePosixPath
import shutil
import socket
import subprocess
import sys
import threading
import time
import tomllib
from typing import Any, cast

from nav import LspRow, NavAnswer, NavKind, NavLanguage, NavReason, NavServer
from sandbox_spawn import code_nav_search_path, prepare_code_nav_spawn
from store_root import vibe_home

logger = logging.getLogger(__name__)

# Agrees with `PROTOCOL` in the 2.x harness/lsp-host/src/wire.rs.
PROTOCOL = 3

_BINARY_NAME = "vibe-lsp"
_PLUGIN_DIR = Path(__file__).resolve().parents[1]
_BUNDLED_BINARY = _PLUGIN_DIR / "_bin" / _BINARY_NAME

_DEFAULT_PYTHON_SERVER = ("pyright-langserver", "--stdio")
_DEFAULT_RUST_SERVER = ("rust-analyzer",)
_RUST_SUFFIX = ".rs"
_MANIFEST = "Cargo.toml"
_LEGACY_TOOLCHAIN_FILE = "rust-toolchain"
# rustup reads this one first when a directory holds both.
_TOOLCHAIN_FILES = (_LEGACY_TOOLCHAIN_FILE, "rust-toolchain.toml")
_MAX_TOML_BYTES = 1024 * 1024
_COPIED_ENV = ("HOME", "USER", "LANG", "TMPDIR", "CARGO_HOME", "RUSTUP_HOME")

_CONNECT_WAIT_S = 2.0
_DIAL_RETRY_S = 0.02
_SEND_TIMEOUT_S = 1.0
_MISSING_TTL_S = 60.0
# Bounds, 2.x ADR 0016. Replies hold at most 2,000 rows, far under this frame.
_MAX_REPLY_FRAME = 8 * 1024 * 1024
_MISSING_LIMIT = 64
_KNOWN_LIMIT = 64
# sun_path, terminating NUL included. Rust's bind refuses the same lengths.
_SUN_PATH_DARWIN = 104
_SUN_PATH_LINUX = 108


@dataclass(frozen=True, slots=True)
class CodeNavSettings:
    """Each server command comes from its ``user_*_server_command`` alone."""

    python_server_command: tuple[str, ...] = ()
    rust_server_command: tuple[str, ...] = ()
    index_wait_s: float = 20.0
    idle_shutdown_s: float = 600.0


@dataclass(frozen=True, slots=True)
class _Placement:
    """Where a server runs. Python's is the session root, with no target dir."""

    language: NavLanguage
    root: Path
    target_dir: Path | None = None


class _ConnectionLostError(Exception):
    """The socket died: every request on it has failed."""


class _RefusedError(Exception):
    def __init__(self, reason: NavReason) -> None:
        super().__init__(reason)
        self.reason: NavReason = reason


class _ExpiredError(Exception):
    """The budget ran out or the caller cancelled. The request is cancelled too."""


class _Connection:
    """One socket: a reader thread routes replies by id to per-request futures."""

    def __init__(self, sock: socket.socket) -> None:
        self._sock = sock
        self._sock.settimeout(_SEND_TIMEOUT_S)
        self._send_lock = threading.Lock()
        self._lock = threading.Lock()
        self._pending: dict[int, Future[dict[str, Any]]] = {}
        self._next_id = 1
        self._lost = False
        threading.Thread(target=self._read, name="code-nav-read", daemon=True).start()

    @property
    def alive(self) -> bool:
        with self._lock:
            return not self._lost

    def submit(
        self, method: str, body: Mapping[str, Any]
    ) -> tuple[int, Future[dict[str, Any]]]:
        future: Future[dict[str, Any]] = Future()
        with self._lock:
            if self._lost:
                raise _ConnectionLostError
            request_id = self._take_id()
            self._pending[request_id] = future
        self._send({"id": request_id, "method": method, **body})
        return request_id, future

    def cancel(self, target: int) -> None:
        """Best effort: a lost connection has no server to cancel."""
        with self._lock:
            if self._lost:
                return
            request_id = self._take_id()
        try:
            self._send({"id": request_id, "method": "cancel", "target": target})
        except _ConnectionLostError:
            pass

    def forget(self, request_id: int) -> None:
        with self._lock:
            self._pending.pop(request_id, None)

    def close(self) -> None:
        with self._lock:
            if self._lost:
                return
            self._lost = True
            pending = list(self._pending.values())
            self._pending.clear()
        try:
            self._sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self._sock.close()
        for future in pending:
            _settle(future, error=_ConnectionLostError())

    def _take_id(self) -> int:
        request_id = self._next_id
        self._next_id += 1
        return request_id

    def _send(self, message: Mapping[str, Any]) -> None:
        frame = json.dumps(message, separators=(",", ":")).encode() + b"\n"
        try:
            with self._send_lock:
                self._sock.sendall(frame)
        except OSError as error:
            # A timeout leaves part of a frame on the wire, so nothing sent after
            # it could be read as a request: the connection cannot be reused.
            self.close()
            raise _ConnectionLostError from error

    def _read(self) -> None:
        buffer = bytearray()
        while True:
            try:
                chunk = self._sock.recv(65536)
            except TimeoutError:
                # The send timeout applies to recv too. A quiet daemon is not gone.
                if self.alive:
                    continue
                break
            except OSError:
                break
            if not chunk:
                break
            buffer += chunk
            while (end := buffer.find(b"\n")) >= 0:
                self._route(bytes(buffer[:end]))
                del buffer[: end + 1]
            if len(buffer) > _MAX_REPLY_FRAME:
                logger.warning("vibe-lsp sent a frame over the bound; dropping it")
                break
        self.close()

    def _route(self, line: bytes) -> None:
        try:
            reply = json.loads(line)
        except ValueError:
            logger.warning("vibe-lsp sent a line that is not JSON")
            return
        request_id = reply.get("id") if isinstance(reply, dict) else None
        if not isinstance(request_id, int):
            # The daemon answers `{"id": null, ...}` to a line with no parseable id.
            logger.warning("vibe-lsp sent a reply with no request id")
            return
        with self._lock:
            future = self._pending.pop(request_id, None)
        if future is not None:
            _settle(future, result=cast("dict[str, Any]", reply))


def _settle(
    future: Future[dict[str, Any]],
    *,
    result: dict[str, Any] | None = None,
    error: BaseException | None = None,
) -> None:
    # Only the caller cancels a future, so a cancelled one here is simply dropped.
    if not future.set_running_or_notify_cancel():
        return
    if error is not None:
        future.set_exception(error)
    else:
        future.set_result(result or {})


@dataclass(slots=True)
class _Known:
    """The generation a server last heard, and the index it came from.

    The 2.x client held a weakref so a replaced index could be collected; this
    server keeps one index per root, so a strong reference is the same fact.
    """

    generation: int
    source: Any


class CodeNavSupervisor:
    """Adopt or spawn the daemon, build launch specs and run the LSP step.

    It never stops the daemon: other processes share it. ``close`` drops only
    this client's socket. Building one starts nothing.
    """

    def __init__(
        self, *, binary: Path | None = None, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._binary = binary
        self._clock = clock
        self._settings: Callable[[], CodeNavSettings] = CodeNavSettings
        self._state_lock = threading.Lock()
        self._connect_lock = threading.Lock()
        self._connection: _Connection | None = None
        self._known: OrderedDict[str, _Known] = OrderedDict()
        self._missing: OrderedDict[str, float] = OrderedDict()
        self._closed = False

    def configure(self, settings: Callable[[], CodeNavSettings]) -> None:
        """Read per call: the settings can change inside a process's life."""
        self._settings = settings

    def close(self) -> None:
        self._closed = True
        connection = self._connection
        if connection is not None:
            connection.close()

    def prepare(
        self,
        root: Path,
        source: object,
        *,
        avoid: Sequence[Path] = (),
        file: Path | None = None,
    ) -> NavServer | NavAnswer:
        place = _place(root, file)
        if isinstance(place, NavAnswer):
            return place
        spec = self._spec(root, place, avoid)
        if isinstance(spec, NavAnswer):
            return spec
        spec_hash = _hash_spec(spec)
        with self._state_lock:
            until = self._missing.get(spec_hash)
            if until is not None and self._clock() >= until:
                del self._missing[spec_hash]
                until = None
            sent = self._known.get(spec_hash)
            if sent is not None:
                self._known.move_to_end(spec_hash)
        if until is not None:
            return NavAnswer("server_missing")
        return NavServer(
            root=place.root,
            spec=spec,
            spec_hash=spec_hash,
            known_generation=None if sent is None else sent.generation,
            replaced=sent is not None and sent.source is not source,
            language=place.language,
            events_root=root,
        )

    def _spec(  # noqa: PLR0911 - one return per refusal
        self, root: Path, place: _Placement, avoid: Sequence[Path]
    ) -> dict[str, Any] | NavAnswer:
        settings = self._settings()
        rust = place.language == "rust"
        command = (
            settings.rust_server_command or _DEFAULT_RUST_SERVER
            if rust
            else settings.python_server_command or _DEFAULT_PYTHON_SERVER
        )
        wrapped = prepare_code_nav_spawn(
            command,
            root=root,
            target_dir=place.target_dir,
            dev_null=rust,
            cwd=place.root,
        )
        if place.target_dir is not None and Path(
            os.path.realpath(place.target_dir)
        ).is_relative_to(os.path.realpath(root)):
            return NavAnswer("unavailable", reason="cache_in_root")
        if wrapped is None:
            return NavAnswer("unavailable", reason="no_sandbox")
        roots = tuple(Path(os.path.realpath(path)) for path in (root, *avoid))
        search_path = _search_path_outside(root, roots)
        binary = _find_server(command[0], search_path)
        if binary is None:
            return NavAnswer("server_missing")
        # The PATH filter cannot catch an absolute command or a symlink out of PATH.
        if any(Path(os.path.realpath(binary)).is_relative_to(r) for r in roots):
            return NavAnswer("unavailable", reason="server_in_workspace")
        if place.target_dir is not None and not _made(place.target_dir):
            return NavAnswer("unavailable", reason="server_failed")
        wrapped = prepare_code_nav_spawn(
            (binary, *command[1:]),
            root=root,
            target_dir=place.target_dir,
            dev_null=rust,
            cwd=place.root,
        )
        if wrapped is None:
            return NavAnswer("unavailable", reason="no_sandbox")
        return (
            _launch_spec(wrapped, root=root, search_path=search_path)
            if place.target_dir is None
            else _rust_launch_spec(wrapped, place.root, place.target_dir, search_path)
        )

    def query(
        self,
        server: NavServer,
        *,
        kind: NavKind,
        file: Path,
        line: int,
        column: int,
        events: Any,
        source: object,
    ) -> NavAnswer:
        """Ask the server about the name at this position; ``line`` is 0-based.

        Blocking, on the caller's own thread, bounded by ``index_wait_s``: a
        slow server answers ``indexing``, never a hang.
        """
        settings = self._settings()
        deadline = time.monotonic() + settings.index_wait_s
        try:
            connection = self._connect()
            reply = self._query(
                connection,
                server,
                kind,
                file,
                line,
                column,
                events,
                source,
                math.ceil(settings.idle_shutdown_s),
                deadline,
            )
        except _RefusedError as refused:
            logger.warning("code navigation refused: %s", refused.reason)
            return NavAnswer("unavailable", reason=refused.reason)
        except _ConnectionLostError:
            return NavAnswer("unavailable", reason="daemon_failed")
        except _ExpiredError:
            return NavAnswer("indexing")
        code = _error_code(reply)
        if code is not None:
            return self._failure(code, server)
        return _answer_from(reply)

    def _query(
        self,
        connection: _Connection,
        server: NavServer,
        kind: NavKind,
        file: Path,
        line: int,
        column: int,
        events: Any,
        source: object,
        idle_shutdown_s: int,
        deadline: float,
    ) -> dict[str, Any]:
        if server.known_generation is None or events.overflowed:
            self._ensure(
                connection,
                server,
                source,
                idle_shutdown_s,
                deadline,
                events.generation,
                restart=events.overflowed,
            )
        events_root = server.events_root or server.root
        body: dict[str, Any] = {
            "language": server.language,
            "root": str(server.root),
            "spec_hash": server.spec_hash,
            "kind": kind,
            "file": str(file),
            "line": line,
            "column": column,
            # The daemon turns each path into a file URI, so it must be absolute.
            "events": [
                {"path": str(events_root / event.path), "type": event.type.value}
                for event in events.events
            ],
        }
        sent = lambda: self._mark_sent(server, events.generation, source)  # noqa: E731
        reply = self._roundtrip(connection, body, deadline, on_sent=sent)
        if _error_code(reply) == "unknown_server":
            # An idle stop, an eviction, or a daemon that came back.
            self._ensure(
                connection,
                server,
                source,
                idle_shutdown_s,
                deadline,
                events.generation,
                restart=False,
            )
            reply = self._roundtrip(connection, body, deadline, on_sent=sent)
        return reply

    def _ensure(
        self,
        connection: _Connection,
        server: NavServer,
        source: object,
        idle_shutdown_s: int,
        deadline: float,
        generation: int,
        *,
        restart: bool,
    ) -> None:
        future_id, future = connection.submit(
            "server/ensure",
            {
                "language": server.language,
                "root": str(server.root),
                "spec_hash": server.spec_hash,
                "spec": dict(server.spec),
                "restart": restart,
                "idle_shutdown_s": idle_shutdown_s,
            },
        )
        reply = _wait(connection, future_id, future, deadline)
        code = _error_code(reply)
        if code is not None:
            logger.warning("server/ensure answered %s", code)
            raise _RefusedError(_reason_of(code))
        result = reply.get("result")
        if not isinstance(result, dict) or result.get("state") == "failed":
            raise _RefusedError("server_failed")
        self._mark_sent(server, generation, source)

    def _roundtrip(
        self,
        connection: _Connection,
        body: Mapping[str, Any],
        deadline: float,
        *,
        on_sent: Callable[[], None],
    ) -> dict[str, Any]:
        # The daemon's own `timeout` arrives before the caller's deadline.
        budget_ms = int((deadline - time.monotonic() - 0.5) * 1000)
        if budget_ms <= 0:
            raise _ExpiredError
        future_id, future = connection.submit(
            "query", {**body, "timeout_ms": budget_ms}
        )
        on_sent()
        return _wait(connection, future_id, future, deadline)

    def _mark_sent(self, server: NavServer, generation: int, source: object) -> None:
        with self._state_lock:
            self._known[server.spec_hash] = _Known(generation, source)
            self._known.move_to_end(server.spec_hash)
            while len(self._known) > _KNOWN_LIMIT:
                self._known.popitem(last=False)

    def _failure(self, code: str, server: NavServer) -> NavAnswer:
        match code:
            case "timeout":
                return NavAnswer("indexing")
            case "spawn_failed":
                with self._state_lock:
                    self._missing[server.spec_hash] = self._clock() + _MISSING_TTL_S
                    self._missing.move_to_end(server.spec_hash)
                    while len(self._missing) > _MISSING_LIMIT:
                        self._missing.popitem(last=False)
                return NavAnswer("server_missing")
            case _:
                logger.warning("a code navigation query answered %s", code)
                return NavAnswer("unavailable", reason=_reason_of(code))

    def _connect(self) -> _Connection:
        current = self._connection
        if current is not None and current.alive:
            return current
        if not self._connect_lock.acquire(timeout=_CONNECT_WAIT_S):
            raise _RefusedError("daemon_failed")
        try:
            current = self._connection
            if current is not None and current.alive:
                return current
            if self._closed:
                raise _RefusedError("daemon_failed")
            connection = self._open()
            self._connection = connection
            if self._closed:
                connection.close()
            return connection
        finally:
            self._connect_lock.release()

    def _open(self) -> _Connection:
        run_dir = vibe_home() / "run"
        path = run_dir / f"{_BINARY_NAME}-{PROTOCOL}.sock"
        limit = _SUN_PATH_DARWIN if sys.platform == "darwin" else _SUN_PATH_LINUX
        if len(os.fsencode(path)) >= limit:
            raise _RefusedError("socket_path_too_long")
        sock = _dial(path)
        if sock is None:
            self._spawn_daemon(run_dir)
            deadline = time.monotonic() + _CONNECT_WAIT_S
            while sock is None and time.monotonic() < deadline:
                time.sleep(_DIAL_RETRY_S)
                sock = _dial(path)
        if sock is None:
            raise _RefusedError("daemon_failed")
        return _greet(_Connection(sock))

    def _spawn_daemon(self, run_dir: Path) -> None:
        binary = self._binary or _find_daemon()
        if binary is None or not binary.is_file():
            raise _RefusedError("not_built")
        try:
            daemon = subprocess.Popen(
                [
                    str(binary),
                    "--run-dir",
                    str(run_dir),
                    "--log-dir",
                    str(vibe_home() / "logs"),
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                # Not the caller's cwd: the daemon outlives it and must not pin it.
                cwd="/",
                # No API key sits in a long-lived process.
                env=_allowed_env(),
                start_new_session=True,
            )
        except OSError as error:
            logger.warning("could not start vibe-lsp: %s", error)
            raise _RefusedError("daemon_failed") from error
        # It outlives this call by design and exits on its own with no client.
        threading.Thread(target=daemon.wait, name="vibe-lsp-reap", daemon=True).start()


def _wait(
    connection: _Connection,
    request_id: int,
    future: Future[dict[str, Any]],
    deadline: float,
) -> dict[str, Any]:
    try:
        return future.result(timeout=max(deadline - time.monotonic(), 0.0))
    except (CancelledError, TimeoutError) as error:
        connection.cancel(request_id)
        raise _ExpiredError from error
    finally:
        connection.forget(request_id)


def _greet(connection: _Connection) -> _Connection:
    try:
        _, future = connection.submit(
            "hello", {"protocol": PROTOCOL, "client": os.getpid()}
        )
        reply = future.result(timeout=_CONNECT_WAIT_S)
    except (_ConnectionLostError, TimeoutError) as error:
        connection.close()
        raise _RefusedError("daemon_failed") from error
    result = reply.get("result")
    if not isinstance(result, dict) or result.get("protocol") != PROTOCOL:
        connection.close()
        raise _RefusedError("daemon_failed")
    return connection


def _dial(path: Path) -> socket.socket | None:
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(_SEND_TIMEOUT_S)
    try:
        sock.connect(str(path))
    except OSError:
        sock.close()
        return None
    return sock


def host_binary() -> Path | None:
    """The prebuilt host binary a daemon spawn would use, when it exists.

    The pinned prebuilt binary (MTY-1193) is never compiled here: a missing
    one is the ``not_built`` refusal, and callers answer it before any
    indexing starts.
    """
    binary = _find_daemon()
    return binary if binary is not None and binary.is_file() else None


def _find_daemon() -> Path | None:
    override = os.environ.get("MISTTY_SYMBOLS_LSP_HOST", "")
    if override:
        return Path(override)
    return _BUNDLED_BINARY if _BUNDLED_BINARY.is_file() else None


def _find_server(name: str, search_path: str) -> str | None:
    # A relative path with a slash would resolve from the caller's cwd.
    if os.sep in name and not os.path.isabs(name):
        return None
    return shutil.which(name, path=search_path)


def _search_path_outside(root: Path, roots: Sequence[Path]) -> str:
    kept = (
        entry
        for entry in code_nav_search_path(root).split(os.pathsep)
        if entry
        and not any(Path(os.path.realpath(entry)).is_relative_to(r) for r in roots)
    )
    return os.pathsep.join(kept)


def _allowed_env() -> dict[str, str]:
    return {
        name: value
        for name, value in os.environ.items()
        if name in _COPIED_ENV or name.startswith("LC_")
    }


def _place(session_root: Path, file: Path | None) -> _Placement | NavAnswer:
    if file is None or file.suffix != _RUST_SUFFIX:
        return _Placement("python", session_root)
    root = _cargo_root(file, session_root)
    if root is None:
        return NavAnswer("unavailable", reason="no_cargo_root")
    if _toolchain_refusal(root):
        return NavAnswer("unavailable", reason="toolchain_refused")
    return _Placement("rust", root, _target_dir(root))


def _cargo_root(file: Path, session_root: Path) -> Path | None:
    """The Cargo root of ``file``, found inside ``session_root`` and never above it.

    The nearest manifest, or the nearest workspace above it that lists it. No
    cargo process: this runs before any sandbox exists.
    """
    real_root = Path(os.path.realpath(session_root))
    real_file = Path(os.path.realpath(file))
    if not real_file.is_relative_to(real_root):
        return None
    ancestors = (session_root / d for d in real_file.relative_to(real_root).parents)
    holding = [d for d in ancestors if (d / _MANIFEST).is_file()]
    if not holding:
        return None
    nearest, *above = holding
    if _workspace_table(nearest) is not None:
        return nearest
    for directory in above:
        workspace = _workspace_table(directory)
        if workspace is not None:
            member = nearest.relative_to(directory)
            return directory if _lists_member(workspace, member) else nearest
    return nearest


def _workspace_table(directory: Path) -> dict[str, Any] | None:
    """An unreadable manifest is no workspace. rust-analyzer reports it itself."""
    table = _parse_toml(_read_small(directory / _MANIFEST))
    workspace = None if table is None else table.get("workspace")
    return cast("dict[str, Any]", workspace) if isinstance(workspace, dict) else None


def _lists_member(workspace: Mapping[str, Any], member: Path) -> bool:
    """``exclude`` entries are path prefixes, and ``members`` entries are globs."""
    parts = member.parts
    if any(
        parts[: len(excluded)] == excluded
        for excluded in _path_entries(workspace.get("exclude"))
    ):
        return False
    return any(
        _glob_matches(parts, pattern)
        for pattern in _path_entries(workspace.get("members"))
    )


def _path_entries(value: object) -> list[tuple[str, ...]]:
    if not isinstance(value, list):
        return []
    entries = cast("list[object]", value)
    return [PurePosixPath(e).parts for e in entries if isinstance(e, str)]


def _glob_matches(parts: tuple[str, ...], pattern: tuple[str, ...]) -> bool:
    """A set of positions, not recursion: a manifest can hold any run of ``**``."""
    positions = {0}
    for segment in pattern:
        if segment == "**":
            if positions:
                positions = set(range(min(positions), len(parts) + 1))
        else:
            positions = {
                i + 1
                for i in positions
                if i < len(parts) and fnmatchcase(parts[i], segment)
            }
    return len(parts) in positions


def _toolchain_refusal(root: Path) -> bool:
    """Whether the toolchain file rustup would pick here can name a binary.

    The walk passes the session's roots because rustup does. Only a verdict
    leaves this function, never the file's text.
    """
    start = Path(os.path.realpath(root))
    for directory in (start, *start.parents):
        for name in _TOOLCHAIN_FILES:
            path = directory / name
            if os.path.lexists(path):
                return not _toolchain_file_is_safe(path)
    return False


def _toolchain_file_is_safe(path: Path) -> bool:
    text = _read_small(path)
    if text is None:
        return False
    table = _parse_toml(text)
    if table is None:
        # Only the old name may hold a bare channel, which is not TOML.
        return (
            path.name == _LEGACY_TOOLCHAIN_FILE
            and len(text.split()) == 1
            and not _holds_separator(text)
        )
    toolchain = table.get("toolchain")
    if not isinstance(toolchain, dict):
        return False
    fields = cast("dict[str, object]", toolchain)
    channel = fields.get("channel", "")
    return (
        "path" not in fields
        and isinstance(channel, str)
        and not _holds_separator(channel)
    )


def _holds_separator(text: str) -> bool:
    return "/" in text or "\\" in text


def _read_small(path: Path) -> str | None:
    """``is_file`` first: a FIFO with this name would block the read for good."""
    try:
        if not path.is_file():
            return None
        with path.open("rb") as handle:
            data = handle.read(_MAX_TOML_BYTES + 1)
        return data.decode() if len(data) <= _MAX_TOML_BYTES else None
    except (OSError, UnicodeDecodeError):
        return None


def _parse_toml(text: str | None) -> dict[str, Any] | None:
    if text is None:
        return None
    try:
        return tomllib.loads(text)
    except (tomllib.TOMLDecodeError, RecursionError):
        return None


def _target_dir(root: Path) -> Path:
    digest = hashlib.sha256(os.fsencode(os.path.realpath(root))).hexdigest()[:16]
    return _user_cache_dir() / "mistty" / "code-nav" / digest / "target"


def _user_cache_dir() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches"
    xdg = os.environ.get("XDG_CACHE_HOME", "")
    return Path(xdg) if os.path.isabs(xdg) else Path.home() / ".cache"


def _made(directory: Path) -> bool:
    """Bubblewrap cannot bind a path that does not exist yet."""
    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        logger.warning("could not create a code navigation target dir: %s", error)
        return False
    return True


def _server_env(search_path: str) -> dict[str, Any]:
    return {**_allowed_env(), "PATH": search_path, "CARGO_NET_OFFLINE": "true"}


def _rust_launch_spec(
    argv: Sequence[str], root: Path, target_dir: Path, search_path: str
) -> dict[str, Any]:
    """Cargo runs build scripts, so its wrappers and its target are chosen here."""
    env = {
        **_server_env(search_path),
        "RUSTC_WRAPPER": "",
        "RUSTC_WORKSPACE_WRAPPER": "",
    }
    cargo: dict[str, Any] = {
        "targetDir": str(target_dir),
        "extraEnv": {"CARGO_NET_OFFLINE": "true", "DOCS_RS": "1"},
    }
    init_options: dict[str, Any] = {"cargo": cargo, "checkOnSave": False}
    return {
        "argv": list(argv),
        "env": env,
        "cwd": str(root),
        "init_options": init_options,
        "settings": {},
    }


def _launch_spec(
    argv: Sequence[str], *, root: Path, search_path: str
) -> dict[str, Any]:
    python: dict[str, Any] = {}
    interpreter = root / ".venv" / "bin" / "python"
    if interpreter.exists():
        python["pythonPath"] = str(interpreter)
    env = _server_env(search_path)
    settings: dict[str, Any] = {"python": python, "python.analysis": {}, "pyright": {}}
    return {
        "argv": list(argv),
        "env": env,
        "cwd": str(root),
        "init_options": None,
        "settings": settings,
    }


def _hash_spec(spec: Mapping[str, Any]) -> str:
    canonical = json.dumps(spec, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def _error_code(reply: Mapping[str, Any]) -> str | None:
    error = reply.get("error")
    if error is None:
        return None
    code = error.get("code") if isinstance(error, dict) else None
    return code if isinstance(code, str) else "server_error"


def _reason_of(code: str) -> NavReason:
    return "queue_full" if code in {"queue_full", "evicted_busy"} else "server_failed"


def _answer_from(reply: Mapping[str, Any]) -> NavAnswer:
    result = reply.get("result")
    if not isinstance(result, dict):
        logger.warning("vibe-lsp sent a query reply with no rows")
        return NavAnswer("unavailable", reason="server_failed")
    if result.get("fetch_needed"):
        return NavAnswer("needs_fetch")
    health = result.get("health", "ok")
    if health == "error":
        return NavAnswer("unavailable", reason="workspace_failed")
    rows: list[LspRow] = []
    for raw in result.get("rows") or []:
        row = LspRow.from_dict(raw)
        if row is None:
            logger.warning("skipped a malformed code navigation row")
            continue
        rows.append(row)
    return NavAnswer(
        "ok",
        rows=tuple(rows),
        truncated=bool(result.get("truncated")),
        partial=health == "warning",
    )
