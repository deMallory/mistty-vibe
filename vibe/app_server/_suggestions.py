"""Composes next-step suggestions for the attached session, pushed to a client that asked (MTY-1255).

A suggestion only fills the client's input; nothing here submits it, runs a
shell command, or starts a turn. Labels are template text; only the insert
carries session content. Nothing is pushed to a connection that did not ask
(ADR 0019), and no config field gates the feed.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from enum import StrEnum
from pathlib import Path
import unicodedata

from pydantic import BaseModel, ConfigDict, ValidationError

from vibe.app_server._effect_models import (
    TodoEffectDetail,
    TodoEffectOutput,
    TodoEffectStatus,
)
from vibe.app_server._governance_feed import GATES, entry_from_state
from vibe.app_server._model import ProtocolModel
from vibe.app_server._time import now_ms
from vibe.app_server._workflows import project_run
from vibe.app_server.models import (
    CompletedEffectState,
    FailedEffectState,
    PublicEffectEntry,
    PublicHistoryEntry,
    PublicMessageEntry,
)
from vibe.app_server.protocol import InputSuggestion, InputSuggestionsUpdatedParams
from vibe.observability.logging import logger

INPUT_SUGGESTIONS_UPDATED = "input/suggestionsUpdated"
# One history page read per composition.
HISTORY_WINDOW = 100
# Bounds for the composed list and its text.
MAX_SUGGESTIONS = 8
LABEL_MAX = 64
GATE_NOUN_MAX = 32
INSERT_MAX = 200

type Send = Callable[[str, ProtocolModel], Awaitable[None]]
type ReadHistory = Callable[[str], Awaitable[Sequence[PublicHistoryEntry]]]
type ReadProject = Callable[[str], Awaitable[Path | None]]


class SuggestionReason(StrEnum):
    TODO = "todo"
    GATE = "gate"
    FAILED_CHECK = "failed-check"
    WORKFLOW = "workflow"
    FRESH_SESSION = "fresh-session"


class SessionSuggestion(BaseModel):
    """One template-composed next step; labels never come from a model call."""

    model_config = ConfigDict(frozen=True)

    label: str
    insert: str
    reason: SuggestionReason


class SessionFacts(BaseModel):
    """The projections one composition reads."""

    model_config = ConfigDict(frozen=True)

    open_todos: tuple[str, ...] = ()
    pending_gates: tuple[str, ...] = ()
    failed_checks: tuple[str, ...] = ()
    running_workflow_children: tuple[str, ...] = ()
    has_user_turns: bool = True


def history_facts(history: Sequence[PublicHistoryEntry]) -> SessionFacts:
    """Reduce a session's projected history to the history-side facts."""
    open_todos: tuple[str, ...] = ()
    failed_checks: list[str] = []
    has_user_turns = False
    for entry in history:
        if isinstance(entry, PublicMessageEntry) and entry.role == "user":
            has_user_turns = True
        if isinstance(entry, PublicEffectEntry) and isinstance(
            entry.detail, TodoEffectDetail
        ):
            if isinstance(entry.state, CompletedEffectState):
                # The latest settled write is the live list; an unsettled one
                # leaves the previous list standing.
                open_todos = _open_todos(entry)
        if isinstance(entry, PublicEffectEntry) and isinstance(
            entry.state, FailedEffectState
        ):
            failed_checks.append(entry.detail.display.summary)
    return SessionFacts(
        failed_checks=(failed_checks[-1],) if failed_checks else (),
        has_user_turns=has_user_turns,
        open_todos=open_todos,
    )


def _open_todos(entry: PublicEffectEntry) -> tuple[str, ...]:
    if not isinstance(entry.state, CompletedEffectState):
        return ()
    try:
        output = TodoEffectOutput.model_validate(entry.state.output)
    except ValidationError:
        return ()
    return tuple(
        item.content
        for item in output.todos
        if item.status in {TodoEffectStatus.PENDING, TodoEffectStatus.IN_PROGRESS}
    )


def gate_facts(project: Path) -> tuple[str, ...]:
    """The pending gates from the governance state file, plugin vocabulary only.

    The gate name never comes from model text: entry_from_state reads the
    mistty-gates state file, and a name outside the plugin's GATES is dropped,
    so the composed insert can only name a real gate.
    """
    entry = entry_from_state(project)
    if entry is None:
        return ()
    gates = entry.get("gates")
    if not isinstance(gates, list):
        return ()
    return tuple(
        str(gate["name"])
        for gate in gates
        if isinstance(gate, dict)
        and gate.get("name") in GATES
        and gate.get("approved") is not True
    )


def workflow_facts(project: Path) -> tuple[str, ...]:
    """Labels of workflow children still turning for this project folder."""
    run = project_run(project, now_ms=now_ms())
    if run is None:
        return ()
    return tuple(
        child.label or child.session_id or ""
        for child in run.children
        if child.status == "running"
    )


