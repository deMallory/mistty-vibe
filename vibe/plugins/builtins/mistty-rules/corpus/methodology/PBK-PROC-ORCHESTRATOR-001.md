---
playbook_id: PBK-PROC-ORCHESTRATOR-001
node_type: Playbook
source_commit: pending
evidence: vibe/core/governance/policy.py holds the mode and gates; a child session
  inherits a copy of the parent's state at spawn (ADR 0021)
project: writ
phase_ids:
- PHA-ORCH-001
- PHA-ORCH-002
- PHA-ORCH-003
- PHA-ORCH-004
scope: session
always_on: false
statement: In work mode with subagent dispatch, dispatch explore -> plan ->
  test-skeletons -> implement workers in the foreground. The master owns user
  approvals; each child session inherits the parent's mode and gates (ADR 0021),
  so delegated work stays inside governance.
last_validated: '2026-05-20'
severity: high
source_attribution: writ-1.4.0-migration
staleness_window: 180
confidence: peer-reviewed
trigger_keywords:
- orchestrator
- dispatch
- workers
- sub-agent
trigger: When a Work-mode task is large enough to warrant per-phase sub-agent dispatch
  (typically >5 files) and the user has not requested single-session execution.
rationale: Rule retrieval is in-process and per-session, so a worker does not
  re-inject the master's rules. Foreground dispatch blocks the input prompt so the
  user cannot send mid-dispatch instructions that desync the pipeline.
tags:
- process
- work-mode
- gates
preconditions:
- SKL-PROC-MODE-001
- PBK-PROC-WORK-WORKFLOW-001
domain: process
authority: human
dispatched_roles:
- ROL-EXPLORER-001
- ROL-PLANNER-001
- ROL-TEST-WRITER-001
- ROL-IMPLEMENTER-001
category: CAT-PROC-DISPATCH-001
edges:
- target: PHA-ORCH-003
  type: CONTAINS
- target: PHA-ORCH-002
  type: CONTAINS
- target: ROL-IMPLEMENTER-001
  type: DISPATCHES
- target: PBK-PROC-WORK-WORKFLOW-001
  type: PRECEDES
- target: ROL-TEST-WRITER-001
  type: DISPATCHES
- target: ROL-EXPLORER-001
  type: DISPATCHES
- target: PHA-ORCH-004
  type: CONTAINS
- target: ROL-PLANNER-001
  type: DISPATCHES
- target: CAT-PROC-DISPATCH-001
  type: BELONGS_TO
- target: PHA-ORCH-001
  type: CONTAINS
---
# Playbook: Orchestrator dispatch with named workers

- **No nested dispatch (structural, not optional).** Only the main session orchestrates. A dispatched worker cannot spawn sub-agents, so the lead->worker recursion older playbooks once described cannot execute. The main session owns scope estimation, partitioning, roll-up, and the entire re-partition loop -- one level deep; workers receive a locked partition, run their phase, and return. Workers never spawn workers.
- The four phases dispatch named workers in strict sequence; per-phase content is in CONTAINS-linked Phase nodes: `PHA-ORCH-001` Explore (ROL-EXPLORER-001), `PHA-ORCH-002` Plan (ROL-PLANNER-001), `PHA-ORCH-003` Test skeletons (ROL-TEST-WRITER-001), `PHA-ORCH-004` Implement (ROL-IMPLEMENTER-001).
- Spawn workers in the foreground. Foreground blocks the input prompt while the worker runs, which is the intended UX: the user cannot send mid-dispatch instructions that desync the pipeline.
- The master orchestrator owns all user approvals. After the planner returns, present the plan and ask for the plan gate with `request_gate_approval`. After the test-writer returns, present test class names and counts only and ask for the tests gate. Workers never interact with the user.
- Workers inherit the parent's mode and gates (ADR 0021): a child session starts with a copy of the parent's approved gates, so delegated work stays inside governance without any bypass flag.
- Skip the orchestrator pattern for small tasks (<5 files), Conversation / Debug / Review modes, and any session where the user explicitly requests single-session execution.
