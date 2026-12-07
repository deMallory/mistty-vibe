"""The turn talk RPCs (ADR 0033): dispatch, wire models and the held flag.

The app server owns the hold and its RPCs. A client asks the running turn to
hold at its next tool boundary, talks to it, and resumes it; the turn carries
a ``held`` flag while the hold is open.
"""

from __future__ import annotations

from typing import Any, cast

import pytest

from vibe.app_server._host import HostRequestHandler
from vibe.app_server._session_api_commands import SessionApiCommands
from vibe.app_server._session_backend_port import (
    ProtocolErrorCode,
    SessionBackend,
    SessionBackendError,
    SessionBackendResult,
)
from vibe.app_server._session_hosts import NO_SESSION_HOSTS
from vibe.app_server.models import PublicTurn, PublicTurnStatus, TextContentBlock
from vibe.app_server.protocol import (
    TurnTalkMessageParams,
    TurnTalkOpenParams,
    TurnTalkOpenResponse,
    TurnTalkResumeParams,
)
from vibe.app_server.server import AppServer
from vibe.app_server.transport import memory_transport_pair
from vibe.core.config.harness_files import HarnessFilesManager


class _RecordingTalkBackend:
    """The backend side of the talk dispatch: record what the server sends."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []

    async def talk_open(self, params: TurnTalkOpenParams) -> SessionBackendResult:
        self.calls.append(("talk_open", params))
        return SessionBackendResult(response=TurnTalkOpenResponse())

    async def talk_message(self, params: TurnTalkMessageParams) -> SessionBackendResult:
        self.calls.append(("talk_message", params))
        return SessionBackendResult(response=TurnTalkOpenResponse())

    async def talk_resume(self, params: TurnTalkResumeParams) -> SessionBackendResult:
        self.calls.append(("talk_resume", params))
        return SessionBackendResult(response=TurnTalkOpenResponse())


def _app_server(process_services: Any) -> AppServer:
    return AppServer(
        memory_transport_pair()[1],
        oidc_tenants=process_services.oidc_tenants,
        platform_credential_lenders=process_services.platform_credential_lenders,
        session_backend_host_factory=lambda _: cast(Any, object()),
        host_handler=HostRequestHandler(
            HarnessFilesManager(sources=("user", "project")),
            org_config=process_services.org_config,
            worktrees=process_services.worktrees,
            experiments=process_services.experiments,
            model_catalog=process_services.model_catalog,
            session_configs=process_services.session_configs,
        ),
        session_hosts=NO_SESSION_HOSTS,
    )


@pytest.mark.asyncio
async def test_talk_open_dispatches_to_the_backend(process_services: Any) -> None:
    server = _app_server(process_services)
    root = cast(SessionBackend, _RecordingTalkBackend())

    result = await server._dispatch_backend_operation(
        root, "turn/talk/open", {"sessionId": "session-1", "expectedTurnId": "turn-1"}
    )

    assert result is not None
    assert result.response.model_dump(mode="json", by_alias=True)["accepted"] is True
    method, params = cast(_RecordingTalkBackend, root).calls[0]
    assert method == "talk_open"
    assert params.session_id == "session-1"
    assert params.expected_turn_id == "turn-1"


@pytest.mark.asyncio
async def test_talk_message_dispatches_blocks_to_the_backend(
    process_services: Any,
) -> None:
    server = _app_server(process_services)
    root = cast(SessionBackend, _RecordingTalkBackend())

    result = await server._dispatch_backend_operation(
        root,
        "turn/talk/message",
        {
            "sessionId": "session-1",
            "expectedTurnId": "turn-1",
            "message": [{"type": "text", "text": "how is it going?"}],
        },
    )

    assert result is not None
    method, params = cast(_RecordingTalkBackend, root).calls[0]
    assert method == "talk_message"
    assert params.session_id == "session-1"
    assert params.expected_turn_id == "turn-1"
    assert params.message == [TextContentBlock(text="how is it going?")]


@pytest.mark.asyncio
async def test_talk_resume_dispatches_to_the_backend(process_services: Any) -> None:
    server = _app_server(process_services)
    root = cast(SessionBackend, _RecordingTalkBackend())

    result = await server._dispatch_backend_operation(
        root, "turn/talk/resume", {"sessionId": "session-1", "expectedTurnId": "turn-1"}
    )

    assert result is not None
    method, params = cast(_RecordingTalkBackend, root).calls[0]
    assert method == "talk_resume"
    assert params.expected_turn_id == "turn-1"


def test_the_held_flag_is_absent_until_the_turn_is_held() -> None:
    unheld = PublicTurn(
        id="turn-1",
        session_id="session-1",
        status=PublicTurnStatus.IN_PROGRESS,
        started_at=1,
    )
    held = unheld.model_copy(update={"held": True})

    assert unheld.model_dump(mode="json", by_alias=True).get("held") is None
    assert held.model_dump(mode="json", by_alias=True)["held"] is True


def test_the_session_api_path_has_no_talk() -> None:
    commands = SessionApiCommands.__new__(SessionApiCommands)

    error = commands._talk_unsupported()

    assert isinstance(error, SessionBackendError)
    assert error.code is ProtocolErrorCode.NOT_IMPLEMENTED
