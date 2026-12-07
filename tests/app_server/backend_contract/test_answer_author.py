"""The journal records who answered a callback (MTY-1243 G4).

Every ``callback_resolved`` record carries ``answered_by``: ``"user"`` for
the spawner-owned stdio connection, a peer session id for a granted peer
answer, ``"unclaimed"`` for any other transport, and ``"harness"`` for a local
close. The author is stamped by the app server from the connection, never
read from the request payload. These tests read the real journal segments, not
a fixture.
"""

from __future__ import annotations

import asyncio
import base64
from collections.abc import Callable
import importlib.util
import json
import os
from pathlib import Path
import sys
from typing import Any

import httpx
import pytest
import respx

from tests.app_server._session_api_harness import api_adapter, forwarding, until
from tests.app_server.backend_contract.conftest import BackendContractConnection
from vibe.app_server import _governance_feed as feed
from vibe.app_server._connection_protocol import InitializeParams
from vibe.app_server._process_services import ProcessServices
from vibe.app_server._runtime import HarnessProcess, create_harness_server
from vibe.app_server._session_peers import PeerGrantStore, SessionPeerError
from vibe.app_server.client import AppServerClient
from vibe.app_server.events import CallbackRequested
from vibe.app_server.host import AppServerHost
from vibe.app_server.models import (
    UserAnswer,
    UserInputCallbackOutput,
    UserQuestionResult,
)
from vibe.app_server.protocol import (
    AppServerResponseError,
    CallbackResult,
    CallbackResultParams,
    ClientCapabilities,
    ClientInfo,
    ProtocolErrorCode,
    SessionOptions,
)
from vibe.app_server.transport import memory_transport_pair

pytestmark = pytest.mark.both_paths


@pytest.fixture
def backend_contract_session_options() -> SessionOptions:
    return SessionOptions(enabled_tools=["ask_user_question"])


@pytest.fixture
def backend_contract_capabilities() -> ClientCapabilities:
    return ClientCapabilities(callback_kinds=["user_input"])


def _question_response(build_response: Callable[..., httpx.Response]) -> httpx.Response:
    return build_response(
        "",
        tool_calls=[
            {
                "id": "question-1",
                "index": 0,
                "function": {
                    "name": "ask_user_question",
                    "arguments": (
                        '{"questions":[{"question":"Ship it?",'
                        '"options":[{"label":"Yes"},{"label":"No"}]}]}'
                    ),
                },
            }
        ],
    )


def _user_answer(answer: str) -> UserInputCallbackOutput:
    return UserInputCallbackOutput(
        result=UserQuestionResult(
            answers=[UserAnswer(question="Ship it?", answer=answer)]
        )
    )


def _resolved_records(root: Path, callback_id: str) -> list[dict[str, Any]]:
    """The ``callback_resolved`` journal records for ``callback_id``, read from
    the real journal segment files under ``root``.
    """
    records: list[dict[str, Any]] = []
    for segment in sorted(root.rglob("*.jsonl")):
        if segment.parent.name != "journal":
            continue
        for line in segment.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = json.loads(line)
            if (
                record.get("type") == "callback_resolved"
                and record.get("payload", {}).get("callback_id") == callback_id
            ):
                records.append(record)
    return records


async def _ask_and_answer(
    connection: BackendContractConnection,
    backend_contract_mistral_api: respx.Route,
    backend_contract_mistral_response: Callable[..., httpx.Response],
) -> str:
    backend_contract_mistral_api.mock(
        side_effect=[
            _question_response(backend_contract_mistral_response),
            backend_contract_mistral_response("Done"),
        ]
    )
    session = await connection.host.open_session()
    try:
        async for event in session.act("ask me"):
            if isinstance(event, CallbackRequested):
                callback_id = event.callback.callback_id
                await session.respond_to_callback(callback_id, _user_answer("Yes"))
                return callback_id
        raise AssertionError("the turn never asked a question")
    finally:
        await session.close()


# Test-only per-launch secret (MTY-1257): stands in for the fd 3 bytes.
LAUNCH_SECRET = bytes(range(32))

GATES_PLUGIN = (
    Path(__file__).resolve().parents[3]
    / "vibe"
    / "plugins"
    / "builtins"
    / "mistty-gates"
    / "hooks"
    / "gates.py"
)


def _load_gates_plugin() -> Any:
    """The vendored mistty-gates module, loaded read-only the way the drift
    test loads it; its hooks dir is on ``sys.path`` only while it loads.
    """
    spec = importlib.util.spec_from_file_location(
        "mistty_gates_contract_test", GATES_PLUGIN
    )
    assert spec is not None and spec.loader is not None
    saved_path = sys.path.copy()
    saved_bytecode = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(GATES_PLUGIN.parent))
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
        return module
    finally:
        sys.modules.pop(spec.name, None)
        sys.path[:] = saved_path
        sys.dont_write_bytecode = saved_bytecode