def compose_suggestions(facts: SessionFacts) -> list[SessionSuggestion]:
    """Compose the next-step suggestions from live session facts.

    A label is a short action a chip shows whole. The session content behind
    it, a todo title, a check summary or a gate name, rides only the insert,
    never the label, so a raw command or a long brief can never wrap a chip.
    """
    suggestions: list[SessionSuggestion] = []
    if facts.open_todos:
        first = _clean(facts.open_todos[0])
        suggestions.append(
            SessionSuggestion(
                label="Finish the open todo",
                insert=f"Work on the todo: {first}",
                reason=SuggestionReason.TODO,
            )
        )
    for gate in facts.pending_gates:
        suggestions.append(
            SessionSuggestion(
                label=f"Approve the pending {_label_noun(gate)} gate",
                # The "!" prefix makes the client run this as the user's own
                # shell input, which the gates hook never sees (it gates
                # model tool calls only).
                insert=f"!mistty-gov approve {_clean(gate)}",
                reason=SuggestionReason.GATE,
            )
        )
    if facts.failed_checks:
        latest = _clean(facts.failed_checks[-1])
        suggestions.append(
            SessionSuggestion(
                label="Fix the failed check",
                insert=f"Look into the failed check: {latest}",
                reason=SuggestionReason.FAILED_CHECK,
            )
        )
    if facts.running_workflow_children:
        suggestions.append(
            SessionSuggestion(
                label="Check the running workflow",
                insert="/workflow",
                reason=SuggestionReason.WORKFLOW,
            )
        )
    if not facts.has_user_turns:
        suggestions.append(
            SessionSuggestion(
                label="Describe a task to begin",
                insert="Help me with ",
                reason=SuggestionReason.FRESH_SESSION,
            )
        )
    return suggestions[:MAX_SUGGESTIONS]


def _clean(value: str) -> str:
    """Drop control characters and flatten whitespace in a variable part.

    Runs on the session-derived parts of a label or insert, never on the
    fixed template text, so its spacing stays as written. Category Cc and Cf
    covers ESC, CR, LF, tabs and the bidi overrides, so a crafted todo or
    check summary cannot escape the client's input line.
    """
    stripped = "".join(
        char for char in value if unicodedata.category(char) not in {"Cc", "Cf"}
    )
    return " ".join(stripped.split())


def _label_noun(value: str, *, limit: int = GATE_NOUN_MAX) -> str:
    """One bounded line for a label's only variable part, a gate name."""
    flat = _clean(value)
    return flat[:limit].rstrip() if len(flat) > limit else flat


def _updated_params(
    session_id: str, suggestions: list[SessionSuggestion]
) -> InputSuggestionsUpdatedParams:
    return InputSuggestionsUpdatedParams(
        session_id=session_id,
        suggestions=[
            InputSuggestion(
                label=suggestion.label[:LABEL_MAX],
                insert=suggestion.insert[:INSERT_MAX],
                reason=suggestion.reason.value,
            )
            for suggestion in suggestions
        ],
    )


class SuggestionsFeed:
    """One connection's ``input/suggestions/watch`` subscription.

    The server runs :meth:`watch` as a task once the watch reply is out
    (ADR 0009), refreshes it at turn end, and cancels the task before
    stopping the feed at close. The first push always goes out; later pushes
    go out only when the composed list changed. A composition that fails
    pushes nothing and leaves the session unaffected.
    """

    def __init__(
        self, send: Send, *, read_history: ReadHistory, project: ReadProject
    ) -> None:
        self._send = send
        self._read_history = read_history
        self._project = project
        self._lock = asyncio.Lock()
        self._session_id: str | None = None
        self._sent: InputSuggestionsUpdatedParams | None = None

    async def watch(self, session_id: str) -> None:
        """Compose and push the current suggestions once."""
        async with self._lock:
            self._session_id = session_id
            self._sent = None
            await self._push(force=True)

    async def refresh(self) -> None:
        """Recompose and push if the list changed (a turn end)."""
        async with self._lock:
            if self._session_id is not None:
                await self._push(force=False)

    def stop(self) -> None:
        self._session_id = None
        self._sent = None

    async def _read_facts(self, session_id: str) -> SessionFacts:
        history = await self._read_history(session_id)
        facts = history_facts(history)
        project = await self._project(session_id)
        if project is None:
            return facts
        # State file and run journal are blocking reads, off the loop.
        gates, running = await asyncio.gather(
            asyncio.to_thread(gate_facts, project),
            asyncio.to_thread(workflow_facts, project),
        )
        return facts.model_copy(
            update={"pending_gates": gates, "running_workflow_children": running}
        )

    async def _push(self, *, force: bool) -> None:
        session_id = self._session_id
        if session_id is None:
            return
        try:
            facts = await self._read_facts(session_id)
        except Exception:
            logger.warning("Could not compose next-step suggestions", exc_info=True)
            return
        if session_id != self._session_id:
            return
        params = _updated_params(session_id, compose_suggestions(facts))
        if not force and params == self._sent:
            return
        self._sent = params
        await self._send(INPUT_SUGGESTIONS_UPDATED, params)
