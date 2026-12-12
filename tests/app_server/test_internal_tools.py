"""``internal_tools/read``: the /tools hub's server modules (MTY-1253).

Covers params validation, the session-required failure, the off-loop read,
the module built from a pinned fixture store, the missing-store and
damaged-line cases, and the contract test that writes through the
mistty-memory plugin's own ``Store`` and reads back through the mirror.
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys
import threading
from typing import Any, cast

import pytest

from tests.stubs.process_services import fake_process_services
from vibe.app_server._dispatch import RequestFailure
from vibe.app_server._host import HostRequestHandler
from vibe.app_server._internal_tools_controller import InternalToolsController
from vibe.app_server._internal_tools_memory import (
    main_checkout,
    memory_module,
    read_store,
    repo_hash,
    store_path,
)
from vibe.app_server.protocol import InternalToolsReadResponse, ProtocolErrorCode
from vibe.core.config.harness_files import HarnessFilesManager
import vibe.plugins.builtins as builtins_pkg

_SESSION_ID = "session-1"

# Scenario-pinned shallow paths, like the e2e fixtures: no home or checkout
# path lands in the fixture stores' content. One root per xdist worker, so
# parallel workers never share a fixture store.
_WORKER = os.environ.get("PYTEST_XDIST_WORKER", "main")
_FIXTURES = Path(f"/tmp/vibe_e2e_fixtures/internal_tools_{_WORKER}")
_REPO = _FIXTURES / "repo"
_VIBE_HOME = _FIXTURES / "vibe_home"

_MEMORY_STORE_PY = (
    Path(builtins_pkg.__file__).parent / "mistty-memory" / "lib" / "memory_store.py"
)

_NOTHING_YET = "Nothing stored yet. Stored records appear here as they are added."


def _handler() -> HostRequestHandler:
    return HostRequestHandler(
        HarnessFilesManager(sources=("user",)),
        builtin_plugin_roots=[],
        org_config=fake_process_services().org_config,
        worktrees=fake_process_services().worktrees,
        experiments=fake_process_services().experiments,
        model_catalog=fake_process_services().model_catalog,
        session_configs=fake_process_services().session_configs,
    )


@pytest.fixture
def fixture_store(monkeypatch: pytest.MonkeyPatch) -> Path:
    """A pinned vibe home and a pinned repo checkout with a ``.git`` dir."""
    shutil.rmtree(_FIXTURES, ignore_errors=True)
    (_REPO / ".git").mkdir(parents=True)
    _VIBE_HOME.mkdir(parents=True)
    monkeypatch.setenv("VIBE_HOME", str(_VIBE_HOME))
    monkeypatch.chdir(_REPO)
    return _FIXTURES


def _record(
    content_hash: str,
    *,
    type_: str,
    scope: str,
    subject: str,
    statement: str,
    status: str = "current",
) -> dict[str, Any]:
    return {
        "key": f"{type_}/{scope}/{subject}",
        "type": type_,
        "scope": scope,
        "subject": subject,
        "statement": statement,
        "status": status,
        "content_hash": content_hash,
        "seen_count": 1,
        "last_seen": "2026-02-03",
    }


def _write_store(scope: str, lines: list[str]) -> Path:
    path = store_path(scope, _REPO, _VIBE_HOME)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _json_line(record: dict[str, Any]) -> str:
    return json.dumps(record)


async def _read_host() -> InternalToolsReadResponse:
    result = await _handler().dispatch(
        "internal_tools/read", {"sessionId": _SESSION_ID}, session_id=_SESSION_ID
    )
    return cast(InternalToolsReadResponse, result.response)


@pytest.mark.asyncio
async def test_params_require_a_camel_case_session_id() -> None:
    controller = InternalToolsController()
    for bad in ({}, {"sessionId": 7}, {"sessionId": _SESSION_ID, "extra": 1}):
        with pytest.raises(RequestFailure) as caught:
            await controller.dispatch(
                "internal_tools/read", bad, attached_session_id=_SESSION_ID
            )
        assert caught.value.code is ProtocolErrorCode.INVALID_PARAMS


@pytest.mark.asyncio
async def test_unknown_method_in_the_family_is_not_found() -> None:
    controller = InternalToolsController()
    with pytest.raises(RequestFailure) as caught:
        await controller.dispatch(
            "internal_tools/other",
            {"sessionId": _SESSION_ID},
            attached_session_id=_SESSION_ID,
        )
    assert caught.value.code is ProtocolErrorCode.METHOD_NOT_FOUND


@pytest.mark.asyncio
async def test_the_read_requires_the_attached_session(fixture_store: Path) -> None:
    kwargs_options: list[dict[str, Any]] = [{"session_id": _SESSION_ID}, {}]
    for kwargs in kwargs_options:
        with pytest.raises(RequestFailure, match="Session not found") as caught:
            await _handler().dispatch(
                "internal_tools/read", {"sessionId": "someone-else"}, **kwargs
            )
        assert caught.value.code is ProtocolErrorCode.NOT_FOUND


@pytest.mark.asyncio
async def test_the_file_read_runs_off_the_event_loop() -> None:
    seen: dict[str, threading.Thread] = {}

    def fake_read(vibe_home: Path, cwd: Path) -> InternalToolsReadResponse:
        seen["thread"] = threading.current_thread()
        return InternalToolsReadResponse(modules=[])

    controller = InternalToolsController(read_modules=fake_read)
    response = await controller.dispatch(
        "internal_tools/read",
        {"sessionId": _SESSION_ID},
        attached_session_id=_SESSION_ID,
    )
    assert isinstance(response, InternalToolsReadResponse)
    assert seen["thread"] is not threading.main_thread()


@pytest.mark.asyncio
async def test_module_built_from_a_fixture_store(fixture_store: Path) -> None:
    _write_store(
        "repo",
        [
            _json_line(
                _record(
                    "a" * 16,
                    type_="rule",
                    scope="repo",
                    subject="tests",
                    statement="Always run the test suite before committing",
                )
            ),
            _json_line(
                _record(
                    "b" * 16,
                    type_="rule",
                    scope="repo",
                    subject="protected-branches",
                    statement="Never force push to a protected branch",
                )
            ),
            _json_line(
                _record(
                    "c" * 16,
                    type_="decision",
                    scope="repo",
                    subject="stack",
                    statement="Stack branches over long lived ones",
                    status="contested",
                )
            ),
            _json_line(
                _record(
                    "d" * 16,
                    type_="rule",
                    scope="repo",
                    subject="legacy",
                    statement="Old wording",
                    status="superseded",
                )
            ),
            _json_line(
                _record(
                    "d" * 16,
                    type_="rule",
                    scope="repo",
                    subject="legacy",
                    statement="Run the suite before committing",
                )
            ),
            "{not json",
        ],
    )
    _write_store(
        "global",
        [
            _json_line(
                _record(
                    "e" * 16,
                    type_="preference",
                    scope="global",
                    subject="short-replies",
                    statement="Keep replies short",
                )
            )
        ],
    )

    response = await _read_host()

    assert len(response.modules) == 1
    module = response.modules[0]
    assert module.id == "memory"
    assert module.title == "Memory"
    assert module.summary == "Rules current 3, live records 5, damaged lines skipped 1"
    assert module.body.splitlines() == [
        "Repo store: 6 lines, 4 records after the fold, 3 current, 4 live",
        "Global store: 1 lines, 1 records after the fold, 1 current, 1 live",
        "Damaged lines skipped: 1",
        "",
        "Current rules (3):",
        "- Always run the test suite before committing",
        "- Never force push to a protected branch",
        "- Run the suite before committing",
    ]


@pytest.mark.asyncio
async def test_missing_store_still_returns_the_module(fixture_store: Path) -> None:
    response = await _read_host()

    assert len(response.modules) == 1
    module = response.modules[0]
    assert module.summary == _NOTHING_YET
    assert module.body == _NOTHING_YET


@pytest.mark.asyncio
async def test_damaged_line_only_is_counted_not_fatal(fixture_store: Path) -> None:
    _write_store("repo", ["{not json"])

    response = await _read_host()

    module = response.modules[0]
    assert module.summary == "Rules current 0, live records 0, damaged lines skipped 1"
    assert "Damaged lines skipped: 1" in module.body
    assert _NOTHING_YET not in module.body


def _load_plugin_store() -> Any:
    """The plugin's own ``memory_store.py``, loaded read-only by path."""
    spec = importlib.util.spec_from_file_location(
        "mistty_memory_store_contract", _MEMORY_STORE_PY
    )
    assert spec is not None and spec.loader is not None
    saved_bytecode = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
        return module
    finally:
        sys.modules.pop(spec.name, None)
        sys.dont_write_bytecode = saved_bytecode


