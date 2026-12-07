"""Alt+G opens the statusline menu; Esc closes it (MTY-1252)."""

from __future__ import annotations

from pathlib import Path

from e2e.app_server.scenario import Timeline, take_snapshot

# A fixed shallow `/tmp` path keeps the menu's cwd row checkout-independent.
_DIR = Path("/tmp/vibe_e2e_fixtures/status_menu")
_DIR.mkdir(parents=True, exist_ok=True)
client_args = ("--workdir", str(_DIR))

# A terminal sends Alt+G as ESC g.
timeline: Timeline = ["\x1bg", take_snapshot(), "\x1b", take_snapshot()]
