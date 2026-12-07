"""Pushes the attached root's decision log to a client that asked (MTY-1255).

A read-only port of the 2.x feed over the mistty-decisions plugin's on-disk
store: the app server never writes it, and nothing is pushed to a connection
that did not ask (ADR 0019). The plugin folder is vendored and pinned, so the
store's bounds and vocabulary are mirrored here; tests/app_server/
test_decisions_feed.py fails when the plugin changes its mind.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
import json
from pathlib import Path

from vibe.app_server._file_watch import awatch_rooted
from vibe.app_server._model import ProtocolModel
from vibe.app_server.protocol import DecisionsUpdatedParams, PublicDecisionLine
from vibe.core.paths import VIBE_HOME
from vibe.observability.logging import logger

DECISIONS_UPDATED = "session/decisionsUpdated"

# Mirrored from vibe/plugins/builtins/mistty-decisions/lib/decision_store.py.
STORE_NAME = "decisions.json"
ROOTS_NAME = "roots.json"
MAX_LINES = 200
SUMMARY_MAX = 120
FIELD_MAX = 200
EVIDENCE_MAX = 3
VIEW_OPEN_MAX = 50
VIEW_SETTLED_MAX = 20
KINDS = ("irreversible", "direction")
OPEN, RATIFIED, REVERSED = "open", "ratified", "reversed"
VERDICTS = (OPEN, RATIFIED, REVERSED)

type Send = Callable[[str, ProtocolModel], Awaitable[None]]

_DECISIONS_SUBPATH = ("mistty-hub", "decisions")


def decisions_root(home: Path) -> Path:
    return home.joinpath(*_DECISIONS_SUBPATH)


def safe_store_id(session_id: str) -> str | None:
    """The store folder name for a session or root id, or None when unsafe.

    A path separator or a dot-dot component must never reach the
    filesystem: an id holding one names a folder outside the decisions root.
    """
    if not session_id:
        return None
    parts = session_id.replace("\\", "/").split("/")
    if len(parts) > 1 or any(part in {"", ".", ".."} for part in parts):
        return None
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in session_id)


def load_roots(root: Path) -> dict[str, str]:
    try:
        raw = json.loads((root / ROOTS_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    return {str(key): str(value) for key, value in raw.items()}


def root_of(roots: dict[str, str], session_id: str) -> str:
    """The root id a session's decisions belong to, following roots.json."""
    seen: set[str] = set()
    current = session_id
    while current in roots and current not in seen:
        seen.add(current)
        current = roots[current]
    return current


def store_path_for(home: Path, session_id: str) -> Path | None:
    """The decision store file for a session, or None when no safe path exists.

    Both the session id and the resolved root id pass the safe-id guard.
    """
    if safe_store_id(session_id) is None:
        return None
    root = decisions_root(home)
    safe = safe_store_id(root_of(load_roots(root), session_id))
    if safe is None:
        return None
    return root / safe / STORE_NAME


def read_view(path: Path | None) -> tuple[int, list[PublicDecisionLine]]:
    """The store's (open count, bounded lines); a missing or damaged store
    reads empty.
    """
    if path is None:
        return 0, []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return 0, []
    except (OSError, ValueError):
        logger.warning("Could not read the decision store", exc_info=True)
        return 0, []
    raw_lines = raw.get("lines") if isinstance(raw, dict) else None
    if not isinstance(raw_lines, list):
        return 0, []
    lines = [
        line
        for raw_line in raw_lines[-MAX_LINES:]
        if (line := _wire_line(raw_line)) is not None
    ]
    open_lines = [line for line in lines if line.verdict == OPEN]
    settled = [line for line in lines if line.verdict != OPEN]
    view = [*open_lines[-VIEW_OPEN_MAX:], *settled[-VIEW_SETTLED_MAX:]]
    return len(open_lines), view


def _wire_line(raw: object) -> PublicDecisionLine | None:
    if not isinstance(raw, dict):
        return None
    kind = raw.get("kind")
    verdict = raw.get("verdict", OPEN)
    if kind not in KINDS or verdict not in VERDICTS:
        return None
    evidence = raw.get("evidence")
    return PublicDecisionLine(
        id=_text(raw.get("id")),
        session_id=_text(raw.get("session_id")),
        kind=str(kind),
        summary=_text(raw.get("summary"), SUMMARY_MAX),
        evidence=(
            [_text(item, FIELD_MAX) for item in evidence[:EVIDENCE_MAX]]
            if isinstance(evidence, list)
            else []
        ),
        rejected=_text(raw.get("rejected"), FIELD_MAX),
        undo=_text(raw.get("undo"), FIELD_MAX),
        author=_text(raw.get("author"), FIELD_MAX) or "model",
        # The 3.x plugin store keeps no hit count; the wire field stays at
        # its 2.x default.
        hits=1,
        created_at=_text(raw.get("created_at"), FIELD_MAX),
        verdict=str(verdict),
        verdict_note=_text(raw.get("verdict_note"), FIELD_MAX),
    )


def _text(value: object, bound: int = FIELD_MAX) -> str:
    return value[:bound] if isinstance(value, str) else ""


class DecisionsFeed:
    """One connection's ``session/decisions/watch`` subscription.

    The server runs :meth:`watch` as a task once the watch reply is out
    (ADR 0009), refreshes it at turn end, and cancels the task before
    stopping the feed at close. The first push always goes out, empty log
    included; later pushes go out only when the view changed.
    """

    def __init__(
        self, send: Send, *, home: Callable[[], Path] = lambda: VIBE_HOME.path
    ) -> None:
        self._send = send
        self._home = home
        self._lock = asyncio.Lock()
        self._session_id: str | None = None
        self._sent: DecisionsUpdatedParams | None = None

    async def watch(self, session_id: str) -> None:
        """Push the current view, then push on each change of the store file."""
        async with self._lock:
            self._session_id = session_id
            self._sent = None
            await self._push(force=True)
        await self._watch_files()

    async def refresh(self) -> None:
        """Re-read the store and push if the view changed (a turn end)."""
        async with self._lock:
            if self._session_id is not None:
                await self._push(force=False)

    def stop(self) -> None:
        self._session_id = None
        self._sent = None

    async def _watch_files(self) -> None:
        session_id = self._session_id
        if session_id is None:
            return
        home = self._home()
        root = decisions_root(home)

        def relevant(path: Path) -> bool:
            # Re-resolved on every batch so a roots.json remap is followed.
            store = store_path_for(home, session_id)
            return store is not None and (path == store or path == root / ROOTS_NAME)

        try:
            async for _batch in awatch_rooted(root, relevant=relevant):
                if session_id != self._session_id:
                    return
                await self.refresh()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning("Decisions watch stopped", exc_info=True)

    async def _push(self, *, force: bool) -> None:
        session_id = self._session_id
        if session_id is None:
            return
        path = await asyncio.to_thread(store_path_for, self._home(), session_id)
        open_count, lines = await asyncio.to_thread(read_view, path)
        params = DecisionsUpdatedParams(
            session_id=session_id, open=open_count, lines=lines
        )
        if not force and params == self._sent:
            return
        self._sent = params
        await self._send(DECISIONS_UPDATED, params)
