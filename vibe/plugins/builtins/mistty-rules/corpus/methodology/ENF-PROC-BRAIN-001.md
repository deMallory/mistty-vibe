---
rule_id: ENF-PROC-BRAIN-001
node_type: Rule
evidence: peer-reviewed
project: writ
mandatory: true
mechanical_enforcement_path: vibe/core/governance/policy.py (work mode refuses edits
  until the plan gate is approved)
scope: session
always_on: false
statement: In Work mode, no code-producing action is permitted before a design artifact
  exists and has been approved by the user. Applies to every project regardless of
  perceived simplicity.
last_validated: '2026-04-21'
rationalization_counters: '[{"thought": "This task is obviously simple.", "counter":
  "Every project goes through brainstorm. ''Obvious'' is your read, not the user''s."},
  {"thought": "User already told me what they want.", "counter": "User described a
  wish. Design is your synthesis with trade-offs."}, {"thought": "I''ll brainstorm
  after writing a prototype.", "counter": "Prototype-then-design inverts the discipline.
  The rule says design-then-prototype, always."}, {"thought": "Emergency \u2014 no
  time for brainstorm.", "counter": "Emergency is exactly when skipping process fails.
  Process is a compressor, not a tax."}]'
severity: critical
applicability_scope: []
source_attribution: writ-native
staleness_window: 365
confidence: peer-reviewed
enforcement: 'vibe/core/governance/policy.py decide(): in work mode every edit is
  refused until the plan gate is approved; the refusal names /mistty approve plan.'
trigger_keywords: []
trigger: 'In Work mode: when the agent attempts any code-producing tool call (Write,
  Edit, Bash with destructive verbs) before a design has been approved for the current
  task.'
pass_example: Agent in Work mode receives 'refactor this function to use async.' Presents
  3 approaches with trade-offs, asks clarifying questions, waits for the user to
  approve the plan gate, then emits Write. Gate permits the write because the plan
  gate is approved.
rationale: The canonical failure mode of agentic coding is premature implementation
  on tasks the agent considered simple. This rule makes 'too simple' impossible as
  a rationalization — the gate fires regardless of task size.
tags:
- approval-gate
- brainstorming
- enforcement
- process
- work-mode
red_flag_thoughts:
- Too simple for brainstorm
- I'll design as I code
- Just this once
- Let me start and adjust
violation: Agent in Work mode receives 'refactor this function to use async.' Without
  presenting approaches or waiting for approval, emits Write(src/api.py, ...). Gate
  denies the write; the session log records the attempt.
domain: process
authority: human
category: CAT-PROC-001
edges:
- target: CAT-PROC-001
  type: BELONGS_TO
- target: ENF-PROC-PLAN-001
  type: PRECEDES
- target: PBK-PROC-BRAIN-001
  type: GATES
- target: SKL-PROC-BRAIN-001
  type: GATES
---
Rationalization counters are also represented as standalone Rationalization nodes (the RAT-BRAIN rationalization family, e.g. RAT-BRAIN-001) attached via ATTACHED_TO edges — the graph representation is canonical; the inline rationalization_counters field above is a render convenience for always-on summary injection per schema proposal rationalization-representation section.
