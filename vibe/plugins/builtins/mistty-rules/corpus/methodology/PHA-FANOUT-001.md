---
phase_id: PHA-FANOUT-001
node_type: Phase
source_attribution: writ-native
evidence: peer-reviewed
parent_playbook_id: PBK-PROC-AUDIT-FANOUT-001
confidence: peer-reviewed
staleness_window: 180
description: 'Lock the target as the coverage scope, estimate its size, compute recommended_workers.
  Decide: audit directly (<=1) or partition.

  '
project: writ
trigger: First phase of PBK-PROC-AUDIT-FANOUT-001. Fires when the main chat begins
  an at-scale audit.
rationale: The locked scope makes the coverage denominator ungameable; the estimate
  decides whether one context budget suffices or partitioning is required before any
  reading begins.
tags:
- audit
- fan-out
- estimate
- scope
- phase
- process
authority: human
domain: process
scope: session
name: Estimate
statement: The main chat locks the whole target as the coverage scope and estimates
  its size, reporting file_count, total_loc, and recommended_workers
  = ceil(total_loc / budget). If recommended_workers <= 1, audit directly; otherwise
  fan out.
last_validated: '2026-06-02'
position: 1
category: CAT-PROC-DISPATCH-001
edges:
- target: CAT-PROC-DISPATCH-001
  type: BELONGS_TO
---
# Phase: Estimate

Non-retrievable structural node of PBK-PROC-AUDIT-FANOUT-001 (phase 1 of 4), surfaced via CONTAINS.
