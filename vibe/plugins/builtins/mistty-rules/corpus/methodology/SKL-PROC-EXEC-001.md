---
skill_id: SKL-PROC-EXEC-001
node_type: Skill
severity: high
source_attribution: writ-native
evidence: peer-reviewed
confidence: peer-reviewed
staleness_window: 365
trigger_keywords:
- execute
- verification
- blocker
- plan
project: writ
trigger: When an approved implementation plan exists and must be executed task-by-task
  in a separate session, with per-task verification.
rationale: Execution without per-task verification silently accumulates defects. Stopping
  on blockers prevents partial-completion states that are expensive to unwind.
tags:
- blockers
- execution
- plan
- process
- verification
domain: process
authority: human
scope: task
statement: 'Load the plan, review it for gaps, execute tasks in order, verify each
  before the next. On blocker: STOP and ask — never work around.'
last_validated: '2026-04-21'
category: CAT-PROC-001
edges:
- target: PBK-PROC-SDD-001
  type: DEMONSTRATES
- target: CAT-PROC-001
  type: BELONGS_TO
- target: SKL-PROC-VERIFY-001
  type: DEMONSTRATES
---
# Skill: Execute an approved plan

## Load and review

Read the entire plan before starting. If gaps exist (undefined types, missing files, contradictions), STOP and ask — do not fill in.

## Execute in order

One task at a time. Verify each task's success criteria before moving to the next.

## On blocker

STOP and ask the user. Do not improvise a workaround. Blockers are design-level, not implementation-level.
