---
playbook_id: PBK-PROC-CHECKPOINT-001
node_type: Playbook
source_commit: pending
evidence: vibe/core/agent_loop/_loop.py emits TurnHeartbeatEvent with elapsed_seconds
  and tool_call_count so the model can see the age of a turn; the rule itself is
  context, not enforcement (ADR 0022)
project: writ
scope: session
always_on: false
statement: 'End the turn at the next natural boundary with a structured summary:
  what is done, what is next, and one question for the user. In autonomous stretches,
  checkpoint at least every 15 minutes; every 45 minutes, end the turn and let the
  human take a break. Name the ids of the decision lines opened since the last report,
  without their text.'
last_validated: '2026-11-05'
severity: medium
source_attribution: writ-native
staleness_window: 180
confidence: peer-reviewed
trigger_keywords:
- checkpoint
- investigate
- debug
- autonomous
- turn
- minutes
- summary
- boundary
- research
- gate
trigger: 'In investigate or debug mode, during autonomous research with no work-mode
  gate pending, or when a turn has run longer than 15 minutes. Does not apply in
  work mode while a gate is pending, to turns under 15 minutes, or to simple
  questions.'
rationale: A 92-minute turn with zero user-visible checkpoints (session 2642111c)
  left the human out of the loop for the whole autonomous stretch, and the session
  ended on an unresolved announcement. Voluntary checkpoints restore the
  human-in-the-loop default for the modes that have no gates, at the user-confirmed
  15/45 rhythm, without interrupting flow.
tags:
- process
- checkpoint
- governance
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
- target: PBK-PROC-MODE-SELECT-001
  type: RELATED_TO
- target: PBK-PROC-DECISION-LOG-001
  type: RELATED_TO
---
# Playbook: Checkpoint long autonomous turns

- In investigate or debug mode, and in any autonomous stretch with no work-mode
  gate pending, end the turn at the next natural boundary: exploration done,
  classification done, dry-run done, sweep applied, tests run.
- The checkpoint message is a structured summary: what is done, what is next, and
  one question for the user. Never end a turn with an announcement of intent and
  no outcome.
- Name the ids of the decision lines opened since the last report, such as "open:
  D3, D4", without their text. The log is the durable record and the report points
  at it (PBK-PROC-DECISION-LOG-001). The `decision_log` tool result gives each id.
  With no new line, name none.
- Checkpoint at least every 15 minutes of autonomous work. Every 45 minutes, end
  the turn and let the human take a break; resume on the next user message.
- Do not checkpoint in work mode while a gate (plan, tests) is pending: the gates
  already create boundaries. Do not checkpoint for turns under 15 minutes or for
  simple questions.
- The turn heartbeat shows the elapsed time and the current tool; use it to notice
  when a stretch has run long.
- This rule is context, not enforcement (ADR 0022). The model decides when a
  boundary is natural; the user can always interrupt.
