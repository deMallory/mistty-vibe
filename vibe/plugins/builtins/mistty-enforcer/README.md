# mistty-enforcer

Judges turns and tool calls against the judge-marked corpus rules and refuses
what breaks one, naming the rule id. Ported from the 2.x `vibe/core/enforcer/`
and `vibe/core/governance/_judge.py` (ADR 0028 covers the 2.x design); MTY-1213.

## Hooks

| Hook | Type | Effect |
| --- | --- | --- |
| `enforce-digest` | `pre_agent` (main) | Adds the digest of the judge-marked rules and the open verdicts as context only the model sees |
| `enforce-pretool` | `pre_tool` | Denies a call that breaks a marked rule, naming the rule id |
| `enforce-turn` | `post_agent` | Sends the turn back when the final answer breaks a marked rule, naming the rule id |

All three run `hooks/enforce.py`, which dispatches on `hook_event_name`.

## Config

The judge is the local Shieldstral server. Its URL comes from
`<store root>/mistty-enforcer/config.json` (`<home>/mistty-hub/mistty-enforcer/config.json`),
overridden by the `MISTTY_ENFORCER_URL` env var. Optional keys: `model`
(default `shieldstral`), `timeout` (seconds per judge call, default 10),
`corpus` (path to the rule corpus; overridable with `MISTTY_ENFORCER_CORPUS`).
The default is the corpus the session loaded: mistty-rules records it per
session under `<store root>/rules/corpus/`, and a subagent falls back to its
parent's record. Each mistty-rules version installs as its own package, so
without a record the first installed package under
`<home>/logs/session/plugins/packages/<hex2>/<sha>/` is used, which can be stale.
There is no key and never a default host: no config and no env var leaves the
plugin off, and a missing corpus is said once per session, never failed silent.

```json
{
  "url": "http://JUDGE_HOST:PORT/v1/chat/completions",
  "model": "shieldstral"
}
```

A hosted judge refuses logprobs, so set `logprobs` to `false`: the judge then
gets three tokens and its answer is read from the first word. `api_key_env_var`
names the environment variable holding a bearer key, read at each call; when
the variable is unset, the key Vibe stored under that name in the OS keyring is
used, since Vibe keeps a stored key out of every hook's environment.
Shieldstral is a fine-tune; on Mistral's API only `mistral-small-latest`
judged the sample turns usefully, and it flags some honest answers too.

```json
{
  "url": "https://api.mistral.ai/v1/chat/completions",
  "model": "mistral-small-latest",
  "logprobs": false,
  "api_key_env_var": "MISTRAL_API_KEY"
}
```

## Behavior

- The judge marks (`Judge_Enforcement`, `Judge_Policy`, `Judge_Pretool_Trigger`)
  come from the mistty-rules plugin's corpus; this plugin never copies corpus
  files and never authors a policy from session text.
- Fail-open everywhere: no config, no corpus, an unreachable judge, a timeout
  or a crash all let the turn and the call through. The judge being down is
  said once per session.
- A refused step is denied at most three times (`MAX_REFUSALS`); the fourth
  refusal of the same step is allowed and logged with action `allow`. The cap
  is keyed on the tool name plus a hash of its arguments, scoped to the turn
  (reset at each `pre_agent`), because every retry of a denied call gets a new
  `tool_call_id`. This counter is the enforcer's own: mistty-gates has no cap
  to share. `post_agent` also shares Vibe's retry budget of 3 per turn.
- Verdicts are appended to `<store root>/mistty-enforcer/verdicts/<session>.jsonl`
  with rule ids only, never the judged document.
- Hooks run under bare system python3: stdlib only, no pyyaml, no pydantic.

## Tests

`uv run --no-sync pytest vibe/plugins/builtins/mistty-enforcer` from the repo
root. `fixtures/corpus/` holds the fixture rules; `fixtures/hook/` holds the
piped stdin events.
