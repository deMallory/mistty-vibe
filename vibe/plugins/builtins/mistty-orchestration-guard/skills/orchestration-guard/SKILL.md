---
name: orchestration-guard
description: "The orchestration rules the MISTTy guard plugin enforces (K1-K9 hard blocks and warnings) and where its state lives. LOAD when a tool call is denied or warned by the guard, or before steering, dispatching to or writing from an orchestrator session."
user-invocable: false
---

# Orchestration guard

The rules this plugin enforces, and where its state lives. The single rule
source is `rules/rules.json` in the plugin; both the MISTTy hooks and the
Claude Code wrapper read it.

## Hard blocks (pre_tool denies)

- K1: never address a session by tmux pane index `%NN` for input. tmux
  `send-keys`, `paste-buffer` and `send-prefix` with a `-t %NN` target, and
  `send_to_session` whose `session_id` is `%NN`, are denied. Read-only tmux
  calls (`capture-pane`, `list-panes`, `display-message`) may keep a `%NN`
  target.
- K2: no writes to OS `/tmp` or `/private/tmp`: not `write_file`/`edit`, not
  shell redirections, `tee`, `cp`/`mv`/`install`/`rsync` destinations, `mkdir`, or
  a bare `mktemp`. Use the run folder or a git-ignored `tmp/` in the worktree.
  Reads from `/tmp` stay allowed.
- K3: at most 2 consecutive queue-steers to the same silent target; the 3rd is
  denied. Interrupt the worker and re-dispatch to a fresh worker. A
  `delivery: start_turn` dispatch to the same target resets the counter.
- K9: a session tagged `orchestrator` never gets `write_file`/`edit` on
  source. Orchestration files (handover.md, STATUS.md, briefs, inboxes, run
  folders under the vibe home) stay writable.
- Secrets: reading or sourcing `~/.secrets.zsh`, and any tool input carrying
  a `sk-`, `ghp_`, `github_pat_`, `mstrl_` or `tvly-` token literal, is denied.
  The reason and the audit line name the pattern kind only, never the value.

## Warnings (never block)

- K4: `STALE-HANDOVER <path>` is injected when `handover.md` in a run folder is
  older than the newest STATUS.md, brief or inbox event there.
- K6: when a `gh` command dies on a network error, the guard appends the
  fallback reminder: verify with `git fetch origin && git log origin/main`.
- K7: a spawn or dispatch naming a GLM or local (ollama, lmstudio, local)
  model is warned against. Roster: mistral-large-4 high thinking for
  orchestrators, admins, standing reviewers; deepseek-v4-1-flash-1017 for
  workers.

## Tagging a role

```
python3 bin/mistty-orchestration-guard role set <session-id> orchestrator
python3 bin/mistty-orchestration-guard role list
python3 bin/mistty-orchestration-guard role unset <session-id>
```

`MISTTY_ROLE=orchestrator` in the hook process environment tags that one
session without touching roles.json.

## State and audit

State lives in `~/.vibe/mistty-hub/mistty-orchestration-guard/` (`state.json`
nudge counters, `roles.json`, `audit.jsonl`). Set `MISTTY_GUARD_HOME` to point
the whole plugin at another folder. The audit log gets one JSON line per
deny and warn; `bin/mistty-orchestration-guard audit` summarizes it per rule,
harness and severity for the daily insights routine.
