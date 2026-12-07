# Examples

A worked example of the two halves: the grant the user gives, the steer that lands, and the steer that does not.

## 1. Setup

Start a new session, so the two hooks load. The plugin ships with Vibe under `~/.vibe/plugins/mistty-steer`:

```
$ python3 ~/.vibe/plugins/mistty-steer/bin/mistty-steer status
no live grant
```

The governor session is `d41f0c2e`. The session it steers is `25ea0699`. Nothing is granted yet.

## 2. A steer with no grant

The governor calls `send_to_session` with `session_id: 25ea0699`, `delivery: queue` and a word for the lead. The `pre_tool` hook finds no live grant and refuses the call:

```
{"decision": "deny", "reason": "No live steer grant for that session, so this steer was recorded and not delivered. The user runs `mistty-steer grant <session-id>` in their own terminal, then you may send again."}
```

The call never reaches the app server, and one line lands in `steers.jsonl`:

```
{"ts": "2026-12-06T12:40:11Z", "kind": "steer", "holder_session_id": "d41f0c2e", "target_session_id": "25ea0699", "grant_id": null, "granted": false, "step": 1, "outcome": "recorded_only", "turn_id": "turn-73e6aa340c44f52e4516d8a9cc83f974"}
```

`step` is what the target's own counter held at the send, or null when the target has none. That is why the refusal is honest about delivery: the word was recorded, not delivered.

## 3. The user grants it

In the user's own terminal:

```
$ python3 ~/.vibe/plugins/mistty-steer/bin/mistty-steer grant 25ea0699
granted 3f9c1a77b0e4d265 to 25ea0699 until 2026-12-06T20:40:52Z
```

The same call also writes a grant line, so one `tail` reads the grant and the steers it allowed:

```
$ python3 ~/.vibe/plugins/mistty-steer/bin/mistty-steer tail -n 2
2026-12-06T12:40:52Z grant granted 25ea0699 3f9c1a77b0e4d265
2026-12-06T12:40:11Z steer d41f0c2e -> 25ea0699 recorded_only step=1
```

## 4. The steer that lands

The governor sends again. The `pre_tool` hook finds the live grant and returns nothing, so the call passes. The app server takes the steer, holds the target's running turn at its next tool boundary and adds the word; nothing cancels a tool call already in flight. When the send returns success, the `post_tool` hook writes the join:

```
{"ts": "2026-12-06T12:41:30Z", "kind": "steer", "holder_session_id": "d41f0c2e", "target_session_id": "25ea0699", "grant_id": "3f9c1a77b0e4d265", "granted": true, "step": 2, "outcome": "joined", "turn_id": "turn-73e6aa340c44f52e4516d8a9cc83f974"}
```

## 5. Why it works this way

| Choice | Why |
| --- | --- |
| The tool schema is unchanged | `send_to_session` has three fields and forbids others, so the steer is read from `delivery: queue`; no new model argument |
| The grant is a file, not memory | A revoke lands on the next steer, and a restart carries nothing |
| The refusal happens in `pre_tool` | A rule that must hold goes in `pre_tool`; the model can ignore a later retry |
| The step is the target's, read by the target | A hook in the sending session cannot see the target's turn; the target's own `post_tool` writes the counter |
| A refusal by the app server is recorded there | The step comparison lives at delivery, where the running turn is known |
