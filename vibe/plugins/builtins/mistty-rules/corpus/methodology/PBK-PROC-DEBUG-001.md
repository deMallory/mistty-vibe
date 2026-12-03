---
playbook_id: PBK-PROC-DEBUG-001
node_type: Playbook
evidence: peer-reviewed
project: writ
phase_ids: []
scope: task
statement: 'Four phases: investigate evidence, pattern analysis, hypothesis testing,
  implementation. If 3+ fixes fail: question architecture, don''t attempt fix #4.'
last_validated: '2026-04-21'
severity: high
source_attribution: writ-native
staleness_window: 365
confidence: battle-tested
trigger_keywords:
- hypothesis
- root-cause
- debugging
- quick fix
- stop patching
- skip the process
- fails unexpectedly
- test is failing
- why is this failing
- this is broken
- throws
- stack trace
- reproduce
- regression
- flake
- intermittent
trigger: 'When a bug is reported, a test fails unexpectedly, an error is observed,
  or a fix attempt has failed three or more times. In a reporter''s words: a test
  is failing, something throws a stack trace, or a failure is intermittent and hard
  to reproduce.'
rationale: Symptom-patching accumulates faster than root-cause fixing. The four-phase
  sequence forces evidence before action. The 3-fix rule prevents architectural problems
  from being misdiagnosed as tactical bugs.
tags:
- debugging
- hypothesis
- playbook
- process
- root-cause
preconditions: []
domain: process
authority: human
dispatched_roles:
- ROL-EXPLORER-001
category: CAT-PROC-001
floor_modes:
- debug
edges:
- target: TEC-PROC-ROOTCAUSE-001
  type: INVOKES
- target: ENF-PROC-DEBUG-001
  type: TEACHES
- target: TEC-PROC-HYPOTHESIS-001
  type: INVOKES
- target: PBK-PROC-DIAGNOSE-HEISENBUG-001
  type: INVOKES
- target: TEC-PROC-DEFENSE-DEPTH-001
  type: INVOKES
- target: ROL-EXPLORER-001
  type: DISPATCHES
- target: PBK-PROC-TDD-001
  type: PRECEDES
- target: PBK-PROC-DIAGNOSE-CRASH-STACKTRACE-001
  type: INVOKES
- target: CAT-PROC-001
  type: BELONGS_TO
- target: PBK-PROC-DIAGNOSE-FAILING-TEST-001
  type: INVOKES
---
# Playbook: Systematic debugging

## What a report sounds like

"Why is this failing?", "this is broken", "it only fails sometimes", "the bug keeps reappearing after a fix". A flake is a bug whose cause has not been found yet; an intermittent failure gets the same four phases as a deterministic one, and a bug that keeps reappearing is this playbook's home ground: recurrence is what the three-fix cap and Phase 1's root-cause discipline exist for. A reported symptom is the entry point to Phase 1, never a verdict.

## Four phases

1. **Investigate** — gather evidence. Logs, traces, reproducers, values at each step.
2. **Pattern** — what's common across failures? What's different across non-failures?
3. **Hypothesis** — form a testable hypothesis. Write a failing test that captures the bug.
4. **Implement** — minimal fix. Watch test pass. Regression-test adjacent functionality. When the cause was an invalid value crossing components, add the layers from TEC-PROC-DEFENSE-DEPTH-001 so the same value cannot re-enter by another path.

## Who does the work

Phases 1-2 are read-only runtime investigation: dispatch the read-only worker (`ROL-EXPLORER-001`) on the runtime source, which is the debug side of the one investigation engine
(`SKL-PROC-INVESTIGATE-001`). There is no separate debugger role and there should not be one.
Phases 3-4 are the failing test and the minimal fix, which is `PBK-PROC-TDD-001` (already PRECEDES
from here); that playbook names the workers who write the test and the fix.

## The 3-fix rule

Three failed fix attempts = architectural problem. Stop patching. Re-examine the design.

## Red flags

- "Quick fix for now, investigate later."
- "Just try X and see if it works."
- "Emergency, skip the process."
