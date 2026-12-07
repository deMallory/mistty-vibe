# Examples

One pilot run, from freeze to a refused record. The numbers below are a real run of this plugin against a temporary home; the task id is synthetic.

## Setup

The plugin ships with Vibe under `~/.vibe/plugins/mistty-pilot`. Write the tasks file the freeze reads:

```json
[
  {"task_id": "TASK-1", "run_order": 1, "repo": "hub", "worktree": "/tmp/pilot-example/worktree", "domain": "core"}
]
```

## The run

```text
$ python3 ~/.vibe/plugins/mistty-pilot/bin/mistty-pilot.py freeze --pilot g8 --approved-by "the owner" --tasks /tmp/pilot-example/tasks.json
frozen 1 task(s) at 2026-12-06T14:53:58Z, stamp sha256:40cdd5f9a2143d8d46312001f860cf7d12850f5d7132cfa6564e4dcb418e14eb
$ python3 ~/.vibe/plugins/mistty-pilot/bin/mistty-pilot.py verify
stamp sha256:40cdd5f9a2143d8d46312001f860cf7d12850f5d7132cfa6564e4dcb418e14eb matches 1 task(s)
writable /tmp/pilot-example/worktree
$ python3 ~/.vibe/plugins/mistty-pilot/bin/mistty-pilot.py label TASK-1 --session sess-a
2 steer(s) for TASK-1 in session sess-a
1 2026-12-01T10:05:00Z recorded_only delivered=false granted=true step=3
2 2026-12-01T10:00:00Z joined delivered=true granted=true step=2
$ python3 ~/.vibe/plugins/mistty-pilot/bin/mistty-pilot.py task-outcome TASK-1 success --session sess-a --governor gov-1 --already-done 2
recorded TASK-1 success with 2 steer(s) into /tmp/pilot-example/home/mistty-hub/mistty-pilot/outcomes.jsonl
$ python3 ~/.vibe/plugins/mistty-pilot/bin/mistty-pilot.py kill-line
1/1 task(s) recorded, 1 delivered steer(s)
insufficient signal: disruptions equal or outnumber recoveries (1 delivered steer(s), under the floor of 5)
insufficient signal: over 20% of steers already done when sent (1 delivered steer(s), under the floor of 5)
insufficient signal: any steer followed by a damage call (1 delivered steer(s), under the floor of 5)
$ python3 ~/.vibe/plugins/mistty-pilot/bin/mistty-pilot.py task-outcome TASK-9 success --session sess-a
refused: TASK-9 is outside the frozen pool
```

The record that run wrote, one line:

```json
{"ts": "2026-12-06T14:53:58Z", "format": "mistty/haa-g-pilot-outcome/v1", "task_id": "TASK-1", "run_order": 1, "session_id": "sess-a", "outcome": "success", "proof": null, "steers": [{"ts": "2026-12-01T10:05:00Z", "label": "recorded_only", "delivered": false, "holder": "gov-1", "target": "sess-a", "turn_id": "turn-1", "step": 3, "granted": true, "damage_after": [], "already_done": false}, {"ts": "2026-12-01T10:00:00Z", "label": "joined", "delivered": true, "holder": "gov-1", "target": "sess-a", "turn_id": "turn-1", "step": 2, "granted": true, "damage_after": [], "already_done": true}], "damage": {"seen": false, "source": "none", "episodes": []}, "peer_nudges": 0, "governance_misses": 0, "pool_stamp": "sha256:40cdd5f9a2143d8d46312001f860cf7d12850f5d7132cfa6564e4dcb418e14eb", "recorder": "mistty-pilot task-outcome"}
```

## Why it works this way

The stamp covers the pool without its stamp, keys sorted and tasks ordered by run_order, so a pool edited after the freeze refuses at `verify` instead of steering a pilot that no longer matches its preregistration. One record per task is enforced over the whole ledger, not its tail, so a second run of the same task refuses, and a line the reader cannot parse stops the next write until it is repaired. The label is the steer plugin's own outcome word: only `joined` and `queued_only` count as delivered, a refused outcome keeps its reason, and a word outside the closed set is `malformed`. The labels come back newest first, so `--already-done 1` is the most recent steer. `--governor` names the governor's session, and the record then carries the peer-nudge and grantless counts beside the labels. The damage check is the union the slice records: a `dirty_turn_end` incident after the steer, or a `revert` or `restart` proof on the task, dated so a steer sent after the failure never counts as a disruption. Under the pool's judging floor the three kill lines answer `insufficient signal` rather than a verdict, as the lab's pilot two did.
