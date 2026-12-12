"""Enter on a partial `/help` prefix completes and runs it, then records the builtin command use."""

from __future__ import annotations

from e2e.app_server.scenario import Timeline

request_methods = {"telemetry/record"}
# The help list outgrows the screen, so only its tail is checked: `/copy` and
# `/help` have scrolled away with the taller bottom bar, and `/leanstall` with
# the extra `/usage` and `/tools` rows.
screen_contains = (
    "/log-level: Change the log level for this terminal, or save it in config.toml for new terminals.",
    "/whoami: Display the Mistral signed-in user",
)

timeline: Timeline = ["/hel", "\r"]  # typos:disable-line
