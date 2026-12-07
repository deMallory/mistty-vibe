"""A governor word steered into the running turn renders as a steer, not a new prompt."""

from __future__ import annotations

from e2e.app_server.events import (
    assistant_msg,
    bash,
    bash_started,
    turn_started,
    user_msg,
)
from e2e.app_server.scenario import Timeline, take_snapshot

# The governor steers on its own: no request is sent and nothing is queued.
_STEERED = user_msg("and the changelog?")
_STEERED["params"]["entry"]["source"] = "governor"

screen_contains = ("↳ and the changelog?",)
screen_excludes = ("> and the changelog?", "Queued")

# The running turn, then the governor's word joining it under the steer marker.
timeline: Timeline = [
    "update the flake\r",
    turn_started(),
    user_msg("update the flake"),
    assistant_msg("Reading the flake."),
    bash("rg fast-resume flake.nix", "ok"),
    bash_started("nh os build .", "running-build"),
    _STEERED,
    take_snapshot(),
]
