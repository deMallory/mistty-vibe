"""The decision log feed over the mistty-decisions plugin store (MTY-1255)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from typing import Any, cast

import pytest

import vibe.app_server._decisions_feed as feed
from vibe.app_server._decisions_feed import DecisionsFeed
from vibe.app_server._dispatch import RequestFailure
from vibe.app_server._host import HostRequestHandler
from vibe.app_server._model import validate_wire
from vibe.app_server._process_services import ProcessServices
from vibe.app_server._session_backend_port import SessionBackend, SessionBackendHost
from vibe.app_server._session_hosts import NO_SESSION_HOSTS
from vibe.app_server.protocol import (
    EXPERIMENTAL_SERVER_METHODS,
    SERVER_METHODS,
    DecisionsUpdatedParams,
    DecisionsWatchParams,
    ProtocolErrorCode,
)
from vibe.app_server.server import AppServer
from vibe.app_server.transport import memory_transport_pair
from vibe.core.config.harness_files import HarnessFilesManager

SESSION_ID = "11111111-2222-3333-4444-555555555555"
OTHER_SESSION_ID = "66666666-7777-8888-9999-000000000000"
DECISIONS_PLUGIN = (
    Path(__file__).resolve().parents[2]
    / "vibe"
    / "plugins"
    / "builtins"
    / "mistty-decisions"
    / "lib"
    / "decision_store.py"
)


def _line(
    line_id: str,
    *,
    verdict: str = feed.OPEN,
    kind: str = "direction",
    summary: str = "Ship it",
    session_id: str = SESSION_ID,
    evidence: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "id": line_id,
        "session_id": session_id,
        "kind": kind,
        "summary": summary,
        "created_at": "2026-01-01T00:00:00+00:00",
        "evidence": evidence if evidence is not None else ["log line"],
        "rejected": "",
        "undo": "",
        "author": "model",
        "verdict": verdict,
        "verdict_note": "",
        "verdict_at": "",
        "undo_state": "none",
    }


def _write_store(home: Path, root_id: str, lines: list[dict[str, Any]]) -> Path:
    path = feed.decisions_root(home) / root_id / feed.STORE_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"next_id": len(lines) + 1, "lines": lines}), encoding="utf-8"
    )
    return path


def _write_roots(home: Path, roots: dict[str, str]) -> None:
    root = feed.decisions_root(home)
    root.mkdir(parents=True, exist_ok=True)
    (root / feed.ROOTS_NAME).write_text(json.dumps(roots), encoding="utf-8")


class _Pushes:
    def __init__(self) -> None:
        self.sent: list[tuple[str, Any]] = []

    async def send(self, method: str, params: Any) -> None:
        self.sent.append((method, params))

    def decisions(self) -> list[DecisionsUpdatedParams]:
        return [
            params for method, params in self.sent if method == feed.DECISIONS_UPDATED
        ]

    async def next_decisions(self, count: int = 1, timeout: float = 5.0) -> list[Any]:
        baseline = len(self.decisions())
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while len(self.decisions()) - baseline < count:
            if loop.time() > deadline:
                pytest.fail(
                    f"only {len(self.decisions()) - baseline} of {count}"
                    " new pushes arrived"
                )
            await asyncio.sleep(0.02)
        return self.decisions()[baseline : baseline + count]

    async def stays_at(self, count: int, wait: float = 1.0) -> None:
        await asyncio.sleep(wait)
        assert len(self.decisions()) == count


def _feed(pushes: _Pushes, home: Path) -> DecisionsFeed:
    return DecisionsFeed(pushes.send, home=lambda: home)


def test_protocol_declares_the_watch() -> None:
    assert "session/decisions/watch" in SERVER_METHODS
    assert "session/decisions/watch" in EXPERIMENTAL_SERVER_METHODS
    params = validate_wire(DecisionsWatchParams, {"sessionId": SESSION_ID})
    assert params.session_id == SESSION_ID
    validate_wire(DecisionsWatchParams, {})
    validate_wire(DecisionsUpdatedParams, {})


def test_unsafe_ids_never_reach_the_filesystem(tmp_path: Path) -> None:
    for bad in ("", ".", "..", "a/b", "a\\b", "../x", "x/..", "..\\x"):
        assert feed.safe_store_id(bad) is None, bad
        assert feed.store_path_for(tmp_path, bad) is None, bad
    assert feed.safe_store_id("abc-123_xyz.9") == "abc-123_xyz.9"
    path = feed.store_path_for(tmp_path, SESSION_ID)
    assert path is not None
    assert path.parent.parent == feed.decisions_root(tmp_path)
    assert path.name == feed.STORE_NAME

    # A roots.json entry pointing outside the root is refused too.
    _write_roots(tmp_path, {SESSION_ID: "../evil"})
    assert feed.store_path_for(tmp_path, SESSION_ID) is None
    _write_roots(tmp_path, {SESSION_ID: "root id/with sep"})
    assert feed.store_path_for(tmp_path, SESSION_ID) is None


@pytest.mark.asyncio
async def test_first_push_reports_an_empty_log_without_a_store(tmp_path: Path) -> None:
    pushes = _Pushes()
    decisions = _feed(pushes, tmp_path)
    task = asyncio.create_task(decisions.watch(SESSION_ID))
    try:
        [first] = await pushes.next_decisions(1)
        assert (first.session_id, first.open, first.lines) == (SESSION_ID, 0, [])
    finally:
        task.cancel()
        decisions.stop()


@pytest.mark.asyncio
async def test_the_store_pushes_once_then_only_on_change(tmp_path: Path) -> None:
    _write_store(tmp_path, SESSION_ID, [_line("D-1")])
    pushes = _Pushes()
    decisions = _feed(pushes, tmp_path)
    task = asyncio.create_task(decisions.watch(SESSION_ID))
    try:
        [first] = await pushes.next_decisions(1)
        assert first.open == 1
        (line,) = first.lines
        assert (
            line.id,
            line.kind,
            line.verdict,
            line.hits,
            line.author,
            line.evidence,
        ) == ("D-1", "direction", "open", 1, "model", ["log line"])
        await asyncio.sleep(0.5)  # let the file watcher arm

        _write_store(tmp_path, SESSION_ID, [_line("D-1")])  # same content
        await pushes.stays_at(1)

        _write_store(
            tmp_path, SESSION_ID, [_line("D-1"), _line("D-2", verdict=feed.RATIFIED)]
        )
        [second] = await pushes.next_decisions(1)
        assert second.open == 1
        assert [line.id for line in second.lines] == ["D-1", "D-2"]
    finally:
        task.cancel()
        decisions.stop()


@pytest.mark.asyncio
async def test_an_unrelated_write_under_the_home_does_not_wake_the_feed(
    tmp_path: Path,
) -> None:
    # No store yet: the decisions dir is missing, so the watch sits on the
    # home non-recursively.
    pushes = _Pushes()
    decisions = _feed(pushes, tmp_path)
    task = asyncio.create_task(decisions.watch(SESSION_ID))
    try:
        [first] = await pushes.next_decisions(1)
        assert (first.open, first.lines) == (0, [])
        await asyncio.sleep(0.5)  # let the file watcher arm
        (tmp_path / "unrelated.txt").write_text("noise", encoding="utf-8")
        (tmp_path / "other").mkdir()
        await pushes.stays_at(1)
        # The decisions folder created after the watch starts is picked up
        # with its first write.
        _write_store(tmp_path, SESSION_ID, [_line("D-1")])
        [second] = await pushes.next_decisions(1)
        assert [line.id for line in second.lines] == ["D-1"]
    finally:
        task.cancel()
        decisions.stop()


@pytest.mark.asyncio
async def test_a_target_created_two_levels_down_is_picked_up(tmp_path: Path) -> None:
    # Only the middle folder appears first, so the watch must descend one
    # level before the decisions dir can be seen.
    pushes = _Pushes()
    decisions = _feed(pushes, tmp_path)
    task = asyncio.create_task(decisions.watch(SESSION_ID))
    try:
        await pushes.next_decisions(1)
        await asyncio.sleep(0.5)  # let the file watcher arm
        (tmp_path / "mistty-hub").mkdir()
        await asyncio.sleep(2.0)  # let the watch descend onto the middle folder
        _write_store(tmp_path, SESSION_ID, [_line("D-1")])
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 5.0
        while not any(
            [line.id for line in push.lines] == ["D-1"] for push in pushes.decisions()
        ):
            if loop.time() > deadline:
                pytest.fail("the late-created store was never pushed")
            await asyncio.sleep(0.02)
    finally:
        task.cancel()
        decisions.stop()


@pytest.mark.asyncio
async def test_a_roots_remap_is_followed(tmp_path: Path) -> None:
    _write_roots(tmp_path, {"child-session": SESSION_ID})
    _write_store(tmp_path, SESSION_ID, [_line("D-1")])
    pushes = _Pushes()
    decisions = _feed(pushes, tmp_path)
    task = asyncio.create_task(decisions.watch("child-session"))
    try:
        [first] = await pushes.next_decisions(1)
        assert [line.id for line in first.lines] == ["D-1"]
        await asyncio.sleep(0.5)  # let the file watcher arm
        _write_roots(tmp_path, {"child-session": OTHER_SESSION_ID})
        _write_store(tmp_path, OTHER_SESSION_ID, [_line("D-2")])
        # The remap and the store write can arrive as separate batches; wait
        # for the push that carries the remapped store's line.
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 5.0
        while not any(
            [line.id for line in push.lines] == ["D-2"] for push in pushes.decisions()
        ):
            if loop.time() > deadline:
                pytest.fail("the remapped store was never pushed")
            await asyncio.sleep(0.02)
    finally:
        task.cancel()
        decisions.stop()


@pytest.mark.asyncio
async def test_refresh_catches_a_change_the_watcher_missed(tmp_path: Path) -> None:
    _write_store(tmp_path, SESSION_ID, [_line("D-1")])
    pushes = _Pushes()
    decisions = _feed(pushes, tmp_path)
    task = asyncio.create_task(decisions.watch(SESSION_ID))
    try:
        await pushes.next_decisions(1)
        _write_store(
            tmp_path, SESSION_ID, [_line("D-1"), _line("D-2", kind="irreversible")]
        )
        await decisions.refresh()
        # refresh() pushes synchronously, so assert on the total count.
        assert len(pushes.decisions()) == 2
        second = pushes.decisions()[-1]
        assert second.open == 2
        assert [line.kind for line in second.lines] == ["direction", "irreversible"]
    finally:
        task.cancel()
        decisions.stop()


@pytest.mark.asyncio
async def test_a_child_session_reads_its_root_store(tmp_path: Path) -> None:
    _write_roots(tmp_path, {"child-session": SESSION_ID})
    _write_store(tmp_path, SESSION_ID, [_line("D-9")])
    pushes = _Pushes()
    decisions = _feed(pushes, tmp_path)
    task = asyncio.create_task(decisions.watch("child-session"))
    try:
        [first] = await pushes.next_decisions(1)
        assert first.session_id == "child-session"
        assert [line.id for line in first.lines] == ["D-9"]
    finally:
        task.cancel()
        decisions.stop()


@pytest.mark.asyncio
async def test_view_and_field_bounds(tmp_path: Path) -> None:
    lines = [_line(f"D-{index:03d}") for index in range(60)]
    lines += [_line(f"S-{index:03d}", verdict=feed.REVERSED) for index in range(30)]
    lines.append(_line("BAD-1", kind="not-a-kind"))
    lines.append(_line("BAD-2", verdict="not-a-verdict"))
    lines.append(
        _line("LONG", verdict=feed.RATIFIED, summary="x" * 300, evidence=["e"] * 5)
    )
    _write_store(tmp_path, SESSION_ID, lines)
    pushes = _Pushes()
    decisions = _feed(pushes, tmp_path)
    task = asyncio.create_task(decisions.watch(SESSION_ID))
    try:
        [first] = await pushes.next_decisions(1)
        # The exact open count over the whole store; the view caps the lines.
        assert first.open == 60
        assert len(first.lines) == feed.VIEW_OPEN_MAX + feed.VIEW_SETTLED_MAX
        assert first.lines[0].id == "D-010"  # newest 50 open, oldest dropped
        assert first.lines[-1].id == "LONG"  # newest settled last
        long_line = first.lines[-1]
        assert len(long_line.summary) == feed.SUMMARY_MAX
        assert long_line.evidence == ["e", "e", "e"]
    finally:
        task.cancel()
        decisions.stop()


def test_the_store_is_capped_at_max_lines(tmp_path: Path) -> None:
    lines = [_line(f"D-{index:04d}") for index in range(feed.MAX_LINES + 50)]
    _write_store(tmp_path, SESSION_ID, lines)
    path = feed.store_path_for(tmp_path, SESSION_ID)
    assert path is not None
    open_count, view = feed.read_view(path)
    assert open_count == feed.MAX_LINES
    assert len(view) == feed.VIEW_OPEN_MAX


def test_a_damaged_store_reads_empty(tmp_path: Path) -> None:
    path = _write_store(tmp_path, SESSION_ID, [_line("D-1")])
    path.write_text("{not json", encoding="utf-8")
    store = feed.store_path_for(tmp_path, SESSION_ID)
    assert store is not None
    assert feed.read_view(store) == (0, [])
    assert feed.read_view(None) == (0, [])


def _load_decisions_plugin() -> Any:
    """The vendored mistty-decisions store, loaded read-only for the drift
    test; its _shared dir is on ``sys.path`` only while it loads.
    """
    spec = importlib.util.spec_from_file_location(
        "mistty_decisions_drift_test", DECISIONS_PLUGIN
    )
    assert spec is not None and spec.loader is not None
    saved_path = sys.path.copy()
    saved_bytecode = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(DECISIONS_PLUGIN.parent.parent / "_shared"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
        return module
    finally:
        sys.modules.pop(spec.name, None)
        sys.path[:] = saved_path
        sys.dont_write_bytecode = saved_bytecode


def test_plugin_store_bounds_and_vocabulary_have_not_drifted() -> None:
    plugin = _load_decisions_plugin()
    assert feed.MAX_LINES == plugin.MAX_LINES
    assert feed.VIEW_OPEN_MAX == plugin.VIEW_OPEN_MAX
    assert feed.VIEW_SETTLED_MAX == plugin.VIEW_SETTLED_MAX
    assert feed.KINDS == tuple(plugin.KINDS)
    assert feed.VERDICTS == (plugin.OPEN, plugin.RATIFIED, plugin.REVERSED)
    assert feed.STORE_NAME == plugin.STORE_NAME
    assert feed.ROOTS_NAME == plugin.ROOTS_NAME


def _attached_server(
    process_services: ProcessServices,
) -> tuple[AppServer, AsyncIterator[dict[str, Any]]]:
    client_transport, server_transport = memory_transport_pair()
    server = AppServer(
        server_transport,
        session_backend_host_factory=lambda _: cast(SessionBackendHost, object()),
        host_handler=HostRequestHandler(
            HarnessFilesManager(sources=("user", "project")),
            org_config=process_services.org_config,
            worktrees=process_services.worktrees,
            experiments=process_services.experiments,
            model_catalog=process_services.model_catalog,
            session_configs=process_services.session_configs,
        ),
        oidc_tenants=process_services.oidc_tenants,
        platform_credential_lenders=process_services.platform_credential_lenders,
        session_hosts=NO_SESSION_HOSTS,
    )
    server._connection_attached = True
    return server, client_transport.messages()


@pytest.mark.asyncio
async def test_watch_answers_not_found_for_a_session_the_connection_does_not_own(
    process_services: ProcessServices,
) -> None:
    server, _messages = _attached_server(process_services)
    with pytest.raises(RequestFailure) as caught:
        await server._subscribe("session/decisions/watch", {"sessionId": SESSION_ID})
    assert caught.value.code == ProtocolErrorCode.NOT_FOUND

    server._root = cast(SessionBackend, SimpleNamespace(session_id=SESSION_ID))
    with pytest.raises(RequestFailure) as caught:
        await server._subscribe(
            "session/decisions/watch", {"sessionId": OTHER_SESSION_ID}
        )
    assert caught.value.code == ProtocolErrorCode.NOT_FOUND


@pytest.mark.asyncio
async def test_watch_starts_a_task_the_close_path_cancels(
    process_services: ProcessServices, tmp_path: Path
) -> None:
    server, _messages = _attached_server(process_services)
    pushes = _Pushes()
    server._decisions = _feed(pushes, tmp_path)
    server._root = cast(SessionBackend, SimpleNamespace(session_id=SESSION_ID))

    result = await server._subscribe(
        "session/decisions/watch", {"sessionId": SESSION_ID}
    )
    assert result.after_response is not None
    result.after_response()
    task = server._decisions_watch_task
    assert task is not None
    [first] = await pushes.next_decisions(1)
    assert first.session_id == SESSION_ID

    await server._stop_request_tasks(None)
    assert task.cancelled()
    assert server._decisions_watch_task is None
