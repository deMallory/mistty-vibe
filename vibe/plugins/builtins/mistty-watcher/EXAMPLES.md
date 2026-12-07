# mistty-watcher: an idle turn that ends with work uncommitted

Setup: `python3 scripts/install.py mistty-watcher` from the hub root, a new
session, and one config key that names the phone channel:

```json
{"phone_command": ["/usr/local/bin/ntfy-notify"]}
```

The channel is your own argv list. The notice line is appended as its last
argument; nothing else is passed, and no shell runs. With no `phone_command` the
plugin records the notice and pushes nothing.

## The replay

`vibe/plugins/builtins/mistty-watcher/fixtures/dirty-turn-end.json` is the
fixture: one synthetic session, `s1`, whose store summary says `idle`, and a
repository on branch `haag/g3-raise-watcher` with `src/card.py` modified after
its commit. The
first step is the turn's `post_agent` event; the second is identical, one second
later. Run it:

```
uv run --no-sync pytest vibe/plugins/builtins/mistty-watcher/tests
```

Step 1 answers, on stdout, exactly this line and nothing else:

```json
{"system_message": "watcher: turn ended with uncommitted work on haag/g3-raise-watcher (1 changed path)"}
```

The incident log gains one record, and the configured channel receives one argv
list:

```json
{"at": "2026-11-30T00:53:20.000Z", "session": "s1", "condition": "dirty_turn_end",
 "episode": "dirty_turn_end:<head12>:1:src/card.py",
 "evidence": {"branch": "haag/g3-raise-watcher", "head": "<head12>", "changed": 1},
 "phone": "sent"}
```

```
["watcher: turn ended with uncommitted work on haag/g3-raise-watcher (1 changed path)"]
```

Step 2 writes no stdout, no second record and no second push: the episode key is
unchanged, so the notice was already raised.

## Why it works this way

| Choice | Reason |
| --- | --- |
| The episode key is the head sha, the changed count and the first paths | "Once per episode" needs a key that changes when the work changes: a commit moves the sha, a new path changes the key, and the same dirty tree stays silent |
| The notice rides `system_message`, never `decision` | `post_agent` retries belong to the checks plugin; a watcher that returned `decision` would spend them |
| The push carries only the notice line: title, condition, evidence, stamp | No prompt text, no message text and no path outside the repository, so a lock screen shows what happened and not what was said |
| The record is written before the push is judged | A failed push is recorded as `failed: <reason>` and never changes the turn, so the week's count is read from one file |
| The card, not the notice, carries the facts | The notice is one line; the card names every source, so a claim about the tree or the store can be checked |

The other fixtures cover the rest of the row: `ask-ten-minutes.json` (an ask open
ten minutes raises once, then stays silent), `waits-open.json` (a running turn
open ten minutes, with the notification point stamping the opening minute),
`ledger-recap-set.json` (the recap line in the card, and one `recap` line in the
incident log per injection), `ledger-endpoint-off.json` (no ledger state: the
card says off and nothing raises), `ledger-silent.json` (two turns with no new
entry), and a pair for one episode across three events: `interleaved-dirty.json`
(`post_agent`, `pre_agent`, `post_agent` on one dirty tree) and
`interleaved-ask.json` (`pre_agent`, `post_agent`, `pre_agent` on one open ask,
whose card lists the sibling and not the subagent folder beside it).
