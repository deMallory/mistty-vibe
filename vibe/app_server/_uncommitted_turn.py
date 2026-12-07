"""Flags a turn that edits files and ends without a commit (MTY-1249).

The flag is peek metadata on the session row that ``session/list`` and
``session/read`` return: the app server computes it, clients only render it.
One bounded probe per turn end, read only through the sanitized git runner
(``vibe/core/git/repo.py``): a raw ``git status`` would run fsmonitor and
other repository config in a repository the user has not trusted. A cwd
outside a repository never spawns git. ``uncommitted_turn_flag_enabled =
false`` turns the probe off.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass
from pathlib import Path

from vibe.app_server._model import ProtocolModel
from vibe.app_server.models import PublicEffectEntry, UncommittedTurn
from vibe.app_server.protocol import HistoryEntryAddedParams
from vibe.core.git.errors import GitError
from vibe.core.git.repo import GitRepo
from vibe.core.trusted_folders import TrustedFoldersManager
from vibe.observability.logging import logger
from vibe.utils.tool_presentation import ToolEffectKind

_EDIT_KINDS = frozenset({ToolEffectKind.FILE_EDIT, ToolEffectKind.FILE_WRITE})

# The turn events the watcher judges from.
OBSERVED_METHODS = frozenset({"turn/started", "history/entryAdded", "turn/completed"})


@dataclass(frozen=True, slots=True)
class TreeSnapshot:
    """HEAD's oid and the porcelain entries, as ``(path, XY)`` pairs."""

    head: str
    entries: frozenset[tuple[str, str]]


type Probe = Callable[[str], Awaitable[TreeSnapshot | None]]
type FlagListener = Callable[[str, UncommittedTurn | None, TreeSnapshot | None], None]


def probe_tree(
    cwd: str, trust_store: TrustedFoldersManager | None = None
) -> TreeSnapshot | None:
    """One sanitized ``git status --porcelain=v2 --branch -z`` of ``cwd``."""
    try:
        with GitRepo.open(Path(cwd), trust_store=trust_store) as repo:
            porcelain = repo.tree_snapshot()
    except GitError:
        return None
    return parse_porcelain(porcelain)


def parse_porcelain(text: str) -> TreeSnapshot | None:
    head: str | None = None
    entries: set[tuple[str, str]] = set()
    records = iter(text.split("\0"))
    for record in records:
        if record.startswith("# branch.oid "):
            head = record.removeprefix("# branch.oid ")
        elif record.startswith("? "):
            entries.add((record[2:], "??"))
        elif record.startswith("1 "):
            fields = record.split(" ", 8)
            entries.add((fields[-1], fields[1]))
        elif record.startswith("2 "):
            fields = record.split(" ", 9)
            entries.add((fields[-1], fields[1]))
            # A rename's original path rides the next NUL-separated field.
            next(records, None)
        elif record.startswith("u "):
            fields = record.split(" ", 10)
            entries.add((fields[-1], fields[1]))
    return None if head is None else TreeSnapshot(head, frozenset(entries))


def judge_turn(
    before: TreeSnapshot | None, after: TreeSnapshot | None, *, edited: bool
) -> UncommittedTurn | None:
    """The flag for one turn, or None when it committed or changed nothing."""
    if before is None or after is None or after.head != before.head:
        return None
    if not after.entries or (not edited and after.entries == before.entries):
        return None
    untracked = sum(1 for _, status in after.entries if status == "??")
    return UncommittedTurn(modified=len(after.entries) - untracked, untracked=untracked)


class UncommittedTurns:
    """Every session's uncommitted flag, process-wide (ADR 0019).

    Written by the connection that owns a session's turn events, read when
    any connection builds a session row, so a peer sees the flag whichever
    channel hosts the session.
    """

    def __init__(self) -> None:
        self._flags: dict[str, UncommittedTurn] = {}

    def flag_for(self, session_id: str) -> UncommittedTurn | None:
        return self._flags.get(session_id)

    def publish(self, session_id: str, flag: UncommittedTurn | None) -> None:
        """Store one session's flag; None clears it, unchanged values skip."""
        if flag is None:
            self._flags.pop(session_id, None)
            return
        if self._flags.get(session_id) == flag:
            return
        self._flags[session_id] = flag


