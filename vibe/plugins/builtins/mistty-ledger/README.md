# mistty-ledger

Carries context across turns. `post_agent` writes one ledger entry for the
finished turn; `pre_agent` adds the entries that match the new request as
context for the model. A port of the 2.x `vibe/core/context_ledger` into
plugin hooks (ADR 0034 covered the 2.x wiring).

The ledger's model call uses its own endpoint and model, set in plugin
config; the session model is never reused. Token counts are estimated from
`transcript_path` (the session storage root with its journal), not counted
exactly.

## Config

`<vibe-home>/mistty-hub/mistty-ledger/config.json`:

```json
{
  "url": "https://<ledger-server>/v1/chat/completions",
  "model": "<ledger-model>",
  "threshold_tokens": 50000,
  "context_window_fraction": 0.5,
  "model_context_window": 128000,
  "injection_budget_chars": 4000,
  "request_timeout_s": 30
}
```

Only `url` is required; `model` defaults to a built-in name when unset, and
the rest are optional tuning keys with the defaults shown. The
`MISTTY_LEDGER_URL` environment variable overrides `url`, so the env var
alone turns the ledger on. No url in config and no env var: the plugin stays
off and says so once per session, naming only the missing piece. No host is
ever assumed.

For a hosted model, `api_key_env_var` names the variable holding the bearer
key; when it is unset, the key Vibe stored under that name in the OS keyring is
used. It can also sit in the `[ledger_model]` table of `config.toml`:

```toml
[ledger_model]
url = "https://api.mistral.ai/v1/chat/completions"
name = "mistral-small-latest"
api_key_env_var = "MISTRAL_API_KEY"
```

Below the effective token threshold (estimated from the transcript) nothing
runs: no model call, no injection, no write. Above it the ledger activates
for the session.

## Layout

- `hooks/ledger_turn.py` - one script for both hook points, reads
  `hook_event_name` from stdin; stdlib only, runs under bare `python3`.
- `lib/` - config, per-session store, transcript reading, the model call and
  the writer/selector engine.
- `_shared/` - the shared hook helpers and store-root resolution.

State lives at `<vibe-home>/mistty-hub/mistty-ledger/sessions/<session>.json`.

## Tests

```
GITHUB_ACTIONS=1 uv run --no-sync pytest vibe/plugins/builtins/mistty-ledger
```

Tests point `MISTTY_LEDGER_URL` (or a temp config) at a fake server.
