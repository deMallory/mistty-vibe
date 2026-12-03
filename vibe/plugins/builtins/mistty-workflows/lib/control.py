from __future__ import annotations

import threading
import time

_ACTIONS = frozenset({"pause", "stop"})


class _LiveRun:
    def __init__(self, display_name: str) -> None:
        self.display_name = display_name
        self.request: str | None = None


class _RunControl:
    """Process-local pause and stop for a run the kernel is executing.

    A request is observed at the next host call. It is not written to the journal.
    """

    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._live: dict[str, _LiveRun] = {}
        self._settled: str | None = None
        self._editing: set[str] = set()

    def attach(self, run_id: str, display_name: str) -> None:
        with self._condition:
            if run_id in self._live:
                raise RuntimeError(f"workflow run is already live: {run_id}")
            if run_id in self._editing:
                raise RuntimeError(f"workflow run is being amended: {run_id}")
            self._live[run_id] = _LiveRun(display_name)

    def detach(self, run_id: str) -> None:
        with self._condition:
            if run_id in self._live:
                self._settled = run_id
            self._live.pop(run_id, None)
            self._condition.notify_all()

    def last_settled(self) -> str | None:
        with self._condition:
            return self._settled

    def request(self, run_id: str, action: str) -> bool:
        if action not in _ACTIONS:
            raise RuntimeError(f"unknown workflow control {action}")
        with self._condition:
            live = self._live.get(run_id)
            if live is None:
                return False
            live.request = action
            self._condition.notify_all()
            return True

    def wait_until_request(self, run_id: str, action: str, timeout: float) -> bool:
        """Block until run_id carries the pending action, or timeout passes.

        Returns False once the run is no longer live or the timeout expires,
        so a caller can order a release after request() without sleeping.
        """
        deadline = time.monotonic() + timeout
        with self._condition:
            while True:
                live = self._live.get(run_id)
                if live is not None and live.request == action:
                    return True
                if live is None or time.monotonic() >= deadline:
                    return False
                self._condition.wait(deadline - time.monotonic())

    def poll(self, run_id: str) -> str | None:
        with self._condition:
            live = self._live.get(run_id)
            if live is None or live.request is None:
                return None
            action = live.request
            live.request = None
            return action

    def pending(self, run_id: str) -> str | None:
        with self._condition:
            live = self._live.get(run_id)
            if live is None:
                return None
            return live.request

    def begin_edit(self, run_id: str) -> None:
        """Hold a settled run against attach while its script is swapped.

        Unlike attach and detach, the mark never touches the settled notice:
        an amend is not a run settling.
        """
        with self._condition:
            if run_id in self._live:
                raise RuntimeError(f"workflow run is already live: {run_id}")
            if run_id in self._editing:
                raise RuntimeError(f"workflow run is being amended: {run_id}")
            self._editing.add(run_id)

    def end_edit(self, run_id: str) -> None:
        with self._condition:
            self._editing.discard(run_id)

    def is_editing(self, run_id: str) -> bool:
        with self._condition:
            return run_id in self._editing

    def is_live(self, run_id: str) -> bool:
        with self._condition:
            return run_id in self._live

    def wait_until_idle(self, run_id: str, timeout: float | None = None) -> bool:
        """Block until run_id is no longer live; False if timeout passes first."""
        with self._condition:
            return self._condition.wait_for(
                lambda: run_id not in self._live, timeout=timeout
            )

    def live_id_for(self, token: str) -> str | None:
        with self._condition:
            if token in self._live:
                return token
            for run_id, live in self._live.items():
                if live.display_name == token:
                    return run_id
            return None

    def live_runs(self) -> list[tuple[str, str]]:
        """Return the live runs as (run_id, display_name), sorted by run id."""
        with self._condition:
            return sorted(
                (run_id, live.display_name) for run_id, live in self._live.items()
            )


run_control = _RunControl()
