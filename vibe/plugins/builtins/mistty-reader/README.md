# mistty-reader

Reads the session card at every turn end with one opt-in hosted model call and records a schema-checked risk list, a digest and an optional draft steer in `~/.vibe/mistty-hub/mistty-reader/calls.jsonl`. It fails open and is never awaited: the hook hands the call to a detached worker and returns at once, and an unreachable endpoint, a timeout, a body that is not JSON or a reply that fails the schema each leave one call line with its outcome and no text.

Config lives in `~/.vibe/mistty-hub/mistty-reader/config.json`: `url` (empty by default, so the reader is off), `model` (`mistral-medium-3.5`, the catalogue alias; the exact hosted id is untested), `api_key_env_var`, `timeout_s`, `max_tokens`, `input_price_per_mtok` and `output_price_per_mtok`. `MISTTY_READER_URL` overrides `url`; no host is ever a default.

Install from the hub root: `python3 scripts/install.py mistty-reader`, then start a new session. Needs `python3` only. The kill line is cost over $3 a day, or two weeks with no risk code the hooks had not already raised. Examples: [EXAMPLES.md](EXAMPLES.md).

Unofficial community project: not affiliated with or endorsed by Mistral AI. The Mistral name, trademarks and logos are the property of Mistral AI.