async def _connect_stdio_host(
    process_services: ProcessServices,
    *,
    launch_secret: bytes | None = None,
    claim: bool = False,
    session_options: SessionOptions | None = None,
) -> BackendContractConnection:
    """A host whose server was built with ``transport_kind="stdio"``, the
    spawner-owned pipe, over a memory transport pair. With ``claim``, the
    client presents ``launch_secret`` once at initialize (MTY-1257).
    """
    client_transport, server_transport = memory_transport_pair()
    harness = await create_harness_server(
        server_transport,
        transport_kind="stdio",
        process=HarnessProcess(services=process_services),
        launch_secret=launch_secret,
    )
    client = AppServerClient(client_transport, run_peer=harness.serve)
    client_info = ClientInfo(name="backend-contract-test", version="0")
    capabilities = ClientCapabilities(callback_kinds=["user_input"])
    options = session_options or SessionOptions(enabled_tools=["ask_user_question"])
    await client.start()
    params = InitializeParams(client_info=client_info, capabilities=capabilities)
    if claim:
        assert launch_secret is not None
        params.launch_secret = base64.b64encode(launch_secret).decode("ascii")
    await client.request("initialize", params.model_dump(mode="json", by_alias=True))
    await client.notify("initialized")
    host = AppServerHost(
        client,
        client_info,
        capabilities,
        options,
        client_factory=harness.connect_client,
    )
    return BackendContractConnection(client=client, host=host)


@pytest.mark.asyncio
async def test_a_user_answer_on_the_stdio_owner_records_user(
    config_dir: Path,
    backend_contract_mistral_api: respx.Route,
    backend_contract_mistral_response: Callable[..., httpx.Response],
    process_services: ProcessServices,
) -> None:
    connection = await _connect_stdio_host(
        process_services, launch_secret=LAUNCH_SECRET, claim=True
    )
    try:
        callback_id = await _ask_and_answer(
            connection, backend_contract_mistral_api, backend_contract_mistral_response
        )
    finally:
        await connection.host.close()

    records = _resolved_records(config_dir, callback_id)
    assert len(records) == 1
    assert records[0]["payload"]["state"] == "resolved"
    assert records[0]["payload"]["answered_by"] == "user"


@pytest.mark.asyncio
async def test_a_stdio_channel_without_the_launch_claim_records_unclaimed(
    config_dir: Path,
    backend_contract_mistral_api: respx.Route,
    backend_contract_mistral_response: Callable[..., httpx.Response],
    process_services: ProcessServices,
) -> None:
    """MTY-1257: a second claim-free channel of the same process is stdio but
    holds no launch secret, so its answer records "unclaimed", not "user".
    """
    connection = await _connect_stdio_host(
        process_services, launch_secret=LAUNCH_SECRET, claim=False
    )
    try:
        callback_id = await _ask_and_answer(
            connection, backend_contract_mistral_api, backend_contract_mistral_response
        )
    finally:
        await connection.host.close()

    records = _resolved_records(config_dir, callback_id)
    assert len(records) == 1
    assert records[0]["payload"]["state"] == "resolved"
    assert records[0]["payload"]["answered_by"] == "unclaimed"


@pytest.mark.asyncio
async def test_governance_approve_is_owner_only_and_writes_the_plugin_state(
    tmp_path: Path,
    process_services: ProcessServices,
    monkeypatch: pytest.MonkeyPatch,
    backend_contract_mistral_api: respx.Route,
    backend_contract_mistral_response: Callable[..., httpx.Response],
) -> None:
    """MTY-1257 done-when: a claim-free channel gets FORBIDDEN from
    ``governance/approve``; the owner channel's approve lands in the gates
    state file, read back here through the plugin's own ``load()`` so any
    drift between the RPC's writer and the plugin's reader fails.
    """
    home = tmp_path / "home"
    state_dir = home / "mistty-hub" / "gates"
    monkeypatch.setattr(feed, "STATE_DIR", state_dir)
    monkeypatch.setenv("VIBE_HOME", str(home))
    project = tmp_path / "checkout"
    project.mkdir()
    state_dir.mkdir(parents=True)
    feed.state_path(project).write_text(
        json.dumps({
            "project": str(Path(os.path.realpath(project))),
            "mode": "work",
            "approved": [],
            "root_cause": "",
        }),
        encoding="utf-8",
    )

    owner = await _connect_stdio_host(
        process_services,
        launch_secret=LAUNCH_SECRET,
        claim=True,
        session_options=SessionOptions(cwd=str(project)),
    )
    other = await _connect_stdio_host(
        process_services,
        launch_secret=LAUNCH_SECRET,
        claim=False,
        session_options=SessionOptions(cwd=str(project)),
    )
    try:
        session = await owner.host.open_session()
        session_id = session.session_id
        # One turn, so the session's stored metadata (its project folder) is
        # on disk before the approve resolves it.
        backend_contract_mistral_api.mock(
            side_effect=[backend_contract_mistral_response("Done")]
        )
        async for _event in session.act("hi"):
            pass
        with pytest.raises(AppServerResponseError) as excinfo:
            await other.client.request(
                "governance/approve", {"sessionId": session_id, "gate": "plan"}
            )
        assert excinfo.value.error.code is ProtocolErrorCode.FORBIDDEN
        await owner.client.request(
            "governance/approve", {"sessionId": session_id, "gate": "plan"}
        )
        plugin = _load_gates_plugin()
        state = plugin.load(project)
        assert state is not None
        assert "plan" in state.approved
        assert state.mode == "work"
        await session.close()
    finally:
        await owner.host.close()
        await other.host.close()


