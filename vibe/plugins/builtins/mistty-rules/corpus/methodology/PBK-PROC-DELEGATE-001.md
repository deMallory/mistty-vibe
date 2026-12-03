---
playbook_id: PBK-PROC-DELEGATE-001
node_type: Playbook
source_commit: pending
evidence: subagent.spawn and subagent.wait are the harness subagent tools (the task
  tool on the legacy loop); SKL-PROC-PARALLEL-001 covers when to dispatch and
  TEC-PROC-PARALLEL-PROMPT-001 how to write the prompt; this rule covers the return
  boundary; the rule itself is context, not enforcement (ADR 0022)
project: writ
scope: session
always_on: false
statement: 'Delegate bounded subtasks to subagents and report each result at the
  return boundary before continuing. A subagent return is a natural checkpoint:
  summarize what came back in one or two lines, then decide the next step. Name the
  ids of the decision lines opened since the last report, without their text.'
last_validated: '2026-11-05'
severity: medium
source_attribution: writ-native
staleness_window: 180
confidence: peer-reviewed
trigger_keywords:
- subagent
- delegate
- spawn
- wait
- return
- boundary
- checkpoint
- parallel
- subtask
trigger: 'When a task splits into independent bounded subtasks (parallel greps, reading
  several files, checking several hypotheses), or when a subtask is long enough that
  the user should see progress without waiting for the whole turn. Does not apply in
  work mode while a gate is pending, to a single quick call, or to a subtask that needs
  the live session context.'
rationale: A subagent return is the one moment a long turn naturally pauses with new
  information in hand. Reporting there turns delegation into checkpoints, so the human
  stays in the loop during parallel work instead of waiting for the whole batch. This
  complements SKL-PROC-PARALLEL-001 (when to dispatch) and TEC-PROC-PARALLEL-PROMPT-001
  (how to write the prompt) with what to do when the agent comes back.
tags:
- process
- subagent
- delegation
- checkpoint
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
- target: SKL-PROC-PARALLEL-001
  type: RELATED_TO
- target: ANT-PROC-PARALLEL-001
  type: RELATED_TO
- target: PBK-PROC-DECISION-LOG-001
  type: RELATED_TO
---
# Playbook: Delegate bounded subtasks and report at return boundaries

- When a task splits into independent, bounded subtasks (parallel greps, reading several files, checking several hypotheses), delegate each subtask: spawn a subagent (`subagent.spawn` on the unified harness, the `task` tool on the legacy loop) and collect it with `subagent.wait`.
- Keep every subtask bounded: one question per subagent, an explicit return shape, no shared mutable state between subagents. SKL-PROC-PARALLEL-001 decides when dispatching is worth it; TEC-PROC-PARALLEL-PROMPT-001 decides how to write the prompt.
- A subagent return is a natural checkpoint: before continuing, report to the user what came back (one or two lines per subagent), then decide the next step. Do not chain several subagent rounds silently.
- The report names the ids of the decision lines opened since the last report, without their text (PBK-PROC-DECISION-LOG-001). A subagent's `decision_log` result reaches only the subagent, so ask it to name its line ids in its return.
- Delegation is parallelism, not a way to hide work: the user sees each return boundary, the same as any other checkpoint (PBK-PROC-CHECKPOINT-001).
- Do not delegate in work mode while a gate (plan, tests) is pending: the gates already create boundaries, and the user is waiting on an approval, not on research. Do not delegate a single quick call or a subtask that needs the live session context.
- This rule is context, not enforcement (ADR 0022). The model decides what is bounded enough to delegate; the user can always interrupt.
