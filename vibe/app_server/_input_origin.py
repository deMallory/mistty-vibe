"""The origin row: who authored an input, and what it may do (ADR 0025, C-20).

An input arrives from the user or from a runtime, such as the HaaG governor. The
four fields say who wrote it and what the queue, the slash commands and a
shutdown may do with it. The value is internal: it never rides the wire in this
slice, so it carries no ``extra="forbid"`` and no camel alias.

``GOVERNOR_ORIGIN`` is the row a governor's word carries: a runtime wrote it, a
slash command in it is inert, a client cannot edit or remove it from the queue,
and a shutdown drops it with the session. A history entry carries that row as
its ``vibe.origin`` annotation, which is how the display names the word.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Final, Literal

from pydantic import JsonValue

from vibe.app_server._vibe_annotations import INPUT_ORIGIN

type InputAuthor = Literal["user", "runtime"]
type SlashPolicy = Literal["eligible", "inert"]
type QueuePolicy = Literal["member", "protected"]
type ShutdownPolicy = Literal["keep", "drop"]


@dataclass(frozen=True, slots=True)
class InputOrigin:
    """One input's author and the three policies that follow from it."""

    author: InputAuthor
    slash: SlashPolicy
    queue: QueuePolicy
    shutdown: ShutdownPolicy

    @property
    def is_governor(self) -> bool:
        """Whether a runtime authored it, which is what the projector names."""
        return self.author == "runtime"


USER_ORIGIN: Final = InputOrigin(
    author="user", slash="eligible", queue="member", shutdown="keep"
)
GOVERNOR_ORIGIN: Final = InputOrigin(
    author="runtime", slash="inert", queue="protected", shutdown="drop"
)
GOVERNOR_ANNOTATION: Final = "governor"
"""What a history entry carries in its ``vibe.origin`` annotation."""

# The origin of the request this task is dispatching, when a peer routed it
# here. The app server sets it for a peer-routed talk call, the only path into
# the talk hold (ADR 0033), so the backend gate and the record read the origin
# from the dispatch rather than from a wire field on the talk params.
_ROUTED_ORIGIN: ContextVar[InputOrigin | None] = ContextVar(
    "vibe_routed_origin", default=None
)


def routed_origin() -> InputOrigin | None:
    """The origin this dispatch arrived with; None for a client's own call."""
    return _ROUTED_ORIGIN.get()


@contextmanager
def dispatch_origin(origin: InputOrigin) -> Iterator[None]:
    """Mark every request this task dispatches for as long as the block runs."""
    token = _ROUTED_ORIGIN.set(origin)
    try:
        yield
    finally:
        _ROUTED_ORIGIN.reset(token)


def with_governor_origin(annotations: Mapping[str, JsonValue]) -> dict[str, JsonValue]:
    """``annotations`` plus the origin a governor's word carries."""
    return {**annotations, INPUT_ORIGIN: GOVERNOR_ANNOTATION}


def governor_origin(annotations: Mapping[str, JsonValue]) -> InputOrigin | None:
    """``GOVERNOR_ORIGIN`` when the entry carries it, else None."""
    if annotations.get(INPUT_ORIGIN) != GOVERNOR_ANNOTATION:
        return None
    return GOVERNOR_ORIGIN


__all__ = [
    "GOVERNOR_ANNOTATION",
    "GOVERNOR_ORIGIN",
    "USER_ORIGIN",
    "InputAuthor",
    "InputOrigin",
    "QueuePolicy",
    "ShutdownPolicy",
    "SlashPolicy",
    "dispatch_origin",
    "governor_origin",
    "routed_origin",
    "with_governor_origin",
]
