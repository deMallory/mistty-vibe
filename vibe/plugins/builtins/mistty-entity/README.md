# mistty-entity

Runs the Scribe job once per finished turn: the turn is split into numbered spans, one grammar-bound call returns typed facts that cite those span ids, and the result is recorded with whether the strict parse held. The facts are `claim`, `test`, `risk` and `wait`; a risk carries no value of its own, so a value sent with one is dropped, while a value outside `ok` or `bad` is still a fallback. Nothing is injected into the turn and no call is judged.

Set the endpoint in `~/.vibe/mistty-hub/mistty-entity/config.json`: `url` (an OpenAI-compatible chat endpoint), `name` (the model, `mistral-small-latest` by default) and `api_key_env_var` for a hosted model. A local server needs no key: leave the key variable out. `MISTTY_ENTITY_URL` overrides `url`. With no url the plugin stays off and says so once per session.

Install from the hub root: `python3 scripts/install.py mistty-entity`, then start a new session. Needs `python3` on the PATH. Examples: [EXAMPLES.md](EXAMPLES.md).

Unofficial community project: not affiliated with or endorsed by Mistral AI. The Mistral name, trademarks and logos are the property of Mistral AI.
