"""`/talk` with nothing running explains the hold instead of sending anything."""

from __future__ import annotations

from e2e.app_server.scenario import Timeline

timeline: Timeline = ["/talk\r"]

screen_contains = ("Nothing is running", "/talk holds a busy turn")