@pytest.mark.asyncio
async def test_an_in_process_connection_without_a_claim_records_unclaimed(
    config_dir: Path,
    backend_contract_connection: BackendContractConnection,
    backend_contract_mistral_api: respx.Route,
    backend_contract_mistral_response: Callable[..., httpx.Response],
) -> None:
    callback_id = await _ask_and_answer(
        backend_contract_connection,
        backend_contract_mistral_api,
        backend_contract_mistral_response,
    )

    records = _resolved_records(config_dir, callback_id)
    assert len(records) == 1
    assert records[0]["payload"]["answered_by"] == "unclaimed"


@pytest.mark.asyncio
async def test_a_client_answered_by_field_is_rejected_and_writes_nothing(
    config_dir: Path,
    backend_contract_connection: BackendContractConnection,
    backend_contract_mistral_api: respx.Route,
    backend_contract_mistral_response: Callable[..., httpx.Response],
    process_services: ProcessServices,
) -> None:
    backend_contract_mistral_api.mock(
        side_effect=[
            _question_response(backend_contract_mistral_response),
            backend_contract_mistral_response("Done"),
        ]
    )
    session = await backend_contract_connection.host.open_session()
    callback_id: str | None = None
    try:
        stream = session.act("ask me")
        async for event in stream:
            if isinstance(event, CallbackRequested):
                callback_id = event.callback.callback_id
                break
        await stream.aclose()
        assert callback_id is not None

        forged = CallbackResultParams(
            session_id=session.session_id,
            result=CallbackResult(
                callback_id=callback_id,
                output=_user_answer("Yes").model_dump(mode="json", by_alias=True),
            ),
        )
        raw = forged.model_dump(mode="json", by_alias=True)
        raw["answeredBy"] = "user"
        with pytest.raises(AppServerResponseError) as excinfo:
            await backend_contract_connection.client.request("callback/result", raw)
        assert excinfo.value.error.code is ProtocolErrorCode.INVALID_PARAMS
    finally:
        await session.close()

    assert [
        record
        for record in _resolved_records(config_dir, callback_id)
        if record["payload"]["answered_by"] != "harness"
    ] == []


@pytest.mark.asyncio
async def test_an_interrupted_callback_records_harness(
    config_dir: Path,
    backend_contract_connection: BackendContractConnection,
    backend_contract_mistral_api: respx.Route,
    backend_contract_mistral_response: Callable[..., httpx.Response],
) -> None:
    backend_contract_mistral_api.mock(
        side_effect=[_question_response(backend_contract_mistral_response)]
    )
    session = await backend_contract_connection.host.open_session()
    callback_id: str | None = None
    try:
        stream = session.act("ask me")
        async for event in stream:
            if isinstance(event, CallbackRequested):
                callback_id = event.callback.callback_id
                break
        await stream.aclose()
        assert callback_id is not None
        await session.interrupt()
        await asyncio.sleep(0)
    finally:
        await session.close()

    records = _resolved_records(config_dir, callback_id)
    assert len(records) == 1
    assert records[0]["payload"]["state"] == "failed"
    assert records[0]["payload"]["answered_by"] == "harness"


