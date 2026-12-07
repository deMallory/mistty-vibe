"""The uncommitted-turn flag (MTY-1249): probe parse, judge, watcher, row field."""

from __future__ import annotations

import asyncio
from pathlib import Path

from git import Actor, Repo
import pytest

from vibe.app_server._effect_models import FileEditEffectDetail, ShellEffectDetail
from vibe.app_server._uncommitted_turn import (
    TreeSnapshot,
    UncommittedTurnFlag,
    UncommittedTurns,
    judge_turn,
    parse_porcelain,
    probe_tree,
)
from vibe.app_server.models import (
    CompletedEffectState,
    IdleSessionStatus,
    PublicEffectEntry,
    PublicEntryGenerationStatus,
    PublicSession,
    UncommittedTurn,
)
from vibe.app_server.protocol import HistoryEntryAddedParams
from vibe.utils.tool_presentation import EffectCallDisplay, EffectResultDisplay

SESSION_ID = "s1"


def _snapshot(head: str, entries: set[tuple[str, str]]) -> TreeSnapshot:
    return TreeSnapshot(head, frozenset(entries))


def _effect_entry(detail: object) -> PublicEffectEntry:
    return PublicEffectEntry(
        id="effect-1",
        session_id=SESSION_ID,
        created_at=0,
        updated_at=0,
        generation_status=PublicEntryGenerationStatus.COMPLETED,
        title="effect",
        detail=detail,  # type: ignore[arg-type]
        state=CompletedEffectState(
            output=None,
            output_text="",
            display=EffectResultDisplay(success=True, message="done"),
        ),
    )


def _entry_added(entry: PublicEffectEntry) -> HistoryEntryAddedParams:
    return HistoryEntryAddedParams(
        event_id=1, session_id=SESSION_ID, emitted_at=0, entry=entry
    )


def _file_edit_params() -> HistoryEntryAddedParams:
    return _entry_added(
        _effect_entry(
            FileEditEffectDetail(
                tool_name="edit",
                display=EffectCallDisplay(summary="edit a.txt", statusText="editing"),
            )
        )
    )


def _shell_params() -> HistoryEntryAddedParams:
    return _entry_added(
        _effect_entry(
            ShellEffectDetail(
                tool_name="bash",
                display=EffectCallDisplay(summary="bash: ls", statusText="running"),
            )
        )
    )


# --- porcelain parsing -------------------------------------------------


def test_parse_porcelain_reads_head_and_entries() -> None:
    text = (
        "# branch.oid abc123\0"
        "# branch.head main\0"
        "1 .M 160000 100644 100644 h1 h2 a.txt\0"
        "2 R. 100644 100644 100644 h1 h2 new.txt\0old.txt\0"
        "? untracked.txt\0"
        "u DD 000000 000000 000000 h1 h2 conflict.txt\0"
    )
    snap = parse_porcelain(text)
    assert snap is not None
    assert snap.head == "abc123"
    assert snap.entries == {
        ("a.txt", ".M"),
        ("new.txt", "R."),
        ("untracked.txt", "??"),
        ("conflict.txt", "DD"),
    }


def test_parse_porcelain_without_branch_oid_is_none() -> None:
    assert parse_porcelain("? a.txt\0") is None
    assert parse_porcelain("") is None


# --- judge -------------------------------------------------------------


def test_judge_returns_none_when_head_moved() -> None:
    before = _snapshot("h1", set())
    after = _snapshot("h2", {("a.txt", ".M")})
    assert judge_turn(before, after, edited=True) is None


def test_judge_returns_none_when_nothing_changed_and_no_edit() -> None:
    before = _snapshot("h1", {("a.txt", ".M")})
    after = _snapshot("h1", {("a.txt", ".M")})
    assert judge_turn(before, after, edited=False) is None


def test_judge_returns_none_when_tree_is_clean() -> None:
    before = _snapshot("h1", set())
    after = _snapshot("h1", set())
    assert judge_turn(before, after, edited=True) is None


def test_judge_counts_modified_and_untracked() -> None:
    before = _snapshot("h1", set())
    after = _snapshot("h1", {("a.txt", ".M"), ("b.txt", "M."), ("n.txt", "??")})
    assert judge_turn(before, after, edited=True) == UncommittedTurn(
        modified=2, untracked=1
    )
    # Entries changed without an edit effect still flag.
    assert judge_turn(before, after, edited=False) == UncommittedTurn(
        modified=2, untracked=1
    )


def test_judge_returns_none_when_a_probe_failed() -> None:
    assert judge_turn(None, _snapshot("h1", set()), edited=True) is None
    assert judge_turn(_snapshot("h1", set()), None, edited=True) is None


# --- store -------------------------------------------------------------


def test_store_publishes_clears_and_skips_unchanged() -> None:
    store = UncommittedTurns()
    assert store.flag_for(SESSION_ID) is None
    flag = UncommittedTurn(modified=1, untracked=0)
    store.publish(SESSION_ID, flag)
    assert store.flag_for(SESSION_ID) == flag
    store.publish(SESSION_ID, flag)
    assert store.flag_for(SESSION_ID) == flag
    store.publish(SESSION_ID, None)
    assert store.flag_for(SESSION_ID) is None


# --- watcher -----------------------------------------------------------


@pytest.mark.asyncio
async def test_watcher_flags_an_uncommitted_turn() -> None:
    store = UncommittedTurns()
    snapshots = iter([
        _snapshot("h1", set()),
        _snapshot("h1", {("a.txt", ".M"), ("n.txt", "??")}),
    ])

    async def probe(cwd: str) -> TreeSnapshot | None:
        return next(snapshots)

    flag = UncommittedTurnFlag(store, probe=probe)
    flag.retarget(SESSION_ID, "/repo", enabled=True)
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    flag.observe("turn/started", None)
    flag.observe("history/entryAdded", _file_edit_params())
    flag.observe("turn/completed", None)
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    await flag.stop()
    assert store.flag_for(SESSION_ID) == UncommittedTurn(modified=1, untracked=1)


