"""A narrow terminal keeps both gauges side by side on the bar's context row."""

from __future__ import annotations

from e2e.app_server.scenario import Timeline, resize, take_snapshot
from scenarios.footer.usage_gauge import handshake as handshake

timeline: Timeline = [resize(40, 36), take_snapshot()]
screen_contains = ("ctx        0/600k   usage ██▍    40%",)
