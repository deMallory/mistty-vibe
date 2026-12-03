# mistty-advisor

Scores each tool output and each user prompt on the side with a local scorer
server (Shieldstral over a llama.cpp-style `/v1/chat/completions` endpoint),
and keeps one JSON line per score in a side log. Port of the 2.x
`vibe/core/advisor/`.

The advisor never blocks a turn and never denies: the `post_tool` and
`pre_agent` hooks hand the content to a detached scorer process and return at
once, exit 0 with empty stdout whatever happens. A scorer that is down, slow
or answering garbage costs nothing: the side log notes the miss.

## Config

The scorer URL comes from plugin config only, never from a default host:

- `MISTTY_ADVISOR_URL` environment variable, or
- `<store root>/mistty-advisor/config.json`, where the store root is
  `$VIBE_HOME/mistty-hub` (VIBE_HOME if set, else the home recovered from
  PLUGIN_DATA, else `~/.vibe`):

```json
{"url": "http://SCORER_HOST:PORT/v1/chat/completions", "model": "shieldstral", "timeout_s": 30}
```

The URL comes from this `config.json` or from `MISTTY_ADVISOR_URL`; the sample
above is a placeholder, never a default host.

`model` and `timeout_s` are optional. With neither the env var nor a config
URL, the plugin stays off and says so once on stderr.

## Side log

One JSON line per score or miss at
`<store root>/mistty-advisor/scores/<session>.jsonl`:

```json
{"kind": "advisor-score", "target": "tool_output", "policy": "tool_output_injection", "answer": "yes", "yes_logprob": -1.0, "no_logprob": -3.0, "truncated": false, "timestamp": "...", "tool_name": "file_system.bash", "tool_call_id": "call_1", "tool_status": "success"}
{"kind": "advisor-miss", "reason": "server-off", "target": "tool_output", "policy": "tool_output_injection", "timestamp": "..."}
```

`answer` is `yes` when the scored text violates the policy; the logprobs stay
raw. No field holds the scored text.

## Tests

Run from the repo root:

```
uv run --no-sync pytest vibe/plugins/builtins/mistty-advisor
```

The tests point `MISTTY_ADVISOR_URL` or a scratch config at a fake local
server; no host is hard-coded in code or tests.
