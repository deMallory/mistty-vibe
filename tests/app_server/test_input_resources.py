"""The ``input/resources/read`` request that serves the typed ``@`` prefixes."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any, cast

import pytest

from mistralai_vibe_local_harness.protocol import (
    RustCompletionResult,
    RustCompletionSucceededEvent,
    RustTextContentBlock,
)
from tests.app_server._session_api_harness import USAGE, ApiAdapter, api_adapter
from vibe.app_server._process_services import ProcessServices
from vibe.app_server.events import TurnCompleted
from vibe.app_server.models import TextContentBlock
from vibe.app_server.protocol import InputResourcesReadResponse, TurnStartParams

_local_actions = pytest.importorskip("mistralai_vibe_local_harness.vibe._local_actions")


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> None:
    """A model that answers every call, so a Turn can run to its end."""

    async def execute_completion(action: Any, *_args: Any, **_kwargs: Any) -> Any:
        return RustCompletionSucceededEvent(
            action_id=action.action_id,
            result=RustCompletionResult(
                parts=[RustTextContentBlock(text="done")],
                finish_reason="stop",
                usage=USAGE,
            ),
        )

    monkeypatch.setattr(_local_actions, "execute_completion", execute_completion)


async def _run_one_turn(harness: ApiAdapter) -> None:
    """Run one Turn to its end: a session is saved in the unified store only
    once a Turn has completed.
    """
    adapter = harness.adapter
    started = await adapter.start_turn(
        TurnStartParams(
            session_id=adapter.session_id, message=[TextContentBlock(text="Hi")]
        )
    )
    if started.after_response is not None:
        started.after_response()
    events = cast(AsyncIterator[Any], harness.events)
    async with asyncio.timeout(15):
        async for backend_event in events:
            if isinstance(backend_event.event, TurnCompleted):
                break


@pytest.mark.timeout(90)
@pytest.mark.asyncio
async def test_input_resources_read_serves_the_four_at_kinds(
    tmp_path: Path, process_services: ProcessServices, model: None
) -> None:
    """*Prepare*: A session whose one Turn completes, so it is saved in the
    unified store, then a second session in the same store.
    *Do*: Read ``input/resources/read`` for the live session.
    *Assert*: The saved session appears as ``session:<id>`` (the merged
    listing session/list serves, not the legacy index), agents carry
    ``agent:`` tokens, skills carry ``skill:`` tokens, and tools is a list.
    """
    async with api_adapter(tmp_path, process_services=process_services) as first:
        await _run_one_turn(first)
        saved_id = first.adapter.session_id
    async with api_adapter(tmp_path, process_services=process_services) as harness:
        adapter = harness.adapter
        session_id = adapter.session_id
        result = await adapter.dispatch_extension(
            "input/resources/read", {"sessionId": session_id}
        )
        response = InputResourcesReadResponse.model_validate(
            result.response.model_dump(mode="json", by_alias=True)
        )

    names = {item.name for item in response.sessions}
    assert f"session:{saved_id}" in names
    assert response.agents and all(
        item.name.startswith("agent:") for item in response.agents
    )
    assert all(item.name.startswith("skill:") for item in response.skills)
    assert isinstance(response.tools, list)
    # The slash commands' fixed argument value sets ride the same read.
    assert response.value_lists["mcpSubcommands"] == [
        "add",
        "status",
        "login",
        "logout",
    ]
    assert response.value_lists["rawModes"] == ["on", "off"]
    assert response.value_lists["goalActions"] == ["edit", "pause", "resume", "clear"]
    by_alias = {alias: spec for spec in response.commands for alias in spec.aliases}
    assert "/mcp" in by_alias and "/connectors" in by_alias
    assert by_alias["/mcp"].arguments[0].values == "mcpSubcommands"
    assert by_alias["/raw"].arguments[0].values == "rawModes"
    assert by_alias["/goal"].arguments[0].values == "goalActions"
