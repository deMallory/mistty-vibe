from __future__ import annotations

from typing import Any, Protocol

from models import AgentRequest, AgentResult, ChildSnapshot


class WorkflowChildPort(Protocol):
    def start(self, request: AgentRequest) -> str: ...

    def wait(self, session_id: str) -> AgentResult:
        """Wait for a child this process started.

        Raises ``ChildCutShortSignal`` when a host stop ended the turn, so the
        attempt is abandoned rather than committed. ``follow_up`` does the same.
        """
        ...

    def follow_up(self, session_id: str, prompt: str) -> AgentResult:
        """Run one more turn of a child this process waited on, and wait for it.

        Usage, cost, and duration on the result cover the child session so
        far, first turn included, so the result replaces the earlier one.
        """
        ...

    def lookup(
        self, session_id: str, request: AgentRequest | None = None
    ) -> ChildSnapshot:
        """Report a child, re-attaching to it when this process did not start it.

        ``request`` is the one ``start`` was given, so a port that binds on
        re-attach resolves the same agent type and bounds.
        """
        ...

    def apply(self, session_id: str) -> dict[str, Any]: ...

    def interrupt(self, session_id: str) -> None:
        """Ask a running child to stop its turn, so its wait returns cancelled.

        A child that is unknown or already finished is left alone.
        """
        ...
