"""/plugins manage lists installed plugins, Space turns one on and reloads, a locked one refuses."""

from __future__ import annotations

from e2e.app_server.plugins import MANAGE_METHODS, catalog, entry, local, sample_plugins
from e2e.app_server.scenario import Timeline, take_snapshot

_PINNED = sample_plugins()
_RELOADED = [*_PINNED, entry("docs-extra", "1234567890abcdef1234567890abcdef")]

handshake = {
    "plugins/local/list": {
        "plugins": [
            local("devtools"),
            local("docs-extra", enabled=False),
            local("vibe", required=True, scope="builtin"),
            local("team", enabled=False, locked=True, scope="project"),
        ]
    },
    "plugins/local/setEnabled": {"plugin": local("docs-extra"), "turnedOff": []},
    "plugin_catalog/read": [catalog(_PINNED), catalog(_RELOADED)],
    "plugin/reload": {},
}
request_methods = MANAGE_METHODS

timeline: Timeline = ["/plugins manage\r", take_snapshot(), "j", " ", "jj", " "]

screen_contains = (
    "Manage plugins · 3 of 4 on",
    "Plugins reloaded",
    "docs-extra",
    "team is fixed by another config layer",
)
