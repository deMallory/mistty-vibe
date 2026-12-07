"""The async storage_root read behind the session-scoped feeds.

The Unified adapter's ``storage_root`` is an async method; the helpers that
read a session's stored metadata must await it, not treat the bound method as
a path (fix-session-storage-root).
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from vibe.app_server._host import HostRequestHandler
from vibe.app_server._process_services import ProcessServices
from vibe.app_server._session_backend_port import SessionBackend, SessionBackendHost
from vibe.app_server._session_hosts import NO_SESSION_HOSTS
from vibe.app_server._unified_scheduled_loops import unified_session_dir
from vibe.app_server.server import AppServer
from vibe.app_server.transport import memory_transport_pair
from vibe.core.config.harness_files import HarnessFilesManager
from vibe.core.session.session_index import METADATA_FILENAME

SESSION_ID = "11111111-2222-3333-4444-555555555555"


class _StorageRootHost:
    """A host whose storage_root is an async method, like the Unified adapter."""

    def __init__(self, root: Path) -> None:
        self._root = root

    async def storage_root(self) -> Path:
        return self._root


def _write_metadata(storage_root: Path, session_id: str, cwd: Path) -> None:
    session_dir = unified_session_dir(str(storage_root), session_id)
    session_dir.mkdir(parents=True, exist_ok=True)
    (session_dir / METADATA_FILENAME).write_text(
        json.dumps({
            "session_id": session_id,
            "start_time": "2026-01-01T00:00:00+00:00",
            "end_time": None,
            "git_commit": None,
            "git_branch": None,
            "environment": {"working_directory": str(cwd)},
            "username": "tester",
            "title": "Storage root probe",
        }),
        encoding="utf-8",
    )


def _server(process_services: ProcessServices, host: Any) -> AppServer:
    _client_transport, server_transport = memory_transport_pair()
    server = AppServer(
        server_transport,
        session_backend_host_factory=lambda _: cast(SessionBackendHost, host),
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
    return server


@pytest.mark.asyncio
async def test_the_session_project_and_title_read_the_async_storage_root(
    process_services: ProcessServices, tmp_path: Path
) -> None:
    cwd = tmp_path / "checkout"
    cwd.mkdir()
    store = tmp_path / "store"
    _write_metadata(store, SESSION_ID, cwd)
    server = _server(process_services, _StorageRootHost(store))
    assert await server._session_project(SESSION_ID) == cwd
    assert await server._session_title(SESSION_ID) == "Storage root probe"


@pytest.mark.asyncio
async def test_a_host_without_storage_root_reads_none_and_empty(
    process_services: ProcessServices, tmp_path: Path
) -> None:
    server = _server(process_services, object())
    assert await server._session_project(SESSION_ID) is None
    assert await server._session_title(SESSION_ID) == ""


@pytest.mark.asyncio
async def test_the_git_status_watch_gets_the_sessions_working_directory(
    process_services: ProcessServices, tmp_path: Path
) -> None:
    cwd = tmp_path / "checkout"
    cwd.mkdir()
    store = tmp_path / "store"
    _write_metadata(store, SESSION_ID, cwd)
    server = _server(process_services, _StorageRootHost(store))
    server._root = cast(SessionBackend, SimpleNamespace(session_id=SESSION_ID))
    watched: list[tuple[str, str | None]] = []
    server._git_status.watch = lambda session_id, project: watched.append(  # type: ignore[method-assign]
        (session_id, project)
    )
    await server._subscribe("workspace/git/status/watch", {"sessionId": SESSION_ID})
    assert watched == [(SESSION_ID, str(cwd))]
