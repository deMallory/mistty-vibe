"""Per-session bookkeeping for retrieved rule blocks (MTY-1208, port of 2.x _injection.py).

The retrieval stays in ``retrieval.py``; this module holds what the hooks
agree on: which file tools inject rules and where their path argument sits,
the once-per-session always-on flag, and the once-per-path dedupe. Each hook
call is a fresh process, so the state lives in one JSON file per session
under the plugin's store folder, like the memory and checks plugins.
"""

from __future__ import annotations

from collections.abc import Mapping
import hashlib
import json
import os
from pathlib import Path
import re
import time
from typing import Any

from corpus import CORPUS_DIR

FILE_RULE_TOOLS: Mapping[str, tuple[str, ...]] = {
    "read_file": ("file_path", "path"),
    "write_file": ("file_path", "path"),
    "edit": ("file_path", "path"),
}

STALE_SECONDS = 30 * 24 * 3600
_SAFE = re.compile(r"[^A-Za-z0-9_.-]")


def file_rule_path(tool_name: str, arguments: object) -> str | None:
    """The path a file tool call names, or ``None`` for any other call."""
    keys = FILE_RULE_TOOLS.get(tool_name)
    if keys is None:
        return None
    for key in keys:
        value = (
            arguments.get(key)
            if isinstance(arguments, Mapping)
            else getattr(arguments, key, None)
        )
        if isinstance(value, str) and value:
            return value
    return None


class RuleInjectionState:
    """What one session has already received, file-backed across hook calls."""

    def __init__(self, path: Path) -> None:
        self._path = path
        data = self._load()
        self.always_on_spent: bool = bool(data.get("always_on_spent"))
        self._paths: set[str] = {
            p for p in data.get("paths") or [] if isinstance(p, str)
        }

    def _load(self) -> dict[str, Any]:
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def path_pending(self, path: str) -> bool:
        return path not in self._paths

    def mark_path(self, path: str) -> None:
        self._paths.add(path)

    def save(self) -> None:
        """Write the state atomically; prune session files untouched 30 days."""
        self._path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(
                {"always_on_spent": self.always_on_spent, "paths": sorted(self._paths)}
            ),
            encoding="utf-8",
        )
        tmp.replace(self._path)
        cutoff = time.time() - STALE_SECONDS
        for old in self._path.parent.glob("*.json"):
            try:
                if old != self._path and old.stat().st_mtime < cutoff:
                    old.unlink()
            except OSError:
                pass


def session_state_path(store: Path, session_id: str) -> Path:
    return store / "sessions" / f"{_SAFE.sub('_', session_id)}.json"


def corpus_record_path(store: Path, session_id: str) -> Path:
    """Where a session's corpus path is kept; mistty-enforcer reads it there.

    Each version of this plugin installs as its own package, so only the
    session knows which copy it loaded. The name is a hash both plugins
    compute the same way.
    """
    digest = hashlib.sha256(session_id.encode("utf-8")).hexdigest()[:32]
    return store / "corpus" / f"{digest}.txt"


def record_corpus(store: Path, session_id: str) -> None:
    """Keep the corpus this session loaded; a no-op when it is already kept."""
    path = corpus_record_path(store, session_id)
    text = str(CORPUS_DIR)
    try:
        if path.read_text(encoding="utf-8") == text:
            # Pruning goes by mtime: a session still running keeps its record.
            os.utime(path)
            return
    except OSError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    staging = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    staging.write_text(text, encoding="utf-8")
    staging.replace(path)
    cutoff = time.time() - STALE_SECONDS
    for old in path.parent.glob("*.txt"):
        try:
            if old != path and old.stat().st_mtime < cutoff:
                old.unlink()
        except OSError:
            pass
