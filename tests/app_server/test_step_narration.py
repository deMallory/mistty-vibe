"""Step narration derivation (MTY-1250 slice 1): plan, step rows, recap."""

from __future__ import annotations

from vibe.app_server._effect_models import (
    TodoEffectDetail,
    TodoEffectItem,
    TodoEffectStatus,
)
from vibe.app_server._step_narration import (
    MAX_LINE_CHARS,
    MAX_PLAN_ITEMS,
    MAX_STEP_ENTRIES,
    StepNarrator,
    todo_write_of,
)
from vibe.app_server.models import (
    CompletedEffectState,
    PublicEffectEntry,
    PublicEntryGenerationStatus,
    PublicMessageEntry,
    TextContentBlock,
    validate_history_entry,
)
from vibe.utils.tool_presentation import EffectResultDisplay


def _todo(item_id: str, content: str, status: TodoEffectStatus) -> TodoEffectItem:
    return TodoEffectItem(id=item_id, content=content, status=status)


def _write(
    narrator: StepNarrator, turn_id: str, todos: list[TodoEffectItem]
) -> list[PublicMessageEntry]:
    return narrator.observe_todo_write(turn_id, todos)


def _text(entry: PublicMessageEntry) -> str:
    block = entry.content[0]
    assert isinstance(block, TextContentBlock)
    return block.text


def test_first_write_emits_the_numbered_plan() -> None:
    narrator = StepNarrator("session-1")
    updates = _write(
        narrator,
        "turn-1",
        [
            _todo("1", "Read the schema", TodoEffectStatus.PENDING),
            _todo("2", "Write the migration", TodoEffectStatus.PENDING),
        ],
    )
    assert len(updates) == 1
    plan = updates[0]
    assert plan.role == "step"
    assert plan.source == "harness"
    assert plan.step_kind == "plan"
    assert plan.id == "step:turn-1:plan"
    assert plan.generation_status is PublicEntryGenerationStatus.COMPLETED
    assert _text(plan) == "1. Read the schema\n2. Write the migration"
    validate_history_entry(plan.model_dump(mode="json", by_alias=True))


def test_item_entering_progress_emits_a_running_step_row() -> None:
    narrator = StepNarrator("session-1")
    _write(
        narrator,
        "turn-1",
        [_todo("1", "Write the denial tests", TodoEffectStatus.PENDING)],
    )
    updates = _write(
        narrator,
        "turn-1",
        [_todo("1", "Write the denial tests", TodoEffectStatus.IN_PROGRESS)],
    )
    assert len(updates) == 1
    step = updates[0]
    assert step.step_kind == "step"
    assert step.id == "step:turn-1:1"
    assert step.generation_status is PublicEntryGenerationStatus.IN_PROGRESS
    assert _text(step) == "Writing the denial tests"


def test_completing_an_item_settles_its_step_row_with_a_stable_id() -> None:
    narrator = StepNarrator("session-1")
    _write(
        narrator,
        "turn-1",
        [_todo("1", "Write the tests", TodoEffectStatus.IN_PROGRESS)],
    )
    updates = _write(
        narrator, "turn-1", [_todo("1", "Write the tests", TodoEffectStatus.COMPLETED)]
    )
    assert len(updates) == 1
    settled = updates[0]
    assert settled.id == "step:turn-1:1"
    assert settled.generation_status is PublicEntryGenerationStatus.COMPLETED


def test_item_settled_without_progress_emits_one_settled_row() -> None:
    narrator = StepNarrator("session-1")
    updates = _write(
        narrator, "turn-1", [_todo("1", "Check the branch", TodoEffectStatus.COMPLETED)]
    )
    steps = [u for u in updates if u.step_kind == "step"]
    assert len(steps) == 1
    assert steps[0].generation_status is PublicEntryGenerationStatus.COMPLETED


