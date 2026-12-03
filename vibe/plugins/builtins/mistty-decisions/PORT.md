# mistty-decisions: port from 2.x

| 2.x part | 3.1.4 | Kept or lost |
| --- | --- | --- |
| `decision_log` tool, its arguments, error texts and description | Stdio MCP server, `mcp/server.py` | Kept; the description is word for word |
| Store: `next_id`, lines, trim past 200 settled, field cuts, corrupt file kept as `.bad` | `lib/decision_store.py` | Kept; stored under `~/.vibe/mistty-hub/decisions/`, not the session folder |
| A child's line goes to its root's store | `pre_agent` hook writes `roots.json`; each child runs its own server | Kept |
| Ratify, reverse, ratify all, list with 50 open and 20 settled | `bin/decisions.py` | Kept; terminal only |
| Undo turn queued at the next idle | `pre_agent` context on your next message | Changed: a plugin cannot start a turn |
| Harness lines for calls that ran on a grant or allowlist | none | Lost: no hook sees which approval let a call run |
| Live open count on the TUI and the governance feed | none | Lost: a plugin cannot draw in the TUI |
| Ratify and reverse from a granted peer, and `/mistty decision` | none | Lost: no slash commands for plugins |
| Store carried across a legacy fork rewind | none | Lost: 3.1.4 has no legacy backend |
