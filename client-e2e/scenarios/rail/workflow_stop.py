"""The workflow dock's stop key stops the run; its row leaves on the next push."""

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

timeline: Timeline = [
    *_fixtures.SETUP,
    workflow_runs_updated(_run),
    # Six gated events: SETUP's four, the turn-start queue drain, and the push.
    {"release": 6},
    _fixtures.CTRL_X,
    "w",
    "s",
    # The stopped snapshot pins the list with the "stopped ship it" notice.
    take_snapshot("stopped"),
    # Esc closes the dock back to navigation mode; a second Esc returns to the prompt.
    _fixtures.ESCAPE,
    _fixtures.ESCAPE,
    # A second queued prompt releases the batch the poller's empty push rides on.
    "again\r",
    workflow_runs_updated(),
    {"release": 1},
]

# The empty push dropped the run; the window closed, so the record row shows.
screen_contains = ("stopped ship it",)
screen_excludes = ("ship it ·", "1 run")
