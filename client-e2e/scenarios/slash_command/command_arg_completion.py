"""`/mcp ` completes its subcommands from the server's value lists (MTY-1245)."""

from __future__ import annotations

from e2e.app_server.scenario import Timeline, take_snapshot

request_methods = {"input/resources/read"}

handshake = {
    "input/resources/read": {
        "sessions": [],
        "agents": [],
        "skills": [],
        "tools": [],
        "commands": [
            {
                "aliases": ["/mcp", "/connectors"],
                "arguments": [
                    {
                        "name": "subcommand",
                        "values": "mcpSubcommands",
                        "description": "add <url>, status, login <alias>, logout <alias>",
                    }
                ],
            },
            {
                "aliases": ["/raw"],
                "arguments": [
                    {"name": "mode", "values": "rawModes", "description": "on or off"}
                ],
            },
            {
                "aliases": ["/goal"],
                "arguments": [
                    {
                        "name": "action",
                        "values": "goalActions",
                        "description": "edit, pause, resume, clear",
                    }
                ],
            },
        ],
        "valueLists": {
            "mcpSubcommands": ["add", "status", "login", "logout"],
            "rawModes": ["on", "off"],
            "goalActions": ["edit", "pause", "resume", "clear"],
        },
    }
}

timeline: Timeline = [
    "/mcp ",
    take_snapshot(),
    "lo",
    take_snapshot(),
    "\t",
    take_snapshot(),
]

# The popup offered all four subcommands, filtered to the "lo" pair, and Tab
# accepted the highlighted one into the argument slot.
screen_contains = ("mcp login",)
