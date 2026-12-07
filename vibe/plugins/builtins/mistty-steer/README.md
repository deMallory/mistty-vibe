# mistty-steer

A steer is a `send_to_session` call with `delivery: queue`: the word that joins another session at its next tool boundary. This plugin requires a live, revocable grant for it. With a grant the steer passes and the app server delivers it; without one the call is refused before it leaves the session and the attempt is recorded.

State lives in `~/.vibe/mistty-hub/mistty-steer/`: `grants.json` (one record per target session, eight hours from the grant, a second grant replaces the first) and `steers.jsonl` (one line per attempt and per grant change, with the grant, the step and the outcome). A grant keys on the session id, so a successor session holds nothing.

You run the grant yourself, in your own terminal: `python3 ~/.vibe/plugins/mistty-steer/bin/mistty-steer grant <session-id>`, then `status`, `revoke <session-id>` or `tail`. The plugin ships with Vibe, so a new session loads both hooks. Needs `python3` on the PATH. Examples: [EXAMPLES.md](EXAMPLES.md).

Unofficial community project: not affiliated with or endorsed by Mistral AI. The Mistral name, trademarks and logos are the property of Mistral AI.