def test_reobserving_an_unchanged_write_emits_nothing() -> None:
    narrator = StepNarrator("session-1")
    todos = [_todo("1", "Read the schema", TodoEffectStatus.IN_PROGRESS)]
    _write(narrator, "turn-1", todos)
    assert _write(narrator, "turn-1", todos) == []


def test_turn_end_emits_the_recap_with_counts() -> None:
    narrator = StepNarrator("session-1")
    _write(
        narrator,
        "turn-1",
        [
            _todo("1", "Read the schema", TodoEffectStatus.COMPLETED),
            _todo("2", "Write the migration", TodoEffectStatus.PENDING),
            _todo("3", "Drop the old table", TodoEffectStatus.CANCELLED),
        ],
    )
    recaps = narrator.turn_ended("turn-1")
    assert len(recaps) == 1
    recap = recaps[0]
    assert recap.step_kind == "recap"
    assert recap.id == "step:turn-1:recap"
    assert _text(recap) == (
        "1 of 2 items done\nWhat changed:\n- Read the schema\nWhat is next:\n- Write the migration"
    )


def test_turn_without_todos_emits_nothing() -> None:
    narrator = StepNarrator("session-1")
    assert _write(narrator, "turn-1", []) == []
    assert (
        narrator.observe_todo_write(None, [_todo("1", "x", TodoEffectStatus.PENDING)])
        == []
    )
    assert narrator.turn_ended("turn-1") == []


def test_unknown_verb_passes_through_unchanged() -> None:
    narrator = StepNarrator("session-1")
    updates = _write(
        narrator,
        "turn-1",
        [_todo("1", "Frobnicate the cache", TodoEffectStatus.IN_PROGRESS)],
    )
    step = next(u for u in updates if u.step_kind == "step")
    assert _text(step) == "Frobnicate the cache"


def test_bounds_cap_plan_items_steps_and_line_length() -> None:
    narrator = StepNarrator("session-1")
    many = [
        _todo(str(i), f"Item {i}", TodoEffectStatus.IN_PROGRESS)
        for i in range(MAX_STEP_ENTRIES + 50)
    ]
    updates = _write(narrator, "turn-1", many)
    plan = next(u for u in updates if u.step_kind == "plan")
    assert len(_text(plan).splitlines()) == MAX_PLAN_ITEMS
    steps = [u for u in updates if u.step_kind == "step"]
    assert len(steps) == MAX_STEP_ENTRIES
    long = _write(
        narrator,
        "turn-2",
        [_todo("1", "x" * (MAX_LINE_CHARS + 50), TodoEffectStatus.IN_PROGRESS)],
    )
    step = next(u for u in long if u.step_kind == "step")
    assert len(_text(step)) == MAX_LINE_CHARS


def _effect(turn_id: str, todos: list[TodoEffectItem]) -> PublicEffectEntry:
    detail = TodoEffectDetail.model_validate({
        "kind": "todo",
        "toolName": "todo",
        "display": {"summary": "Writing todos", "statusText": "Managing todos"},
        "input": {
            "action": "write",
            "todos": [t.model_dump(mode="json", by_alias=True) for t in todos],
        },
    })
    return PublicEffectEntry(
        id="effect-1",
        session_id="session-1",
        turn_id=turn_id,
        created_at=1,
        updated_at=2,
        generation_status=PublicEntryGenerationStatus.COMPLETED,
        title="todo",
        detail=detail,
        state=CompletedEffectState(
            display=EffectResultDisplay(success=True, message="2 todos")
        ),
    )


def test_todo_write_of_reads_only_write_effects() -> None:
    todos = [_todo("1", "Read the schema", TodoEffectStatus.PENDING)]
    assert todo_write_of(_effect("turn-1", todos)) == ("turn-1", todos)
    read = TodoEffectDetail.model_validate({
        "kind": "todo",
        "toolName": "todo",
        "display": {"summary": "Reading todos", "statusText": "Managing todos"},
        "input": {"action": "read"},
    })
    entry = _effect("turn-1", todos)
    assert todo_write_of(entry.model_copy(update={"detail": read})) is None
