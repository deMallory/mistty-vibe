"""Ctrl+X, Down to the context gauge, Left back to the working directory in the bottom bar; Enter copies it."""

from __future__ import annotations

from e2e.app_server.scenario import Timeline

_CTRL_X = "\x18"
_DOWN = "\x1b[B"
_LEFT = "\x1b[D"

# The bar stacks the cwd above the gauge: Down reaches the cwd, then the gauge, and Left hops back to the cwd.
timeline: Timeline = [_CTRL_X, _DOWN, _DOWN, _LEFT, "\r"]
screen_contains = ("Copied",)
