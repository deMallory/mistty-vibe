---
playbook_id: PBK-PROC-DECISION-LOG-001
node_type: Playbook
source_commit: pending
evidence: vibe/core/tools/builtins/decision_log.py is the model-callable tool and its
  description in prompts/decision_log.md carries the same lists in every session;
  docs/design/autonomous-decision-log.md section 5.1 is the source; the rule itself
  is context, not enforcement (ADR 0022)
project: writ
scope: session
always_on: false
statement: 'Call decision_log before acting on a call no human answered: an open option,
  a rule conflict, scope, a default, a push, merge, delete or migration. A standing
  grant is not an answer. Do not log local edits, retries, progress or what the prompt
  said. Never put secrets in evidence.'
last_validated: '2026-11-05'
severity: medium
source_attribution: writ-native
staleness_window: 180
confidence: peer-reviewed
trigger_keywords:
- decision
- decide
- whether
- options
- standing
- order
- scope
- merge
- push
- migration
trigger: 'When a run must decide whether to act with no human answer: options left open,
  a standing order, a scope change, a merge.'
rationale: The MTY-809 session reasoned through a conflict between AGENTS.md and a
  standing order and made a product-direction call; the user learned of it from a
  dispatch, and a worker had already spent an hour on it (thinking-log audit 33e821bd,
  finding 12). A line gives an unattended run a third option beside stalling to ask
  and landing the call silently. The tool description is the primary guidance, since
  a corpus rule reaches the model only with native governance on and never on an
  injected turn; this rule repeats it for sessions that retrieve rules.
tags:
- process
- decision
- governance
- autonomous
preconditions: []
domain: process
authority: human
dispatched_roles: []
category: CAT-PROC-001
floor_modes:
- conversation
- investigate
- debug
- review
- work
edges:
- target: CAT-PROC-001
  type: BELONGS_TO
- target: PBK-PROC-CHECKPOINT-001
  type: RELATED_TO
- target: PBK-PROC-DELEGATE-001
  type: RELATED_TO
---
# Playbook: Log a decision no human answered

A call earns a line when it is irreversible (undoing it costs more than one local command) or sets product direction (a later reader would ask who decided), and no human answered this call's own ask. A standing grant is not an answer: it said yes to a program, not to this call.

| Log before you act on | Kind |
|---|---|
| Choosing between options an issue left open | direction |
| Resolving a conflict between two rules or orders | direction |
| An architecture choice that touches an ADR or a module boundary | direction |
| Cutting or widening an issue's scope, or dropping a stated requirement | direction |
| Picking one user-visible behavior over another (a default, a wording, a key) | direction |
| Pushing to a shared branch, merging, or deleting a branch or worktree | irreversible |
| A data or schema migration, or a rewrite of a store on disk | irreversible |
| Filing, closing or cancelling a tracker issue on your own judgment | direction |
| Restoring or discarding another session's files | irreversible |

| Do not log | Why |
|---|---|
| Names, local refactors, test shape, helper choice | One edit undoes it, and the diff shows it |
| A local commit on the task branch | One command undoes it |
| Retrying a command or picking a search strategy | No lasting effect |
| Doing exactly what the prompt or issue said | The human already decided |
| A call the user approved at its own prompt, a gate or a plan review | A human yes already records it |
| Progress such as tests passing | It belongs in a checkpoint report |

Never put secrets in evidence. Logging never blocks the run: write the line, then act.

The frontmatter statement stays short on purpose: only it and the trigger reach the model, and a long line pushes rules out of the 1200-char block.

This rule is context, not enforcement (ADR 0022). The tool description carries the same lists in every session, so the guidance holds with native governance off. Reports point at lines by id: see PBK-PROC-CHECKPOINT-001 and PBK-PROC-DELEGATE-001.
