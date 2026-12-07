"""Recall: add the memory records that match the user's message as context.

Runs on pre_agent in main sessions. The repo's and the user's global records
are ranked against the prompt with BM25, and the best few go to the model as
additional context after the message. That context stays in the conversation,
so a record given once in a session is not given again: the hashes already
sent are kept per session under the memory folder.

A broken recall must never block a turn: every error exits 0 with no output.
"""

from __future__ import annotations

from contextlib import suppress
import json
from pathlib import Path
import re
import sys
import time
import traceback

# Vibe digests the installed folder; a __pycache__ written into it breaks the pin.
sys.dont_write_bytecode = True

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_shared"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

from config_tables import config_table
from memory_store import SESSIONS_DIR, Store, memory_root, recall_text
from vibe_hook import parent_session_id, project_dir, read_event, respond

PLUGIN_NAME = "mistty-memory"
# The config.toml table this plugin owns, restoring MISTTy 2.x: `enabled` puts
# recall on or off. A config that sets no table keeps recall on, as it is.
MEMORY_TABLE = "memory"

_SAFE = re.compile(r"[^A-Za-z0-9_.-]")


def recall_enabled() -> bool:
    """Whether config.toml asks for recall; a value that is no boolean leaves it on."""
    return config_table(PLUGIN_NAME, MEMORY_TABLE).get("enabled") is not False


def sent_path(session_id: str) -> Path:
    return memory_root() / SESSIONS_DIR / f"{_SAFE.sub('_', session_id)}.json"


def load_sent(path: Path) -> set[str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    return {h for h in data if isinstance(h, str)} if isinstance(data, list) else set()


def save_sent(path: Path, hashes: set[str]) -> None:
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(sorted(hashes)), encoding="utf-8")
    tmp.replace(path)
    prune_stale(path.parent, path)


STALE_SECONDS = 30 * 24 * 3600


def prune_stale(folder: Path, keep: Path) -> None:
    """One file per session would grow forever: drop those untouched for 30 days."""
    cutoff = time.time() - STALE_SECONDS
    for old in folder.glob("*.json"):
        with suppress(OSError):
            if old != keep and old.stat().st_mtime < cutoff:
                old.unlink()


def main() -> None:
    event = read_event()
    if event.get("hook_event_name") != "pre_agent" or parent_session_id(event):
        return
    prompt = event.get("prompt")
    cwd = project_dir(event)
    if not isinstance(prompt, str) or not prompt.strip() or cwd is None:
        return
    if not recall_enabled():
        return
    records = (
        Store.for_scope("repo", cwd).current()
        + Store.for_scope("global", cwd).current()
    )
    session = event.get("session_id")
    path = sent_path(session) if isinstance(session, str) and session else None
    sent = load_sent(path) if path else set()
    text, hashes = recall_text(prompt, records, sent)
    if text is None:
        return
    if path:
        save_sent(path, sent | set(hashes))
    respond({"hook_specific_output": {"additional_context": text}})


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc(file=sys.stderr)
