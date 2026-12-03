---
example_id: EXM-DEBUG-001
node_type: WorkedExample
evidence: peer-reviewed
before: 'Intermittent: about 1 in 50 cart checkouts produces a discount that''s double
  the expected value. Not reproducible locally under single-user load.'
project: writ
title: Debugging a totals-collector race
result: 'Phase 1: gathered evidence (MySQL binlog showed duplicate discount rows).
  Phase 2: pattern analysis (all failures had concurrent cart updates in same second).
  Phase 3: hypothesis (race in totals collector''s totals table write). Phase 4: wrote
  failing test simulating concurrent update, minimal fix added SELECT FOR UPDATE,
  test passes.'
scope: task
statement: Walk-through of backward root-cause tracing on a totals-collector race
  condition that manifests as intermittent wrong discount totals.
last_validated: '2026-04-21'
source_attribution: writ-native
confidence: peer-reviewed
staleness_window: 365
trigger: User requests an example of applying PBK-PROC-DEBUG-001 four-phase process
  to a multi-component bug.
applied_skill: PBK-PROC-DEBUG-001
rationale: Multi-component bugs are the hardest to debug; a worked example shows phase-by-phase
  evidence gathering, hypothesis, test-first fix.
tags:
- debugging
- example
- multi-component
- process
- worked
domain: process
authority: human
linked_skill: PBK-PROC-DEBUG-001
category: CAT-DISC-001
edges:
- target: CAT-DISC-001
  type: BELONGS_TO
- target: PBK-PROC-DEBUG-001
  type: DEMONSTRATES
- target: TEC-PROC-ROOTCAUSE-001
  type: DEMONSTRATES
---
# Worked example: Totals-collector race condition

Non-retrievable via standard pipeline. Explicit-lookup.
