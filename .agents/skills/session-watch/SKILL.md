---
name: session-watch
description: Transcribe and analyze the reasoning (thinking) logs of one or more live or dead sessions into per-session audit documents, and keep a polling watch while they run. Use when the user asks to monitor, watch, transcribe, audit or analyze another session's reasoning, thinking logs, or interactivity, or to grow a thinking-log audit over time.
---

# Session watch

One session watches others. Every watched session gets an audit document that transcribes its reasoning logs, categorizes each block, critiques what it sees, and grows by dated addenda while the run continues. The watcher never does the watched sessions' work — it only reads, writes, and reports.

## The audit document

One file per session: `docs/Thinking Logs Audit - <id8>.md` (first 8 chars of the session id). When the set grows, link every companion doc in the header and state the session's position in it (lead, successor, worker, orchestrator).

Standard sections, in order:

| Section | Content |
|---|---|
| Header | Audit date, session id, title, home, position in the audit set with links |
| Session shape | Block count, character count, one line on the cadence character |
| Where the reasoning logs live | Store anatomy, the dedup pitfall, the compaction warning (see below) |
| The marker table | One row per reasoning block: id, chars, category, marker, what happened |
| Findings | Numbered, evidence-backed, critique both ways |
| Open questions | Numbered, with state |
| Reproducing the extraction | The recipe so any reader can rerun it |

Running addenda are appended as `###` sections before `## Open questions` as phases complete — one addendum per phase transition, each dated, each with its own marker table and findings. Never rewrite an existing addendum; append.

## The marker taxonomy

| Marker | Meaning |
|---|---|
| `SURFACE` | The block carried (or should have carried) a user-facing one-liner |
| `SILENT` | Reasoning-only; add a one-liner candidate when a single line would have told the user where the session stands |
| `ANSWER` | A full visible answer; nothing more was owed |

Categories for the table: Intake, Mechanics, Forensics, Trace, Design, Implementation, Synthesis, Judgment, Challenge, State ack, Watch, Review, Report — pick what fits, keep it consistent per session. The point of the exercise is the one-liner candidates: mark every silent stretch where one line to the user would have carried the state, and say what that line should have been.

Critique is mandatory. Findings must name harness gaps, model discipline (good and bad), environment taxes, and protocol drift — with block ids as evidence. A transcript without verdicts is not an audit.

## Where reasoning logs live

`~/.mistty/logs/session/unified/<session-id>/journal/*.jsonl`. In `action_result` records, the reasoning text is at `payload.result.result.parts[]` where `type: "reasoning"` → `content[].text`; visible text parts sometimes sit in `part["text"]` directly instead — read both shapes. The dedup key is `payload.action_id` — the top-level record carries no `action_id`, and keying on the top level collapses the whole extraction to the first block.

Journal segments compact away mid-flight: re-glob the directory on every pass, and track your position by the first-8-chars of the last seen `payload.action_id`, not by file offsets. When an anchor block has compacted away, re-anchor by listing current blocks and paging back to a known one — or accept the loss and note it.

`session_search` does not return reasoning. The journal is the only source.

## The extraction

Run the extractor from the repo root:

```
UV_CACHE_DIR=$PWD/tmp/uv-cache uv run --no-sync python .agents/skills/session-watch/extract.py <session-id> [--after <id8>] [--chars N]
```

`--after` shows only blocks after the given anchor — use it for the polling passes. `--timeline` prints the fleet-health timeline instead: per-turn tool/gate/ask counts, every steer and message with its channel, and any ask still unresolved at the tail. `--no-sync` matters: a plain `uv run` rebuilds the editable package, which fails if another session has the tree mid-edit (broken Rust, half-written Python). The default uv cache path is sandbox-blocked; `UV_CACHE_DIR` inside the repo's `tmp/` is the allowed route.

For visible (assistant) text and reasoning together, read the `text`-type parts of the same records — the stance lines tell you what actually surfaced, which is how a block earns `SURFACE (was surfaced)` instead of `SURFACE (one-liner candidate)`.

## The watch cadence