class UncommittedTurnFlag:
    """Watches one session's turns and publishes its flag into the store."""

    def __init__(
        self,
        store: UncommittedTurns,
        *,
        probe: Probe | None = None,
        on_flag: FlagListener | None = None,
    ) -> None:
        self._store = store
        self._injected_probe = probe
        # MTY-1249 slice 2: fired with each judged flag and its tree snapshot.
        self._on_flag = on_flag
        self._trust_store: TrustedFoldersManager | None = None
        # asyncio keeps only weak references to tasks.
        self._tasks: set[asyncio.Task[None]] = set()
        self._session_id: str | None = None
        self._cwd: str | None = None
        self._baseline: TreeSnapshot | None = None
        self._edited = False
        self._judging_edited = False

    @property
    def watched(self) -> str | None:
        return self._session_id

    async def _probe(self, cwd: str) -> TreeSnapshot | None:
        if self._injected_probe is not None:
            return await self._injected_probe(cwd)
        return await asyncio.to_thread(probe_tree, cwd, self._trust_store)

    def retarget(
        self,
        session_id: str,
        cwd: str | None,
        *,
        enabled: bool,
        trust_store: TrustedFoldersManager | None = None,
    ) -> None:
        self._trust_store = trust_store
        if session_id == self._session_id and self._cwd == (cwd if enabled else None):
            return
        self._cancel()
        self._session_id = session_id
        self._cwd = cwd if enabled else None
        self._baseline = None
        self._edited = False
        self._judging_edited = False
        self._store.publish(session_id, None)
        if self._cwd is not None:
            self._spawn(self._record_baseline(session_id, self._cwd))

    def observe(self, method: str, params: ProtocolModel | None) -> None:
        if self._session_id is None or self._cwd is None:
            return
        if method == "turn/started":
            # A queued turn cut the last judge short: keep the baseline and
            # its edits, so the next judge covers both turns.
            self._edited = self._judging_edited if self._cancel() else False
            self._judging_edited = False
            self._store.publish(self._session_id, None)
        elif method == "history/entryAdded":
            if (
                isinstance(params, HistoryEntryAddedParams)
                and isinstance(params.entry, PublicEffectEntry)
                and params.entry.detail.kind in _EDIT_KINDS
            ):
                self._edited = True
        elif method == "turn/completed":
            self._judging_edited, self._edited = self._edited, False
            cwd, session_id = self._cwd, self._session_id
            self._spawn(self._judge(session_id, cwd, edited=self._judging_edited))

    async def stop(self) -> None:
        tasks = list(self._tasks)
        self._cancel()
        self._session_id = None
        self._cwd = None
        if tasks:
            await asyncio.wait(tasks)

    def _cancel(self) -> bool:
        cancelled = bool(self._tasks)
        for task in self._tasks:
            task.cancel()
        self._tasks.clear()
        return cancelled

    def _spawn(self, coro: Coroutine[object, object, None]) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._finished)

    def _finished(self, task: asyncio.Task[None]) -> None:
        self._tasks.discard(task)
        if not task.cancelled() and task.exception() is not None:
            logger.warning("uncommitted turn probe failed", exc_info=task.exception())

    async def _record_baseline(self, session_id: str, cwd: str) -> None:
        snapshot = await self._probe(cwd)
        if session_id == self._session_id:
            self._baseline = snapshot

    async def _judge(self, session_id: str, cwd: str, *, edited: bool) -> None:
        snapshot = await self._probe(cwd)
        if session_id != self._session_id:
            return
        baseline, self._baseline = self._baseline, snapshot
        flag = judge_turn(baseline, snapshot, edited=edited)
        self._store.publish(session_id, flag)
        if self._on_flag is not None:
            self._on_flag(session_id, flag, snapshot)
