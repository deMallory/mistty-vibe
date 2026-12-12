"""The ``internal_tools/*`` API: the server's internal tool modules (MTY-1253).

The ``/tools`` hub renders what ``internal_tools/read`` returns, so a new
module needs no client change. This controller owns the RPC family (ADR
0018): one method, validated params, a required session, and a file read
that runs off the event loop, as the 2.x dispatch did.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from vibe.app_server._dispatch import RequestFailure, method_not_found
from vibe.app_server._internal_tools_memory import (
    default_vibe_home,
    memory_read_response,
)
from vibe.app_server._model import ProtocolModel, validate_wire
from vibe.app_server.protocol import (
    InternalToolsReadParams,
    InternalToolsReadResponse,
    ProtocolErrorCode,
)
from vibe.utils.session_environment import fallback_cwd

__all__ = ["INTERNAL_TOOLS_METHODS", "InternalToolsController"]

INTERNAL_TOOLS_METHODS = frozenset({"internal_tools/read"})

type ReadModules = Callable[[Path, Path], InternalToolsReadResponse]


class InternalToolsController:
    def __init__(
        self,
        *,
        # The client-sent folder on a shared server, the process's own only
        # on a private one: never a raw ``Path.cwd`` read (upstream invariant,
        # tests/app_server/test_no_process_cwd.py).
        cwd: Callable[[], Path] = fallback_cwd,
        vibe_home: Callable[[], Path] = default_vibe_home,
        read_modules: ReadModules = memory_read_response,
    ) -> None:
        self._cwd = cwd
        self._vibe_home = vibe_home
        self._read_modules = read_modules

    async def dispatch(
        self,
        method: str,
        raw_params: dict[str, Any],
        *,
        attached_session_id: str | None,
    ) -> ProtocolModel:
        try:
            match method:
                case "internal_tools/read":
                    return await self._read(
                        validate_wire(InternalToolsReadParams, raw_params),
                        attached_session_id,
                    )
                case _:
                    raise method_not_found(method)
        except ValidationError as exc:
            raise RequestFailure(ProtocolErrorCode.INVALID_PARAMS, str(exc)) from exc

    async def _read(
        self, params: InternalToolsReadParams, attached_session_id: str | None
    ) -> InternalToolsReadResponse:
        if attached_session_id is None or params.session_id != attached_session_id:
            raise RequestFailure(
                ProtocolErrorCode.NOT_FOUND, f"Session not found: {params.session_id}"
            )
        # The read touches files, so it runs off the event loop.
        return await asyncio.to_thread(
            self._read_modules, self._vibe_home(), self._cwd()
        )
