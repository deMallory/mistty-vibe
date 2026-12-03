---
skill_id: SKL-PROC-PLAN-001
node_type: Skill
severity: high
source_attribution: writ-native
evidence: peer-reviewed
confidence: peer-reviewed
staleness_window: 365
trigger_keywords:
- placeholder
- implementation plan
- TBD
project: writ
trigger: When a user's approved design must be converted into an implementation plan
  with concrete steps, file paths, and complete code per step.
rationale: Placeholder-laden plans transfer the design decision to the implementer's
  interpretation. Complete plans are reproducible and auditable; placeholder plans
  are aspirational fiction.
tags:
- exact-paths
- placeholders-forbidden
- planning
- process
- tdd-integrated
domain: process
authority: human
scope: task
always_on: true
statement: Write bite-sized implementation plans with exact file paths, complete code
  blocks, exact commands with expected output. Never use placeholders (TBD, TODO,
  'similar to task N', 'fill in later').
last_validated: '2026-04-21'
category: CAT-PROC-001
floor_modes:
- conversation
- debug
- review
- work
- investigate
edges:
- target: PBK-PROC-SDD-001
  type: PRECEDES
- target: CAT-PROC-001
  type: BELONGS_TO
- target: PBK-PROC-PLAN-001
  type: TEACHES
- target: ENF-PROC-PLAN-001
  type: TEACHES
- target: PBK-PROC-TDD-001
  type: PRECEDES
- target: SKL-PROC-EXEC-001
  type: PRECEDES
---
# Skill: Write a no-placeholder plan

## Forbidden content in plans

- TBD, TODO, "implement later"
- "Add appropriate error handling"
- "Write tests for the above"
- "Similar to Task N"
- Vague step descriptions without code

## Required content

Exact file paths. Complete code blocks per step. Exact commands with expected output. Self-review against spec after writing.