@pytest.mark.asyncio
async def test_a_granted_peer_answer_records_the_peer_session_id(
    tmp_path: Path, process_services: ProcessServices, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("mistralai_vibe_local_harness.vibe")
    from mistralai_vibe_local_harness.protocol import (
        RustCompletionResult,
        RustCompletionSucceededEvent,
        RustRuntimeBuiltinToolCall,
        RustRuntimeBuiltinToolCallAction,
        RustTextContentBlock,
    )
    from mistralai_vibe_local_harness.vibe import _local_actions

    async def execute_completion(*_: Any, **__: Any) -> Any:
        return RustCompletionSucceededEvent(
            action_id="action-1",
            result=RustCompletionResult(
                parts=[RustTextContentBlock(text="done")],
                finish_reason="stop",
                usage={"prompt_tokens": 1, "completion_tokens": 1},
            ),
        )

    monkeypatch.setattr(_local_actions, "execute_completion", execute_completion)
    async with (
        api_adapter(tmp_path, process_services=process_services) as harness,
        forwarding(harness) as forwarded,
    ):
        adapter = harness.adapter
        from vibe.app_server.models import TextContentBlock
        from vibe.app_server.protocol import TurnStartParams

        await adapter.start_turn(
            TurnStartParams(
                session_id=adapter.session_id, message=[TextContentBlock(text="Go")]
            )
        )
        session = harness.runtime_session
        turn_id = session.active_turn_id
        assert turn_id is not None
        approval = asyncio.create_task(
            session._request_approval(
                RustRuntimeBuiltinToolCallAction(
                    action_id="approval-action",
                    turn_id=turn_id,
                    call_id="approval-call",
                    call=RustRuntimeBuiltinToolCall(
                        name="file_system.bash", arguments={"command": "echo hi"}
                    ),
                )
            )
        )
        await until(
            lambda: any(isinstance(item.event, CallbackRequested) for item in forwarded)
        )
        [open_approval] = adapter.open_callbacks()
        callback_id = open_approval.callback_id

        peer_id = "peer-session-1"
        PeerGrantStore().grant(peer_id, adapter.session_id, ["approve"])
        await adapter.respond_to_callback(
            CallbackResultParams(
                session_id=adapter.session_id,
                result=CallbackResult(
                    callback_id=callback_id, output={"decision": {"type": "approve"}}
                ),
            ),
            peer_author_session_id=peer_id,
            answered_by=peer_id,
        )
        await asyncio.wait_for(approval, timeout=5)

    records = _resolved_records(tmp_path, callback_id)
    assert len(records) == 1
    assert records[0]["payload"]["state"] == "resolved"
    assert records[0]["payload"]["answered_by"] == peer_id


@pytest.mark.asyncio
async def test_an_ungranted_peer_answer_writes_no_journal_record(
    tmp_path: Path, process_services: ProcessServices, monkeypatch: pytest.MonkeyPatch
) -> None:
    pytest.importorskip("mistralai_vibe_local_harness.vibe")
    from mistralai_vibe_local_harness.protocol import (
        RustCompletionResult,
        RustCompletionSucceededEvent,
        RustRuntimeBuiltinToolCall,
        RustRuntimeBuiltinToolCallAction,
        RustTextContentBlock,
    )
    from mistralai_vibe_local_harness.vibe import _local_actions

    async def execute_completion(*_: Any, **__: Any) -> Any:
        return RustCompletionSucceededEvent(
            action_id="action-1",
            result=RustCompletionResult(
                parts=[RustTextContentBlock(text="done")],
                finish_reason="stop",
                usage={"prompt_tokens": 1, "completion_tokens": 1},
            ),
        )

    monkeypatch.setattr(_local_actions, "execute_completion", execute_completion)
    async with (
        api_adapter(tmp_path, process_services=process_services) as harness,
        forwarding(harness) as forwarded,
    ):
        adapter = harness.adapter
        from vibe.app_server.models import TextContentBlock
        from vibe.app_server.protocol import TurnStartParams

        await adapter.start_turn(
            TurnStartParams(
                session_id=adapter.session_id, message=[TextContentBlock(text="Go")]
            )
        )
        session = harness.runtime_session
        turn_id = session.active_turn_id
        assert turn_id is not None
        approval = asyncio.create_task(
            session._request_approval(
                RustRuntimeBuiltinToolCallAction(
                    action_id="approval-action",
                    turn_id=turn_id,
                    call_id="approval-call",
                    call=RustRuntimeBuiltinToolCall(
                        name="file_system.bash", arguments={"command": "echo hi"}
                    ),
                )
            )
        )
        await until(
            lambda: any(isinstance(item.event, CallbackRequested) for item in forwarded)
        )
        [open_approval] = adapter.open_callbacks()
        callback_id = open_approval.callback_id

        with pytest.raises(SessionPeerError):
            await adapter.respond_to_callback(
                CallbackResultParams(
                    session_id=adapter.session_id,
                    result=CallbackResult(
                        callback_id=callback_id,
                        output={"decision": {"type": "approve"}},
                    ),
                ),
                peer_author_session_id="peer-without-grant",
                answered_by="peer-without-grant",
            )
        approval.cancel()

    assert _resolved_records(tmp_path, callback_id) == []
