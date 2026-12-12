# mistty-orchestration-guard

Enforces the orchestration rules a hook can decide: K1 pane-index steers, K2 OS /tmp writes, K3 the silent-worker nudge cap, K9 orchestrator source edits, and secret reads are denied in pre_tool; K4 stale handover, K6 gh network fallback and K7 the model roster warn. One `rules/rules.json` drives the MISTTy hooks and the Claude Code wrapper. State and the audit log live in `~/.vibe/mistty-hub/mistty-orchestration-guard/`.

The plugin ships with Vibe, so a new session lists it; it ships off, so arm it by writing `{"enabled": true}` to `~/.vibe/mistty-hub/mistty-orchestration-guard/config.json` (or toggle the plugin from /plugins manage). Tag a session's role with `python3 ~/.vibe/plugins/mistty-orchestration-guard/bin/mistty-orchestration-guard role set <session-id> orchestrator`. Needs `python3` on the PATH. Examples: [EXAMPLES.md](EXAMPLES.md).

Unofficial community project: not affiliated with or endorsed by Mistral AI. The Mistral name, trademarks and logos are the property of Mistral AI.