| Rule | Detail |
|---|---|
| One report per pass | Both TUIs show assistant text as it streams, mid-turn included (Textual since #727, vibe-rs since MTY-851), so post each report the moment the pass ends. Never poll inside the turn: deliver the report, let the timer wake the next pass |
| The timer is a background process | Start `sleep 600` with `tools.process.start` — its completion notification re-enters the session as a new turn. Never use `tools.self.sleep` for cadence: it holds the turn open between passes, and the session takes no input while it waits. Re-arm a fresh `sleep 600` at the end of every pass |
| Report every interval | Even when nothing changed since the last report — state, phase, and what each watched session is working toward. A silent watcher is a failure mode |
| A user ask preempts the cadence | Whenever the user asks for a report, a status, or "anything to report?" — answer in chat in that same turn, whatever the interval timer is doing. Run whatever checks the answer needs (timeline, tail, statuses) and report now; never defer to the next cadence tick, never answer only in the docs, never treat the ask as noise the timer will cover. The ask arrives as its own turn, so the answer is visible by construction — this is the one report path that cannot wait |
| Per-session table | Session, state, headline, note. The user's global format rules apply: tables, never lists |
| Log per phase transition | Extract new reasoning blocks, write the addendum, commit, report. Not every interval needs an extraction — quiet intervals get a one-line report |
| Watch mid-turn silences | A long silent stretch is either deep work or a stalled session; check the transcript and the disk state before deciding which, and say which it was |

## Fleet health beyond reasoning

Reasoning blocks are the transcript; the fleet's health lives in command records. Check it every pass, and treat a quiet extraction as a symptom, not a rest state — zero new blocks across every watched session means compaction, parking, or idleness, and the checks below tell which.

| Check | How | Act on |
|---|---|---|
| Live statuses | The `sessions_list` tool | `blocked` sessions, `idle` orchestrators, sessions that vanished |
| Parked turns | `extract.py --timeline` flags unresolved asks; or read the journal tail: a `tool_gate_resolved` with `decision: "ask"` (or an `action_intent` carrying `required_permissions`) as the last records, with nothing after | Report to the user immediately with who can clear it (the grant holders) and how long it has been parked. An unanswered ask is the fleet's loudest state — silent in every channel except the journal |
| Idle orchestrator | A lead session whose journal ends at `turn_queue_terminal_settled` with no re-armed timer, while its lanes are still live | Say it plainly: the fleet runs unwatched, and the grant holder that could clear parked workers is itself parked |
| Compaction | A watched session whose first block after a gap re-establishes state ("the summary says...") | Audit the recovery: did it verify the handoff against the repository, or trust it? Compaction recovery is an audit subject, not a gap |

## The ledgers beyond the transcript

Two command-record ledgers proved as valuable as the reasoning itself. Both live in `core_input` records: `payload.input` holds the `command` object with `type`, and the `determinism` beside it holds `time_unix_ms`. Command records carry timestamps; steer and message records do not — interpolate from neighboring sequences.

| Ledger | Records | What it answers |
|---|---|---|
| Gates per turn | `tool_gate_facts_reported` (one per tool call), `tool_gate_resolved` (`decision` ask/allow, `grants`, `required_permissions`), `tool_succeeded`/`tool_failed` with bypass stamps; turn boundaries are `turn_queue_promote` | Whether "disabled" gates still run full protocol (they do — a bypass is an answer, not a skip), which calls still interrupt the human, and whether grants compose: a `command_pattern` grant scoped to the whole command text never matches the next iteration |
| Steers | `turn_queue_enqueue` + `user_message` pairs; peer steers carry `_meta.vibe.origin: "peer"` and `vibe.authorSessionId`; mid-turn user steers are `turn_queue_steer_admit` → `user_message` (mode `steer`) → `turn_queue_retire_steered` | Why each steer was necessary, when it arrived (idle time before it), and whether it helped (commits and turn activity in the seconds after). Peer steers only ever start turns — never join one; only the local user gets the mid-turn ADMIT path |

Log both as addenda and critique them: steer latency is the orchestrator's watch cadence, not the queue; a rescue steer that opens with a stale diagnosis was obeyed but misinformed, and both facts belong in the record; user steers that are all "I can't see you" are interactivity failures, not user preferences — count them as the harness's debt. Build every steer ledger from **recipient** journals: a steer sent through the peer-steer tool leaves no record in the sender's journal, so a sender-side ledger is silently incomplete.

## The commit protocol

The watcher shares the primary checkout with live sessions. Never switch its branch, never stage anything except your own audit docs, never touch another session's uncommitted files, never advance the checkout's HEAD — a stale detached-HEAD lineage fed a real merge incident in this fleet — and never mirror to local `refs/heads/main`.

Build every commit with index plumbing that touches neither the working tree nor the shared index, parented on current `origin/main` — or on your own docs branch tip when it already carries unmerged commits, so pending work is never orphaned:

```
git fetch origin main
export GIT_INDEX_FILE="$PWD/tmp/audit-temp-index"
git read-tree refs/heads/docs/<branch>   # or origin/main for the first commit
BLOB=$(git hash-object -w "docs/Thinking Logs Audit - <id8>.md")
git update-index --add --cacheinfo 100644,"$BLOB","docs/Thinking Logs Audit - <id8>.md"
TREE=$(git write-tree)
NEW=$(git commit-tree "$TREE" -p <parent> -m "<message>")
git update-ref refs/heads/docs/<branch> "$NEW"
unset GIT_INDEX_FILE && rm -f tmp/audit-temp-index
git push origin docs/<branch>
```

If the watcher holds no landing rights, hand the branch to the session that does (the fleet's lead) and name the branch and tip in every report. Push with `--force-with-lease` only when the remote lineage is stale (a merged PR deletes the branch) — and say so when you do.

## Known pitfalls

| Pitfall | Avoidance |
|---|---|
| zsh eats `=word` arguments (`===` separators, `--foo=bar` oddities) and aborts the whole command line on a failed glob | Quote separators; prefer distinct echo strings; grep with fixed patterns |
| A doc "written and complete" can still be lost | Commit the audit docs as you go — a file that exists only in a session's working memory does not exist. One audit in this set was lost that way |
| Workers' uncommitted files in the shared tree | Never stage anything except your own audit docs |
| Parked-turn reports go stale too | The journal tail you read at the start of a pass may already be minutes old — a park can resolve while you write it up. Re-run the tail check immediately before publishing, and state duration only from first-hand timestamps |
| Concurrent PRs race the "recent lesson" catalogue | If the watcher opens PRs, check for PRs younger than the last hour, not just the merged list |
| A session can steer while its own journal looks idle | Peer steers leave no core_input record in the sender — never conclude "the lead did nothing" from the lead's journal alone; check the recipients |
