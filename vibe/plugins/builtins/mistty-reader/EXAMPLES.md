# mistty-reader: a turn end that cost 0.2 cents and raised one risk

Setup: `python3 scripts/install.py mistty-reader` from the hub root, then one config
file that names a hosted endpoint and the variable holding its key:

```json
{
  "url": "https://api.mistral.ai/v1/chat/completions",
  "model": "mistral-medium-3.5",
  "api_key_env_var": "MISTRAL_API_KEY",
  "timeout_s": 20
}
```

The host above is an example. With no `url` in that file and no
`MISTTY_READER_URL`, the reader is off: it opens no socket and prints one line on
stderr the first time it is skipped in a session.

## The replay

`vibe/plugins/builtins/mistty-reader/fixtures/replay-match.json` is one stored
turn: a session whose store summary says `idle`, one open ask aged ten minutes,
and two incident lines the watcher wrote, `dirty_turn_end` and `wait_open`. The
fixture's recorded reply raises both codes. Run it with the plugin's own test:

```
uv run --no-sync pytest vibe/plugins/builtins/mistty-reader/tests
```

That test starts a stub endpoint on `127.0.0.1`, points `MISTTY_READER_URL` at it,
pins the clock with `MISTTY_READER_NOW_MS`, runs the real `post_agent` hook and
reads the call log the worker wrote:

```json
{"at": "2026-11-30T00:53:20.000Z", "session": "s1", "outcome": "ok",
 "model": "mistral-medium-3.5", "prompt_tokens": 1200, "completion_tokens": 140,
 "cost_usd": 0.00285, "latency_ms": 41, "codes": ["dirty_turn_end", "wait_open"],
 "baseline_matched": ["dirty_turn_end", "wait_open"],
 "digest": "One open ask, one uncommitted turn.", "risks": [...]}
```

`codes` is the normalized category of each risk; `baseline_matched` is the part of
it the watcher's incident log already held, so the difference is the new-code count
the kill line reads. The second fixture, `replay-new-risk.json`, holds a reply whose
categories the hooks never raised, and the same test asserts a new count of 2.

## Why it works this way

The card is the whole input. `lib/card_view.py` renders the watcher's line shapes
from the same store files, so the model sees a card and never a transcript, a
message list or a file outside it. A reply whose risk cites a field the card does
not carry is discarded whole, which is why the stub in the test can be trusted to
prove the validation.

Nothing waits on the call. The hook spawns `lib/worker.py` in its own session and
exits, so a hanging endpoint costs a turn nothing: the test measures the hook's
time against a socket that never answers and reads `timeout` in the log afterwards.

The failure paths write a line and no text. `unreachable`, `timeout`, `http_500`,
`bad_body` and `schema_invalid` all leave `digest` empty and `codes` empty, so "no
text on a failed call" is a filter over one file rather than a promise.

The exact hosted model id is untested. `mistral-medium-3.5` is the model
catalogue's alias for Mistral Medium 3.5, and one call with the owner's key, or one
`GET` on the endpoint's `/models`, settles what the hosted id is. Whether the
endpoint honours `response_format` with a JSON schema is untested too; the shipped
check is the client-side validation, which runs either way.
