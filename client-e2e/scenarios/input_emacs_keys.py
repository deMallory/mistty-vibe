"""Emacs Ctrl+N moves down a composer line and Ctrl+B / Ctrl+F by one character; Ctrl+P is the command palette, so Up goes up."""

from __future__ import annotations

from e2e.app_server.scenario import Timeline

_UP = "\x1b[A"
_CTRL_N = "\x0e"
_CTRL_F = "\x06"
_CTRL_B = "\x02"

timeline: Timeline = [
    "abcd\nefghij",
    _UP + _CTRL_B + _CTRL_B + "|",
    _CTRL_N + _CTRL_F + "^",
]
screen_contains = ("ab|cd", "efgh^ij")
