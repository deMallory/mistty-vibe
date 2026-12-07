"""Ctrl+P opens the palette over the server-served commands; Enter loads the pick (MTY-1252)."""

from __future__ import annotations

from e2e.app_server.scenario import Timeline, take_snapshot

request_methods = {"input/resources/read"}

handshake = {
    "input/resources/read": {
        "sessions": [],
        "agents": [],
        "skills": [{"name": "memory", "description": "Store a memory record"}],
        "tools": [],
        "commands": [
            {"aliases": ["/help"], "description": "Show help message"},
            {"aliases": ["/model"], "description": "Select active model"},
            {"aliases": ["/theme"], "description": "Select theme"},
        ],
        "valueLists": {},
    }
}

timeline: Timeline = [
    "\x10",
    take_snapshot(),
    "mod",
    take_snapshot(),
    "\r",
    take_snapshot(),
]

# The pick landed in the composer in slash mode: the mode glyph, then the name.
screen_contains = ("/ model",)