def test_contract_the_mirror_reads_what_the_plugin_writes(fixture_store: Path) -> None:
    plugin = _load_plugin_store()
    repo_records = [
        plugin.make_record(
            type_="rule",
            scope="repo",
            subject="tests",
            statement="Always run the test suite before committing",
            at="2026-02-03",
        ),
        plugin.make_record(
            type_="rule",
            scope="repo",
            subject="protected-branches",
            statement="Never force push to a protected branch",
            at="2026-02-03",
        ),
    ]
    global_record = plugin.make_record(
        type_="preference",
        scope="global",
        subject="short-replies",
        statement="Keep replies short",
        at="2026-02-03",
    )
    plugin.Store.for_scope("repo", _REPO).put(repo_records[0])
    plugin.Store.for_scope("repo", _REPO).put(repo_records[1])
    plugin.Store.for_scope("global", _REPO).put(global_record)
    repo_file = plugin.Store.for_scope("repo", _REPO).path
    with open(repo_file, "a", encoding="utf-8") as handle:
        handle.write("{not json\n")

    # The path derivation matches the plugin's, both scopes.
    assert store_path("repo", _REPO, _VIBE_HOME) == repo_file
    assert store_path("global", _REPO, _VIBE_HOME) == (
        plugin.Store.for_scope("global", _REPO).path
    )
    # The record list read matches the plugin's fold, and the damaged line counts.
    mirror = read_store(repo_file)
    plugin_records = plugin.Store.for_scope("repo", _REPO).records()
    assert sorted(r["content_hash"] for r in mirror.records) == sorted(
        r["content_hash"] for r in plugin_records
    )
    assert mirror.records == plugin_records
    assert mirror.damaged == 1
    assert read_store(store_path("global", _REPO, _VIBE_HOME)).records == (
        plugin.Store.for_scope("global", _REPO).records()
    )
    # The module's numbers come from the records the plugin wrote.
    module = memory_module(_VIBE_HOME, _REPO)
    assert module.summary == "Rules current 2, live records 3, damaged lines skipped 1"
    assert module.body.splitlines()[0].startswith("Repo store: 3 lines, 2 records")


def test_contract_worktree_hash_matches_the_plugin(fixture_store: Path) -> None:
    plugin = _load_plugin_store()
    main = _FIXTURES / "main"
    gitdir = main / ".git" / "worktrees" / "wt"
    gitdir.mkdir(parents=True)
    worktree = _FIXTURES / "wt"
    worktree.mkdir()
    (worktree / ".git").write_text(f"gitdir: {gitdir}\n", encoding="utf-8")

    assert main_checkout(worktree) == plugin.main_checkout(worktree) == main.resolve()
    assert repo_hash(worktree) == plugin.repo_hash(worktree)
