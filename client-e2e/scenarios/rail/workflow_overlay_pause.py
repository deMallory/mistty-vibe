"""The workflow overlay pauses the run; the answer shows as the notice line."""

from __future__ import annotations

from e2e.app_server.events import workflow_run, workflow_runs_updated
from e2e.app_server.scenario import Timeline, take_snapshot
from scenarios.rail import _fixtures

handshake = {
    **_fixtures.handshake,
    "workflows/runs/watch": {},
    "workflows/control": {"ok": True},
}

request_methods = {"workflows/runs/watch", "workflows/control"}

_run = workflow_run(
    "r-1", status="running", display_name="ship it", current_phase="publish"
)
_paused = workflow_run(
    "r-1", status="paused", display_name="ship it", current_phase="publish"
)

timeline: Timeline = [
    *_fixtures.SETUP,
    workflow_runs_updated(_run),
    # Six gated events: SETUP's four, the turn-start queue drain, and the push.
    {"release": 6},
    _fixtures.CTRL_X,
    "w",
    "\r",
    "p",
    # The paused snapshot pins the overlay with the "paused ship it" notice.
    take_snapshot("paused"),
    # Esc closes the overlay, then the dock back to navigation mode, then returns to the prompt.
    _fixtures.ESCAPE,
    _fixtures.ESCAPE,
    _fixtures.ESCAPE,
    # A second queued prompt releases the batch the poller's push rides on.
    "again\r",
    workflow_runs_updated(_paused),
    {"release": 1},
    _fixtures.CTRL_X,
    "w",
]

# The paused push flipped the row to paused and cleared the overlay notice.
screen_contains = ("ship it", "paused")
screen_excludes = ("ship it · running",)
