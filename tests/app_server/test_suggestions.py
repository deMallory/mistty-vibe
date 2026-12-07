"""The next-step suggestion feed (MTY-1255)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
import unicodedata

import pytest

from vibe.app_server._dispatch import RequestFailure
from vibe.app_server._effect_models import GenericEffectDetail, TodoEffectDetail
from vibe.app_server._governance_feed import GATES
from vibe.app_server._host import HostRequestHandler
from vibe.app_server._model import validate_wire
from vibe.app_server._process_services import ProcessServices
from vibe.app_server._session_backend_port import SessionBackend, SessionBackendHost
from vibe.app_server._session_hosts import NO_SESSION_HOSTS
import vibe.app_server._suggestions as suggestions
from vibe.app_server._suggestions import (
    HISTORY_WINDOW,
    INPUT_SUGGESTIONS_UPDATED,
    INSERT_MAX,
    LABEL_MAX,
    MAX_SUGGESTIONS,
    SessionFacts,
    SuggestionsFeed,
    compose_suggestions,
    gate_facts,
    history_facts,
)
from vibe.app_server.models import (
    CompletedEffectState,
    EffectCallDisplay,
    FailedEffectState,
    PublicEffectEntry,
    PublicEntryGenerationStatus,
    PublicError,
    PublicHistoryEntry,
    PublicMessageEntry,
    TextContentBlock,
)
from vibe.app_server.protocol import (
    EXPERIMENTAL_SERVER_METHODS,
    SERVER_METHODS,
    InputSuggestion,
    InputSuggestionsUpdatedParams,
    InputSuggestionsWatchParams,
    ProtocolErrorCode,
)
from vibe.app_server.server import AppServer
from vibe.app_server.transport import memory_transport_pair
from vibe.core.config.harness_files import HarnessFilesManager
from vibe.utils.tool_presentation import EffectResultDisplay

SESSION_ID = "11111111-2222-3333-4444-555555555555"
OTHER_SESSION_ID = "66666666-7777-8888-9999-000000000000"
_STAMP = 1_793_000_000_000


def _message(role: str = "user") -> PublicMessageEntry:
    return PublicMessageEntry(
        id="message:1",
        session_id=SESSION_ID,
        turn_id="turn-1",
        created_at=_STAMP,
        updated_at=_STAMP,
        generation_status=PublicEntryGenerationStatus.COMPLETED,
        role=role,
        content=[TextContentBlock(text="hello")],
    )


def _effect(detail: Any, state: Any) -> PublicEffectEntry:
    return PublicEffectEntry(
        id="effect:1",
        session_id=SESSION_ID,
        turn_id="turn-1",
        created_at=_STAMP,
        updated_at=_STAMP,
        generation_status=PublicEntryGenerationStatus.COMPLETED,
        title="A call",
        detail=detail,
        state=state,
    )


def _todo_effect(open_todos: list[str]) -> PublicEffectEntry:
    detail = TodoEffectDetail(
        tool_name="todo_write",
        display=EffectCallDisplay(summary="todos", status_text="Done"),
    )
    state = CompletedEffectState(
        output={
            "todos": [
                {"id": str(index), "content": content, "status": "pending"}
                for index, content in enumerate(open_todos)
            ]
        },
        display=EffectResultDisplay(success=True, message="ok"),
    )
    return _effect(detail, state)


def _failed_effect(summary: str) -> PublicEffectEntry:
    detail = GenericEffectDetail(
        tool_name="bash",
        input={"command": "pytest"},
        display=EffectCallDisplay(summary=summary, status_text="Failed"),
    )
    state = FailedEffectState(
        error=PublicError(message="boom"),
        display=EffectResultDisplay(success=False, message="boom"),
    )
    return _effect(detail, state)


class _Pushes:
    def __init__(self) -> None:
        self.sent: list[tuple[str, Any]] = []

    async def send(self, method: str, params: Any) -> None:
        self.sent.append((method, params))

    def updated(self) -> list[InputSuggestionsUpdatedParams]:
        return [
            params
            for method, params in self.sent
            if method == INPUT_SUGGESTIONS_UPDATED
        ]


def _feed(
    pushes: _Pushes,
    history: Sequence[PublicHistoryEntry] = (),
    project: Path | None = None,
) -> SuggestionsFeed:
    async def read_history(session_id: str) -> list[PublicHistoryEntry]:
        return list(history)

    async def read_project(session_id: str) -> Path | None:
        return project

    return SuggestionsFeed(pushes.send, read_history=read_history, project=read_project)


def test_protocol_declares_the_watch() -> None:
    assert "input/suggestions/watch" in SERVER_METHODS
    assert "input/suggestions/watch" in EXPERIMENTAL_SERVER_METHODS
    params = validate_wire(InputSuggestionsWatchParams, {"sessionId": SESSION_ID})
    assert params.session_id == SESSION_ID
    validate_wire(InputSuggestionsWatchParams, {})
    validate_wire(InputSuggestionsUpdatedParams, {})
    # A suggestion carries text for the input only: no command, no auto-submit.
    assert set(InputSuggestion.model_fields) == {"label", "insert", "reason"}


def test_no_suggestion_path_runs_a_command_or_starts_a_turn() -> None:
    source = Path(suggestions.__file__).read_text(encoding="utf-8")
    assert "shellCommand" not in source
    assert "session/prompt" not in source
    assert "session/turn" not in source


@pytest.mark.asyncio
async def test_the_feed_only_ever_pushes_suggestions_updated() -> None:
    pushes = _Pushes()
    feed = _feed(pushes, history=[_message()])
    await feed.watch(SESSION_ID)
    await feed.refresh()
    feed.stop()
    assert pushes.sent
    assert {method for method, _ in pushes.sent} == {INPUT_SUGGESTIONS_UPDATED}


def test_compose_covers_each_reason() -> None:
    facts = SessionFacts(
        open_todos=("Write the tests",),
        pending_gates=("plan",),
        failed_checks=("pytest",),
        running_workflow_children=("child-1",),
        has_user_turns=True,
    )
    composed = compose_suggestions(facts)
    assert [(s.reason.value, s.label) for s in composed] == [
        ("todo", "Finish the open todo"),
        ("gate", "Approve the pending plan gate"),
        ("failed-check", "Fix the failed check"),
        ("workflow", "Check the running workflow"),
    ]
    assert composed[0].insert == "Work on the todo: Write the tests"
    assert composed[2].insert == "Look into the failed check: pytest"
    assert composed[3].insert == "/workflow"

    fresh = compose_suggestions(SessionFacts(has_user_turns=False))
    assert [(s.reason.value, s.insert) for s in fresh] == [
        ("fresh-session", "Help me with ")
    ]


def test_the_gate_insert_is_exactly_the_bang_command() -> None:
    (suggestion,) = compose_suggestions(SessionFacts(pending_gates=("root-cause",)))
    assert suggestion.insert == "!mistty-gov approve root-cause"
    assert suggestion.reason.value == "gate"


def test_a_gate_name_outside_the_plugin_vocabulary_yields_no_suggestion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        suggestions,
        "entry_from_state",
        lambda project: {
            "gates": [
                {"name": "not-a-real-gate", "approved": False},
                {"name": "plan", "approved": False},
                {"name": "tests", "approved": True},
            ]
        },
    )
    assert gate_facts(Path("/any")) == ("plan",)
    assert "not-a-real-gate" not in GATES

    monkeypatch.setattr(
        suggestions,
        "entry_from_state",
        lambda project: {"gates": [{"name": "not-a-real-gate", "approved": False}]},
    )
    assert gate_facts(Path("/any")) == ()
    assert (
        compose_suggestions(SessionFacts(pending_gates=gate_facts(Path("/any")))) == []
    )


def test_history_facts_reads_todos_checks_and_user_turns() -> None:
    history: list[PublicHistoryEntry] = [
        _message("assistant"),
        _todo_effect(["Write the tests", "Ship it"]),
        _failed_effect("pytest"),
    ]
    facts = history_facts(history)
    assert facts.open_todos == ("Write the tests", "Ship it")
    assert facts.failed_checks == ("pytest",)
    assert facts.has_user_turns is False

    facts = history_facts([_message("user"), _todo_effect([])])
    assert facts.has_user_turns is True
    assert facts.open_todos == ()


def test_compose_bounds_the_list_and_the_text() -> None:
    facts = SessionFacts(
        open_todos=("x" * 500,),
        pending_gates=tuple(f"gate-{index}" for index in range(20)),
        failed_checks=("check",),
        running_workflow_children=("child",),
        has_user_turns=False,
    )
    composed = compose_suggestions(facts)
    assert len(composed) == MAX_SUGGESTIONS

    params = suggestions._updated_params(SESSION_ID, composed)
    assert all(len(s.label) <= LABEL_MAX for s in params.suggestions)
    assert all(len(s.insert) <= INSERT_MAX for s in params.suggestions)
    # The long todo content rides only the insert, cut at the bound.
    todo = params.suggestions[0]
    assert todo.label == "Finish the open todo"
    assert len(todo.insert) == INSERT_MAX
    assert suggestions._label_noun("a" * 100) == "a" * 32


@pytest.mark.asyncio
async def test_the_fresh_session_insert_keeps_its_trailing_space_on_the_wire() -> None:
    pushes = _Pushes()
    feed = _feed(pushes, history=[])  # no user turn: the fresh-session suggestion
    await feed.watch(SESSION_ID)
    (suggestion,) = pushes.updated()[0].suggestions
    assert suggestion.reason == "fresh-session"
    assert suggestion.insert == "Help me with "
    feed.stop()


@pytest.mark.asyncio
async def test_variable_text_loses_control_characters_on_the_wire() -> None:
    pushes = _Pushes()
    history: list[PublicHistoryEntry] = [
        _message("user"),
        _todo_effect(["x\n\x1b[2J!rm"]),
        _failed_effect("a\t b\u202e"),
    ]
    feed = _feed(pushes, history=history)
    await feed.watch(SESSION_ID)
    todo, check = pushes.updated()[0].suggestions
    assert todo.insert.startswith("Work on the todo: ")
    assert "\n" not in todo.insert
    assert all(unicodedata.category(char) not in {"Cc", "Cf"} for char in todo.insert)
    assert check.insert == "Look into the failed check: a b"
    feed.stop()


@pytest.mark.asyncio
async def test_watch_pushes_once_and_refresh_only_on_change() -> None:
    pushes = _Pushes()
    history: list[PublicHistoryEntry] = [_message()]
    feed = _feed(pushes, history=history)
    await feed.watch(SESSION_ID)
    assert len(pushes.updated()) == 1
    assert pushes.updated()[0].suggestions == []

    await feed.refresh()
    assert len(pushes.updated()) == 1  # unchanged facts, no push

    history.append(_todo_effect(["Write the tests"]))
    await feed.refresh()
    assert len(pushes.updated()) == 2
    (suggestion,) = pushes.updated()[-1].suggestions
    assert suggestion.reason == "todo"
    feed.stop()


@pytest.mark.asyncio
async def test_a_failing_source_pushes_nothing() -> None:
    pushes = _Pushes()

    async def broken(session_id: str) -> list[PublicHistoryEntry]:
        raise RuntimeError("no history")

    async def no_project(session_id: str) -> None:
        return None

    feed = SuggestionsFeed(pushes.send, read_history=broken, project=no_project)
    await feed.watch(SESSION_ID)
    assert pushes.sent == []
    feed.stop()


@pytest.mark.asyncio
async def test_gate_facts_reach_the_watch_through_entry_from_state(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        suggestions,
        "entry_from_state",
        lambda project: {"gates": [{"name": "plan", "approved": False}]},
    )
    monkeypatch.setattr(suggestions, "project_run", lambda project, now_ms: None)
    pushes = _Pushes()
    feed = _feed(pushes, history=[_message()], project=tmp_path)
    await feed.watch(SESSION_ID)
    (suggestion,) = pushes.updated()[0].suggestions
    assert (suggestion.reason, suggestion.insert) == (
        "gate",
        "!mistty-gov approve plan",
    )
    feed.stop()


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
        await server._subscribe("input/suggestions/watch", {"sessionId": SESSION_ID})
    assert caught.value.code == ProtocolErrorCode.NOT_FOUND

    server._root = cast(SessionBackend, SimpleNamespace(session_id=SESSION_ID))
    with pytest.raises(RequestFailure) as caught:
        await server._subscribe(
            "input/suggestions/watch", {"sessionId": OTHER_SESSION_ID}
        )
    assert caught.value.code == ProtocolErrorCode.NOT_FOUND


@pytest.mark.asyncio
async def test_watch_starts_a_task_the_close_path_cancels(
    process_services: ProcessServices,
) -> None:
    server, _messages = _attached_server(process_services)
    pushes = _Pushes()
    server._suggestions = _feed(pushes)
    server._root = cast(SessionBackend, SimpleNamespace(session_id=SESSION_ID))

    result = await server._subscribe(
        "input/suggestions/watch", {"sessionId": SESSION_ID}
    )
    assert result.after_response is not None
    result.after_response()
    task = server._suggestions_watch_task
    assert task is not None
    loop = asyncio.get_running_loop()
    deadline = loop.time() + 5
    while not pushes.updated() and loop.time() < deadline:
        await asyncio.sleep(0.02)
    assert len(pushes.updated()) == 1
    assert pushes.updated()[0].session_id == SESSION_ID

    await server._stop_request_tasks(None)
    assert task.done()
    assert server._suggestions_watch_task is None


@pytest.mark.asyncio
async def test_the_close_path_cancels_a_watch_task_that_has_not_run_yet(
    process_services: ProcessServices,
) -> None:
    server, _messages = _attached_server(process_services)
    server._suggestions = _feed(_Pushes())

    async def blocked(session_id: str) -> None:
        await asyncio.sleep(3600)

    server._suggestions.watch = blocked  # type: ignore[method-assign]
    server._root = cast(SessionBackend, SimpleNamespace(session_id=SESSION_ID))

    result = await server._subscribe(
        "input/suggestions/watch", {"sessionId": SESSION_ID}
    )
    assert result.after_response is not None
    result.after_response()
    task = server._suggestions_watch_task
    assert task is not None and not task.done()

    await server._stop_request_tasks(None)
    assert task.cancelled()
    assert server._suggestions_watch_task is None


def test_history_window_is_the_page_limit() -> None:
    assert HISTORY_WINDOW == 100
