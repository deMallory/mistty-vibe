---
phase_id: PHA-FANOUT-004
node_type: Phase
source_attribution: writ-native
evidence: peer-reviewed
parent_playbook_id: PBK-PROC-AUDIT-FANOUT-001
confidence: peer-reviewed
staleness_window: 180
description: 'Coverage roll-up + finding aggregation: dedup, resolve contradictions,
  coverage-aware attention ranking, then synthesize. reconciled=false means a partition
  drifted -- investigate before trusting the number.

  '
project: writ
trigger: Final phase of PBK-PROC-AUDIT-FANOUT-001. Fires after the partition workers
  return their coverage-maps.
rationale: Roll-up reconstructs whole-project coverage from isolated worker sessions
  and proves breadth of attention; an under-covered clean-looking region must rank
  HIGH, not be mistaken for safe.
tags:
- audit
- fan-out
- rollup
- aggregate
- coverage
- synthesis
- phase
- process
authority: human
domain: process
scope: session
name: Roll up
statement: 'The main chat runs the coverage roll-up (global coverage + reconciled + synthesis
  verdict), then aggregates findings: dedup overlapping findings, resolve or escalate
  every contradiction (never average away), and rank regions by coverage gap first
  then error density. Synthesize only after contradictions are addressed.'
last_validated: '2026-06-02'
position: 4
category: CAT-PROC-DISPATCH-001
edges:
- target: CAT-PROC-DISPATCH-001
  type: BELONGS_TO
---
# Phase: Roll up

Non-retrievable structural node of PBK-PROC-AUDIT-FANOUT-001 (phase 4 of 4), surfaced via CONTAINS.
Roll-up sums PRESENCE signals (breadth), never depth or correctness.
