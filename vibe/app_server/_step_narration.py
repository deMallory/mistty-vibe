"""MTY-1250 slice 1: derive a planned turn's step rows and its recap.

The app server owns the narration (ADR 0002, ADR 0016): ``StepNarrator`` is a
pure function of the todo writes the runtime projects, so replay and live
derivation agree and no model call can invent a row. The Session API history
projection feeds it todo-write effects and turn ends, and carries the
resulting entries as ordinary history entries, so a resumed session replays
them.
"""

from __future__ import annotations

from typing import Final, Literal

from vibe.app_server import _step_templates
from vibe.app_server._effect_models import (
    TodoEffectDetail,
    TodoEffectItem,
    TodoEffectStatus,
)
from vibe.app_server._utils import now_ms
from vibe.app_server.models import (
    PublicEffectEntry,
    PublicEntryGenerationStatus,
    PublicHistoryEntry,
    PublicMessageEntry,
    TextContentBlock,
)

MAX_PLAN_ITEMS: Final = 20
MAX_STEP_ENTRIES: Final = 100
MAX_LINE_CHARS: Final = 200


def progress_entry(
    session_id: str, turn_id: str, index: int, text: str
) -> PublicMessageEntry:
    """One periodic progress row (MTY-1250 slice 2): live-only, completed."""
    timestamp = now_ms()
    return PublicMessageEntry(
        id=f"step:{turn_id}:progress:{index}",
        session_id=session_id,
        turn_id=turn_id,
        created_at=timestamp,
        updated_at=timestamp,
        generation_status=PublicEntryGenerationStatus.COMPLETED,
        role="step",
        content=[TextContentBlock(text=text[:MAX_LINE_CHARS])],
        source="harness",
        step_kind="progress",
    )


_SETTLED: Final = frozenset({TodoEffectStatus.COMPLETED, TodoEffectStatus.CANCELLED})
_PENDING: Final = frozenset({TodoEffectStatus.PENDING, TodoEffectStatus.IN_PROGRESS})


def todo_write_of(
    entry: PublicHistoryEntry,
) -> tuple[str | None, list[TodoEffectItem]] | None:
    """The todo write an effect entry carries, as ``(turn_id, todos)``."""
    if not isinstance(entry, PublicEffectEntry):
        return None
    detail = entry.detail
    if not isinstance(detail, TodoEffectDetail) or detail.input is None:
        return None
    if detail.input.action != "write" or not detail.input.todos:
        return None
    return entry.turn_id, detail.input.todos


class _TurnSteps:
    """One turn's derivation state: items, step entries, the plan flag."""

    def __init__(self) -> None:
        self.items: dict[str, TodoEffectStatus] = {}
        self.contents: dict[str, str] = {}
        self.entries: dict[str, PublicMessageEntry] = {}
        self.plan_emitted = False


class StepNarrator:
    """Derives step entries from todo writes, one session at a time.

    Entry ids are deterministic (``step:<turn>:<item>``), so a replay of the
    same writes derives the same ids and the diff emits no duplicates.
    """

    def __init__(self, session_id: str) -> None:
        self._session_id = session_id
        self._turns: dict[str, _TurnSteps] = {}

    def observe_todo_write(
        self, turn_id: str | None, todos: list[TodoEffectItem]
    ) -> list[PublicMessageEntry]:
        """The new or settled step entries one todo write produces, in order.

        Re-observing an unchanged write returns nothing, so a reprojected
        effect slot is idempotent.
        """
        if turn_id is None or not todos:
            return []
        turn = self._turns.setdefault(turn_id, _TurnSteps())
        updates: list[PublicMessageEntry] = []
        if not turn.plan_emitted:
            turn.plan_emitted = True
            contents = [item.content for item in todos[:MAX_PLAN_ITEMS]]
            updates.append(
                self._build(
                    turn_id,
                    "plan",
                    "plan",
                    _step_templates.plan_text(contents),
                    completed=True,
                )
            )
        for item in todos:
            previous = turn.items.get(item.id)
            turn.items[item.id] = item.status
            turn.contents[item.id] = item.content
            if previous is item.status:
                continue
            if item.status is TodoEffectStatus.IN_PROGRESS:
                if item.id not in turn.entries and len(turn.entries) < MAX_STEP_ENTRIES:
                    entry = self._build(
                        turn_id,
                        item.id,
                        "step",
                        _step_templates.step_text(item.content)[:MAX_LINE_CHARS],
                        completed=False,
                    )
                    turn.entries[item.id] = entry
                    updates.append(entry)
            elif item.status in _SETTLED:
                existing = turn.entries.get(item.id)
                if existing is not None:
                    updates.append(
                        existing.model_copy(
                            update={
                                "generation_status": PublicEntryGenerationStatus.COMPLETED,
                                "updated_at": now_ms(),
                            }
                        )
                    )
                elif len(turn.entries) < MAX_STEP_ENTRIES:
                    # Settled without passing through in_progress: emit the
                    # step already settled in the same write.
                    entry = self._build(
                        turn_id,
                        item.id,
                        "step",
                        _step_templates.step_text(item.content)[:MAX_LINE_CHARS],
                        completed=True,
                    )
                    turn.entries[item.id] = entry
                    updates.append(entry)
        return updates

    def turn_ended(self, turn_id: str) -> list[PublicMessageEntry]:
        """The turn's recap entry, or nothing when the turn wrote no todos."""
        turn = self._turns.get(turn_id)
        if turn is None:
            return []
        completed = [
            turn.contents[item_id]
            for item_id, status in turn.items.items()
            if status is TodoEffectStatus.COMPLETED
        ]
        pending = [
            turn.contents[item_id]
            for item_id, status in turn.items.items()
            if status in _PENDING
        ]
        if not completed and not pending:
            return []
        return [
            self._build(
                turn_id,
                "recap",
                "recap",
                _step_templates.recap_text(completed, pending),
                completed=True,
            )
        ]

    def _build(
        self,
        turn_id: str,
        suffix: str,
        step_kind: Literal["plan", "step", "recap"],
        text: str,
        *,
        completed: bool,
    ) -> PublicMessageEntry:
        timestamp = now_ms()
        return PublicMessageEntry(
            id=f"step:{turn_id}:{suffix}",
            session_id=self._session_id,
            turn_id=turn_id,
            created_at=timestamp,
            updated_at=timestamp,
            generation_status=(
                PublicEntryGenerationStatus.COMPLETED
                if completed
                else PublicEntryGenerationStatus.IN_PROGRESS
            ),
            role="step",
            content=[TextContentBlock(text=text)],
            source="harness",
            step_kind=step_kind,
        )


__all__ = [
    "MAX_LINE_CHARS",
    "MAX_PLAN_ITEMS",
    "MAX_STEP_ENTRIES",
    "StepNarrator",
    "progress_entry",
    "todo_write_of",
]
