# mistty-watcher

Builds a session card on every turn from the session store, one bounded git probe and the `mistty-ledger` state, and injects it as `pre_agent` context with the ledger's latest entry as a recap line. Raises one notice per episode, as a hook `system_message`, for four conditions: a turn that ended with uncommitted work, an ask unanswered for ten minutes, a wait open for ten minutes, and a ledger active with no new entry for two turns. Every notice is one line in `~/.vibe/mistty-hub/mistty-watcher/incidents.jsonl`, every injected recap is one more line with condition `recap`, and one argv list runs as your phone channel when you name it.

Config lives in `~/.vibe/mistty-hub/mistty-watcher/config.json`: `phone_command` (an argv list, empty by default, so record only), `phone_timeout_s`, `waiting_minutes`, `silent_ledger_turns` and `phone_budget_per_hour`. The notice line is appended to `phone_command` as its last argument; no shell is ever used.

Install from the hub root: `python3 scripts/install.py mistty-watcher`, then start a new session. Needs `python3` and `git` on the PATH. The nine playbook rules ship as the `watcher-playbook` skill. Examples: [EXAMPLES.md](EXAMPLES.md).

Unofficial community project: not affiliated with or endorsed by Mistral AI. The Mistral name, trademarks and logos are the property of Mistral AI.
