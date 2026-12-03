"""`/raw ` completes on/off from the server's value list and Tab accepts it."""

from __future__ import annotations

from e2e.app_server.scenario import Timeline, take_snapshot

request_methods = {"input/resources/read"}

handshake = {
    "input/resources/read": {
        "sessions": [],
        "commands": [
            {
                "aliases": ["/raw"],
                "arguments": [
                    {"name": "mode", "values": "rawModes", "description": "on or off"}
                ],
            }
        ],
        "valueLists": {"rawModes": ["on", "off"]},
    }
}

timeline: Timeline = ["/raw ", take_snapshot(), "\t", take_snapshot()]

screen_contains = ("raw on",)