@pytest.mark.asyncio
async def test_watcher_clears_the_flag_when_the_turn_commits() -> None:
    store = UncommittedTurns()
    snapshots = iter([_snapshot("h1", {("a.txt", ".M")}), _snapshot("h2", set())])

    async def probe(cwd: str) -> TreeSnapshot | None:
        return next(snapshots)

    flag = UncommittedTurnFlag(store, probe=probe)
    flag.retarget(SESSION_ID, "/repo", enabled=True)
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    flag.observe("turn/started", None)
    flag.observe("history/entryAdded", _file_edit_params())
    flag.observe("turn/completed", None)
    await flag.stop()
    assert store.flag_for(SESSION_ID) is None


@pytest.mark.asyncio
async def test_watcher_ignores_non_edit_effects() -> None:
    store = UncommittedTurns()
    snapshots = iter([_snapshot("h1", set()), _snapshot("h1", set())])

    async def probe(cwd: str) -> TreeSnapshot | None:
        return next(snapshots)

    flag = UncommittedTurnFlag(store, probe=probe)
    flag.retarget(SESSION_ID, "/repo", enabled=True)
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    flag.observe("turn/started", None)
    flag.observe("history/entryAdded", _shell_params())
    flag.observe("turn/completed", None)
    await flag.stop()
    assert store.flag_for(SESSION_ID) is None


@pytest.mark.asyncio
async def test_watcher_clears_the_flag_on_the_next_turn_start() -> None:
    store = UncommittedTurns()
    store.publish(SESSION_ID, UncommittedTurn(modified=2, untracked=0))
    flag = UncommittedTurnFlag(store, probe=lambda cwd: asyncio.sleep(0, None))
    flag.retarget(SESSION_ID, "/repo", enabled=True)
    flag.observe("turn/started", None)
    await flag.stop()
    assert store.flag_for(SESSION_ID) is None


@pytest.mark.asyncio
async def test_watcher_disabled_means_no_probe() -> None:
    store = UncommittedTurns()
    calls = 0

    async def probe(cwd: str) -> TreeSnapshot | None:
        nonlocal calls
        calls += 1
        return _snapshot("h1", set())

    flag = UncommittedTurnFlag(store, probe=probe)
    flag.retarget(SESSION_ID, "/repo", enabled=False)
    flag.observe("turn/started", None)
    flag.observe("history/entryAdded", _file_edit_params())
    flag.observe("turn/completed", None)
    await flag.stop()
    assert calls == 0
    assert store.flag_for(SESSION_ID) is None


@pytest.mark.asyncio
async def test_queued_turn_cancels_the_judge_and_the_next_covers_both() -> None:
    store = UncommittedTurns()
    release = asyncio.Event()
    calls = 0

    async def probe(cwd: str) -> TreeSnapshot | None:
        nonlocal calls
        calls += 1
        if calls == 1:
            return _snapshot("h1", set())
        if calls == 2:
            await release.wait()
            return _snapshot("h1", {("a.txt", ".M")})
        return _snapshot("h1", {("a.txt", ".M"), ("n.txt", "??")})

    flag = UncommittedTurnFlag(store, probe=probe)
    flag.retarget(SESSION_ID, "/repo", enabled=True)
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    flag.observe("turn/started", None)
    flag.observe("history/entryAdded", _file_edit_params())
    flag.observe("turn/completed", None)
    # A queued turn starts while the judge waits on its probe.
    await asyncio.sleep(0)
    flag.observe("turn/started", None)
    flag.observe("turn/completed", None)
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    release.set()
    await flag.stop()
    assert calls == 3
    assert store.flag_for(SESSION_ID) == UncommittedTurn(modified=1, untracked=1)


# --- probe against a real repository ------------------------------------


def test_probe_tree_reads_a_real_repository(tmp_path: Path) -> None:
    actor = Actor("test", "test@example.com")
    repo = Repo.init(tmp_path)
    (tmp_path / "a.txt").write_text("one\n", encoding="utf-8")
    repo.index.add(["a.txt"])
    repo.index.commit("init", author=actor, committer=actor)
    (tmp_path / "a.txt").write_text("two\n", encoding="utf-8")
    (tmp_path / "new.txt").write_text("n\n", encoding="utf-8")
    snap = probe_tree(str(tmp_path))
    assert snap is not None
    assert snap.head == repo.head.commit.hexsha
    assert ("a.txt", ".M") in snap.entries
    assert ("new.txt", "??") in snap.entries


def test_probe_tree_outside_a_repository_is_none(tmp_path: Path) -> None:
    assert probe_tree(str(tmp_path)) is None


# --- row field ----------------------------------------------------------


def test_session_row_carries_the_flag_and_omits_it_when_none() -> None:
    base = dict(id=SESSION_ID, status=IdleSessionStatus(), created_at=0, updated_at=0)
    row = PublicSession(**base)  # type: ignore[arg-type]
    assert row.uncommitted is None
    assert "uncommitted" not in row.model_dump(mode="json", by_alias=True)
    flagged = PublicSession(
        **base,
        uncommitted=UncommittedTurn(modified=2, untracked=1),  # type: ignore[arg-type]
    )
    dumped = flagged.model_dump(mode="json", by_alias=True)
    assert dumped["uncommitted"] == {"modified": 2, "untracked": 1}
