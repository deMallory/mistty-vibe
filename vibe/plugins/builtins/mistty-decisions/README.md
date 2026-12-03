# mistty-decisions

A decision log. Before it acts on a call no human answered (an open choice, a rule conflict, a push or a merge, a migration), the model writes one line through the `mcp_decisions.decision_log` tool. A subagent's lines land in its root session's log, under `~/.vibe/mistty-hub/decisions/`.

You settle each line from your terminal: `python3 bin/decisions.py list [all]`, `ratify <id>|all [note]`, `reverse <id> [note]`; add `--session <id>` for a session other than the latest. A reversed line's undo request reaches the session with your next message.

Install from the hub root: `python3 scripts/install.py mistty-decisions`, then start a new session. Needs `python3` on the PATH; POSIX only. Tests: `python3 -m unittest discover tests` in this folder.

What this plugin kept and lost from 2.x: [PORT.md](PORT.md).

Unofficial community project: not affiliated with or endorsed by Mistral AI. The Mistral name, trademarks and logos are the property of Mistral AI.
