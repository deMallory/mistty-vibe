"""One reader call per turn end, fired detached.

post_agent is the turn end. The hook loads the config; with no url it says off
once per session and spawns nothing. Otherwise it hands the session, the folder
and the clock to lib/worker.py in a detached process and returns at once, so
nothing waits on the call. stdout is empty on every path, because the reader
records and never answers.

A broken reader must never block a turn: every error exits 0 with no output and
the traceback goes to stderr. The installed folder is digested, so no bytecode is
written.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import time
import traceback

sys.dont_write_bytecode = True

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_shared"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import config
from store_root import safe_token, store_root
from vibe_hook import parent_session_id, project_dir, read_event

STORE_NAME = "mistty-reader"
POINT = "post_agent"
CLOCK_ENV = "MISTTY_READER_NOW_MS"
DIR_MODE = 0o700
OFF_NOTICE = (
    "reader off: no endpoint configured (set MISTTY_READER_URL or add url to {path})"
)


def clock_ms() -> int:
    """Wall clock by default; a replay fixture pins it through CLOCK_ENV."""
    raw = os.environ.get(CLOCK_ENV)
    if raw and raw.isdigit():
        return int(raw)
    return int(time.time() * 1000)


def say_off_once(store: Path, session_id: str) -> None:
    """One stderr line per session, and a marker so the next turn is silent."""
    marker = store / "off" / f"{safe_token(session_id)}.txt"
    if marker.exists():
        return
    try:
        marker.parent.mkdir(parents=True, mode=DIR_MODE, exist_ok=True)
        marker.write_text("off\n", encoding="utf-8")
    except OSError:
        pass
    print(OFF_NOTICE.format(path=store / "config.json"), file=sys.stderr)


def spawn(session_id: str, cwd: str, now_ms: int) -> None:
    """Start the worker in its own session and hand it one payload."""
    worker = Path(__file__).resolve().parent.parent / "lib" / "worker.py"
    process = subprocess.Popen(
        [sys.executable, str(worker)],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    payload = {"session_id": session_id, "cwd": cwd, "now_ms": now_ms}
    try:
        if process.stdin is not None:
            process.stdin.write(json.dumps(payload).encode("utf-8"))
            process.stdin.close()
    except (BrokenPipeError, OSError):
        return


def main() -> None:
    event = read_event()
    if event.get("hook_event_name") != POINT:
        return
    if parent_session_id(event) is not None:
        return
    session_id = event.get("session_id")
    if not isinstance(session_id, str) or not session_id:
        return
    store = store_root(STORE_NAME)
    if config.load_config(store) is None:
        say_off_once(store, session_id)
        return
    folder = project_dir(event)
    spawn(session_id, str(folder) if folder is not None else "", clock_ms())


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
