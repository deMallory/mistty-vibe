from __future__ import annotations

from collections.abc import AsyncIterable, AsyncIterator
import errno
import ipaddress
import json
import os
from pathlib import Path
import shutil
import socket

import httpcore2
import pytest
import pytest_asyncio

from tests.stubs import process_services as stub_process_services
from tests.stubs.background_worker import FakeBackgroundWorker
from tests.stubs.mistral_responses import mistral_completion, mistral_sse_payload
from tests.stubs.process_services import (
    FakeModelCatalogServer,
    FakeOrgConfigServer,
    fake_process_services,
)
from vibe.app_server import _left_turns, _process_services, _target_tail_reads
from vibe.app_server._process_services import ProcessServices


@pytest.fixture(autouse=True)
def _direct_path_tests_turn_the_session_api_off(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Turn the Session API switch off for the tests written for the direct path."""
    if request.path.name == "test_unified_harness_backend_direct.py":
        monkeypatch.setenv("VIBE_EXPERIMENTAL_LOCAL_RUNTIME_SESSION_API", "false")


@pytest.fixture(scope="session")
def _upstream_packaged_builtin_root(
    tmp_path_factory: pytest.TempPathFactory,
) -> list[Path]:
    """A builtin root holding only upstream's own ``vibe`` plugin.

    The packaged builtins directory in this tree also carries the fork's
    ``mistty-*`` plugins. Sessions these tests open must keep the packaged
    set upstream ships, so the root is rebuilt with just the ``vibe`` folder.
    """
    import vibe.plugins.builtins as builtins_pkg

    builtins_dir = Path(builtins_pkg.__file__).parent
    root = tmp_path_factory.mktemp("packaged-builtins") / "builtins"
    root.mkdir()
    shutil.copytree(builtins_dir / "vibe", root / "vibe")
    return [root]


@pytest.fixture(autouse=True)
def _no_fork_bundled_plugins(
    monkeypatch: pytest.MonkeyPatch, _upstream_packaged_builtin_root: list[Path]
) -> None:
    """Point packaged builtin discovery at the upstream-only root.

    ``_runtime`` and ``_host`` import ``packaged_builtin_plugin_roots`` inside
    function bodies, so patching the attribute on ``vibe.app_server._plugins``
    reaches both call sites. Tests that need another packaged plugin pass it
    through ``additional_builtin_plugin_roots`` as before.
    """
    from vibe.app_server import _plugins

    monkeypatch.setattr(
        _plugins,
        "packaged_builtin_plugin_roots",
        lambda: _upstream_packaged_builtin_root,
    )


@pytest.fixture(autouse=True)
def _left_turns_listing_without_grace(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests' channels rarely list first: their left turns resume at once."""
    monkeypatch.setattr(_left_turns, "LISTING_GRACE_S", 0.0)
    monkeypatch.setattr(_left_turns, "STARTUP_GRACE_S", 0.0)
    monkeypatch.setattr(_left_turns, "LAUNCH_STAGGER_S", 0.0)


# Asserts what the skill store cleanup left behind through a session, so it
# keeps the worker process.
_KEEPS_THE_WORKER_PROCESS = frozenset({
    "test_a_session_s_sync_clears_the_store_of_versions_nobody_needs"
})

# Besides ``backend_contract``: the session tests whose services would
# otherwise start a worker process per test.
_RUN_BACKGROUND_JOBS_IN_PROCESS = frozenset({
    "test_held_session_routing.py",
    "test_idle_session_release.py",
    "test_parked_sessions.py",
    "test_pending_callbacks.py",
    "test_server_resumes_left_turns.py",
    "test_unified_harness_backend_adapter.py",
})


def _runs_background_jobs_in_process(request: pytest.FixtureRequest) -> bool:
    if request.node.name in _KEEPS_THE_WORKER_PROCESS:
        return False
    return (
        "backend_contract" in request.path.parts
        or request.path.name in _RUN_BACKGROUND_JOBS_IN_PROCESS
    )


@pytest.fixture(autouse=True)
def _built_services_run_background_jobs_in_process(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Patched in both modules because, for the services these tests build
    themselves, ``ProcessServices.create()`` (``serve_stdio`` calls it) and
    ``fake_process_services()`` without ``background`` would each start a
    worker process.
    """
    if not _runs_background_jobs_in_process(request):
        return
    monkeypatch.setattr(_process_services, "BackgroundWorker", FakeBackgroundWorker)
    monkeypatch.setattr(stub_process_services, "BackgroundWorker", FakeBackgroundWorker)


@pytest_asyncio.fixture
async def process_services(
    request: pytest.FixtureRequest,
    org_server: FakeOrgConfigServer,
    model_catalog_server: FakeModelCatalogServer,
) -> AsyncIterator[ProcessServices]:
    """Runs background jobs in process for the tests that do not need the worker.

    Every session the ``backend_contract`` and ``_RUN_BACKGROUND_JOBS_IN_PROCESS``
    tests open starts the registry skill store cleanup, so a worker process
    would start for each test, and closing the services would wait for it to
    finish starting: ``BackgroundWorker.close_now`` gives it up to 2 s (≈0.7–2 s
    a test). They test the app server, not the worker: ``test_background_worker.py``,
    the skill store cleanup tests and the tests asserting
    ``process_services.background.pid`` cover the worker process.
    """
    services = fake_process_services(
        org_server,
        model_catalog_server=model_catalog_server,
        background=(
            FakeBackgroundWorker()
            if _runs_background_jobs_in_process(request)
            else None
        ),
    )
    yield services
    await services.close()


def _loopback_target(target: str) -> bool:
    """Whether a host string names this machine only.

    Loopback and unspecified addresses never leave the machine, and
    ``localhost`` always resolves to loopback; anything else needs DNS, so
    it is refused before a resolver is ever asked.
    """
    if isinstance(target, bytes):
        target = target.decode("utf-8", "replace")
    target = target.strip("[]")
    if target in ("", "localhost") or target.endswith(".localhost"):
        return True
    try:
        address = ipaddress.ip_address(target)
    except ValueError:
        return False
    return address.is_loopback or address.is_unspecified


def _blocked(detail: str) -> OSError:
    return OSError(
        errno.ENETUNREACH,
        f"Outbound network is blocked in app server tests: {detail}. Only "
        "loopback, Unix sockets and local subprocess pipes are allowed; mock "
        "the remote endpoint instead of dialing it.",
    )


@pytest.fixture(autouse=True)
def _no_outbound_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Refuse every outbound connection that is not loopback.

    The app server and the harness talk over loopback TCP, Unix sockets and
    subprocess pipes; all three keep working. Anything else, including DNS
    for a remote name, raises an error naming the host, so no test can send
    an API key to a real provider.
    """
    real_getaddrinfo = socket.getaddrinfo
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex
    real_sendto = socket.socket.sendto

    def guarded_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
        if host is not None and not _loopback_target(host):
            raise _blocked(f"DNS lookup of {host!r} port {port}")
        return real_getaddrinfo(host, port, family, type, proto, flags)

    def check_address(sock: socket.socket, address: object) -> None:
        if (
            sock.family in (socket.AF_INET, socket.AF_INET6)
            and isinstance(address, tuple)
            and address
        ):
            host, port = address[0], address[1]
            if not _loopback_target(host):
                raise _blocked(f"{sock.type.name} to {host!r} port {port}")

    def guarded_connect(self: socket.socket, address):
        check_address(self, address)
        return real_connect(self, address)

    def guarded_connect_ex(self: socket.socket, address):
        check_address(self, address)
        return real_connect_ex(self, address)

    def guarded_sendto(self: socket.socket, data, *args):
        if args:
            check_address(self, args[-1])
        return real_sendto(self, data, *args)

    monkeypatch.setattr(socket, "getaddrinfo", guarded_getaddrinfo)
    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", guarded_connect_ex)
    monkeypatch.setattr(socket.socket, "sendto", guarded_sendto)


_CHAT_COMPLETIONS_TARGET = b"/v1/chat/completions"


def _url_host(url: httpcore2.URL) -> str:
    host = url.host
    return host.decode("utf-8", "replace") if isinstance(host, bytes) else str(host)


def _blocked_http(host: str, target: bytes) -> httpcore2.ConnectError:
    return httpcore2.ConnectError(
        f"Outbound HTTP to {host}{target.decode('utf-8', 'replace')} is blocked "
        "in app server tests: only loopback, Unix sockets and local subprocess "
        "pipes are allowed; mock the remote endpoint with respx instead."
    )


async def _request_body(request: httpcore2.Request) -> bytes:
    stream = request.stream
    if isinstance(stream, AsyncIterable):
        return b"".join([chunk async for chunk in stream])
    return b"".join(stream)


def _fake_completion(request: httpcore2.Request, body: bytes) -> httpcore2.Response:
    """A canned chat completion, streamed or not, for a turn that would
    otherwise dial a real provider because the test mocked nothing.
    """
    streamed = True
    try:
        streamed = bool(json.loads(body).get("stream", True))
    except ValueError:
        pass
    if streamed:
        return httpcore2.Response(
            200,
            headers=[(b"content-type", b"text/event-stream")],
            content=mistral_sse_payload("Answer", None),
        )
    return httpcore2.Response(
        200,
        headers=[(b"content-type", b"application/json")],
        content=json.dumps(mistral_completion("Answer")).encode(),
    )


# Tests whose provider completion calls get the canned answer instead of
# the loud failure: they run real turns without respx_mock, so without it
# their turn retries the blocked call until the test times out.
_CANNED_COMPLETION_TESTS = frozenset({
    # MTY-1384's original leak: three real turns, asserts only on instructions.
    "test_a_session_reopened_on_another_agent_than_its_first_runs_only_that_one",
    # Guard tests that assert the canned streamed and JSON answers themselves.
    "test_an_unmocked_chat_completion_gets_a_canned_streamed_answer",
    "test_an_unmocked_chat_completion_gets_a_canned_json_answer",
    "test_a_failed_move_to_no_project_removes_its_new_scratch_folder[False]",
    "test_a_failed_move_to_no_project_removes_its_new_scratch_folder[True]",
    "test_a_first_prompt_after_a_loop_records_the_worktree_once",
    "test_a_first_prompt_sent_while_a_loop_saves_follows_the_worktree",
    "test_a_fork_runs_the_policy_the_live_source_runs_now",
    "test_a_fork_runs_the_sources_policy_whatever_the_client_asks[approval_policy]",
    "test_a_fork_runs_the_sources_policy_whatever_the_client_asks[auto_approve]",
    "test_a_fork_runs_the_sources_policy_whatever_the_client_asks[legacy_agent_alias]",
    "test_a_fork_whose_sources_policy_is_refused_runs_ask",
    "test_a_live_move_keeps_its_note_when_telling_the_model_fails",
    "test_a_loop_or_goal_turn_tells_the_model_about_a_closed_move_first[goal]",
    "test_a_loop_or_goal_turn_tells_the_model_about_a_closed_move_first[loop]",
    "test_a_move_made_while_a_listing_restamps_the_session_is_kept[False]",
    "test_a_move_made_while_a_listing_restamps_the_session_is_kept[True]",
    "test_a_move_to_no_project_failing_after_its_commit_keeps_the_scratch_folder",
    "test_a_policy_an_older_build_picked_wins_over_the_newer_pin",
    "test_a_refused_move_changes_nothing",
    "test_a_resumed_session_whose_policy_is_gone_falls_back_to_ask",
    "test_a_session_saved_on_the_default_agent_resumes_on_it_under_another_default",
    "test_a_session_started_without_a_project_is_stamped_none",
    "test_a_spawned_start_from_a_custom_agent_named_like_a_removed_mode",
    "test_a_spawned_start_from_a_custom_agent_session_an_older_build_saved",
    "test_a_spawned_start_in_another_process_checks_the_starters_saved_policy[careful]",
    "test_a_spawned_start_in_another_process_checks_the_starters_saved_policy[None]",
    "test_a_spawned_start_in_another_process_from_a_starter_on_the_defaults[False]",
    "test_a_spawned_start_in_another_process_from_a_starter_on_the_defaults[True]",
    "test_an_open_session_keeps_answering_after_it_moves[move]",
    "test_an_open_session_keeps_answering_after_it_moves[relocate]",
    "test_listing_keeps_a_local_project_this_server_cannot_parse",
    "test_listing_keeps_a_project_stamp_this_build_cannot_read",
    "test_listing_restamps_a_cloud_stamp_no_local_project_goes_by",
    "test_listing_restamps_a_session_whose_local_project_was_removed",
    "test_listing_stamps_a_session_open_here_through_its_adapter",
    "test_listing_stamps_an_unstamped_session_in_a_local_project_folder",
    "test_moving_a_closed_session_restamps_it_and_moves_it_to_the_project_folder",
    "test_moving_a_scratch_session_to_no_project_keeps_its_folder",
    "test_moving_a_session_already_in_the_project_folder_only_restamps_it[False]",
    "test_moving_a_session_already_in_the_project_folder_only_restamps_it[True]",
    "test_moving_a_session_another_process_holds_conflicts[False]",
    "test_moving_a_session_another_process_holds_conflicts[True]",
    "test_moving_a_session_open_on_another_connection_moves_nothing",
    "test_moving_a_session_to_no_project_moves_it_to_a_scratch_folder",
    "test_moving_a_worktree_session_leaves_the_worktree_on_disk[False]",
    "test_moving_a_worktree_session_leaves_the_worktree_on_disk[True]",
    "test_moving_an_attached_session_keeps_its_new_stamp_on_later_saves",
    "test_moving_an_attached_session_over_the_wire",
    "test_moving_an_open_session_to_no_project_drops_its_unclaimed_folder",
    "test_resumed_unified_fork_keeps_root_affinity",
    "test_unified_host_reads_the_live_public_event_cursor",
    "test_unified_list_filters_use_stored_cwd_and_fork_lineage",
    "test_unified_session_keeps_its_project_stamp_and_forks_inherit_it",
    "test_unified_session_started_without_a_project_stays_unstamped",
})


@pytest.fixture(autouse=True)
def _no_real_provider_over_http(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """At the HTTP layer: loopback passes through, a chat completion from a
    test listed in ``_CANNED_COMPLETION_TESTS`` gets a canned answer, and every
    other non-loopback request fails loudly with host and path named. A test
    that mocks with ``respx_mock`` replaces this patch, so its own routes win.
    """
    canned = request.node.name in _CANNED_COMPLETION_TESTS
    real_async_send = httpcore2.AsyncConnectionPool.handle_async_request
    real_sync_send = httpcore2.ConnectionPool.handle_request

    async def handle_async_request(
        self: httpcore2.AsyncConnectionPool, request: httpcore2.Request
    ) -> httpcore2.Response:
        host = _url_host(request.url)
        if _loopback_target(host):
            return await real_async_send(self, request)
        if canned and request.url.target.startswith(_CHAT_COMPLETIONS_TARGET):
            return _fake_completion(request, await _request_body(request))
        raise _blocked_http(host, request.url.target)

    def handle_request(
        self: httpcore2.ConnectionPool, request: httpcore2.Request
    ) -> httpcore2.Response:
        host = _url_host(request.url)
        if _loopback_target(host):
            return real_sync_send(self, request)
        if canned and request.url.target.startswith(_CHAT_COMPLETIONS_TARGET):
            stream = request.stream
            body = b"".join(stream) if not isinstance(stream, AsyncIterable) else b""
            return _fake_completion(request, body)
        raise _blocked_http(host, request.url.target)

    monkeypatch.setattr(
        httpcore2.AsyncConnectionPool, "handle_async_request", handle_async_request
    )
    monkeypatch.setattr(httpcore2.ConnectionPool, "handle_request", handle_request)


_FAKE_MODEL_CONFIG = """
active_model = "fake-model"
include_project_context = false
[experiments]
enable = false
[telemetry]
enable = false
[[providers]]
name = "fake"
api_base = "http://127.0.0.1:1/v1"
api_key_env_var = "TEST_FAKE_API_KEY"
api_style = "openai"
[[models]]
name = "fake-model"
provider = "fake"
alias = "fake-model"
thinking = "off"
"""


@pytest.fixture
def fake_model_config(config_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A user config with a keyed model that never answers: sessions open, and
    no request leaves the machine.
    """
    monkeypatch.setenv("TEST_FAKE_API_KEY", "test")
    (config_dir / "config.toml").write_text(_FAKE_MODEL_CONFIG)


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Skip the tests that need a harness with the reopen with only the newest history when the
    installed harness lacks it; a run that sets ``VIBE_REQUIRE_TARGET_TAIL_READS`` (the CI lane
    that installs this tree's target harness) fails instead of skipping them.
    """
    if _target_tail_reads.TAIL_READS is not None:
        return
    needing = [item for item in items if item.get_closest_marker("target_tail_reads")]
    if not needing:
        return
    if os.environ.get("VIBE_REQUIRE_TARGET_TAIL_READS"):
        raise pytest.UsageError(
            "VIBE_REQUIRE_TARGET_TAIL_READS is set but the installed harness lacks the "
            "reopen with only the newest history"
        )
    skip = pytest.mark.skip(reason="the installed harness lacks the tail reopen")
    for item in needing:
        item.add_marker(skip)
