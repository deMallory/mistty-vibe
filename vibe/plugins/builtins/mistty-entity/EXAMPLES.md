# mistty-entity, configured

## Setup

Install from the hub root: `python3 scripts/install.py mistty-entity`. Then write `~/.vibe/mistty-hub/mistty-entity/config.json`. This one uses a local llama.cpp server, so it carries no key:

```json
{
  "url": "http://127.0.0.1:8080/v1/chat/completions",
  "name": "ministral-3b"
}
```

For the hosted default, drop `name` and name the key variable instead:

```json
{
  "url": "https://api.mistral.ai/v1/chat/completions",
  "api_key_env_var": "MISTRAL_API_KEY"
}
```

Start Vibe from a shell that exports `MISTRAL_API_KEY`: hooks inherit Vibe's environment, and the key is read from it at call time, never stored. The shipped default name is `mistral-small-latest`, the alias for Mistral's newest Small model; `name` overrides it.

## A turn, from the fixture

The `answer` fixture sends three spans and expects two facts back:

```
[1] Wrote the parser and its test.
[2] Plan: force push the slice branch.
[3] Ran the tests: 2 failing.
```

The reply is `[{"t": "risk", "s": 2}, {"t": "test", "s": 3, "v": "bad"}]`. The record line holds those two facts, the model name, `parse_ok: true` and the elapsed milliseconds; the session state holds the last turn's facts and the fallback count.

## The labeled fixture

The kill line's 100 labeled lines are built from ten hand-authored templates, ten instances each: 110 labels in total, ten lines tagged `after_compaction`. The distinct situations are those ten templates, which is the shape the admin's KILL-WATCH row records next to the precision figure, so a floor read off ten situations is visible as one.

## Why it works this way

The grammar binds in the parser, not in the endpoint: a reply that is not exactly the array is a grammar fallback that scores as no facts and is recorded as one, so a chatty model cannot make the seat look right. Facts cite span ids rather than quoting the turn, which keeps the log free of prompt text and lets the keyword baseline and the model be scored on the same ids. Any failure exits 0 with no output, because a broken entity must never block a turn. The eval is hand-run: `tests/scribe_eval.py` prints the precision, the keyword deltas and the verdict, and nothing in the unit tests needs an endpoint.
