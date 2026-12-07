"""`/tools` from home opens the hub; enter opens a module, the pantry last, down to the banner-cat, braille-grid, copy-wave and markdown-leaf leaves (MTY-1253)."""

from __future__ import annotations

from pathlib import Path

from e2e.app_server.scenario import Timeline, take_snapshot

# A fixed shallow `/tmp` path keeps any cwd row checkout-independent.
_DIR = Path("/tmp/vibe_e2e_fixtures/tools_hub")
_DIR.mkdir(parents=True, exist_ok=True)
client_args = ("--workdir", str(_DIR))

request_methods = {"internal_tools/read"}
handshake = {
    "internal_tools/read": {
        "modules": [
            {
                "title": "Memory",
                "summary": "rules current 47",
                "body": "Store now\n  rules current 47",
            }
        ]
    }
}

timeline: Timeline = [
    "/tools\r",
    take_snapshot(),
    "\r",
    take_snapshot(),
    "\x1b[D",
    "\x1b[B",
    "\r",
    take_snapshot(),
    "\x1b[B",
    "\x1b[B",
    take_snapshot(),
    "\x1b[B",
    "\x1b[B",
    take_snapshot(),
    "\x1b[B",
    "\x1b[B",
    "\x1b[B",
    "\x1b[B",
    "\x1b[B",
    "\x1b[B",
    take_snapshot(),
    "\x1b[B",
    "\x1b[B",
    "\x1b[B",
    "\x1b[B",
    "\x1b[B",
    "\x1b[B",
    "\x1b[B",
    "\x1b[B",
    "\x1b[B",
    take_snapshot(),
    "\x1b",
    take_snapshot(),
]
