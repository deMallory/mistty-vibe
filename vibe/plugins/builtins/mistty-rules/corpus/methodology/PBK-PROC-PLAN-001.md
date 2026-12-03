---
playbook_id: PBK-PROC-PLAN-001
node_type: Playbook
evidence: peer-reviewed
project: writ
phase_ids: []
scope: task
always_on: true
statement: Map the file structure, decompose into bite-sized tasks with complete code
  per step, integrate TDD per task, self-review the plan before presenting.
last_validated: '2026-04-21'
severity: high
source_attribution: writ-native
staleness_window: 365
confidence: peer-reviewed
trigger_keywords:
- decompose
- bite-sized
- implementation plan
- self-review
trigger: When an approved design is ready to be decomposed into a concrete implementation
  plan.
rationale: A single-pass plan that maps structure before decomposing produces coherent,
  task-level-reproducible artifacts. Iterating in the middle of writing the plan produces
  inconsistency.
tags:
- bite-sized
- planning
- playbook
- process
- self-review
- tdd
preconditions:
- SKL-PROC-BRAIN-001
domain: process
authority: human
dispatched_roles: []
category: CAT-PROC-001
floor_modes:
- conversation
- debug
- review
- work
- investigate
edges:
- target: ENF-PROC-PLAN-001
  type: TEACHES
- target: PBK-PROC-TDD-001
  type: PRECEDES
- target: CAT-PROC-001
  type: BELONGS_TO
---
# Playbook: Write a plan

## Order of operations

1. Map file structure — which files will be touched, created, deleted.
2. Decompose — break work into bite-sized tasks.
3. Per task: exact paths, complete code, test first (TDD integrated).
4. Self-review — placeholder scan, spec coverage, type consistency, contradictions.
5. Present.

## No placeholders

See `SKL-PROC-PLAN-001` for the blocklist.
