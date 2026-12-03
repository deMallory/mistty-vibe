---
phase_id: PHA-FANOUT-002
node_type: Phase
source_attribution: writ-native
evidence: peer-reviewed
parent_playbook_id: PBK-PROC-AUDIT-FANOUT-001
confidence: peer-reviewed
staleness_window: 180
description: 'Partitioning tiles the locked scope into per-worker chunks within
  the LOC/file budget; oversized files become their own partition, dispatched as their
  own worker by the main chat.

  '
project: writ
trigger: Second phase of PBK-PROC-AUDIT-FANOUT-001. Fires when the scope estimate recommends
  more than one worker.
rationale: Partitioning to a per-worker budget caps every worker's working set; the
  tiling is what lets a multi-million-line repo be covered without any agent overflowing.
tags:
- audit
- fan-out
- partition
- budget
- phase
- process
authority: human
domain: process
scope: session
name: Partition
statement: Tile the locked scope into per-worker chunks, each
  within the LOC and file-count budget. A file flagged oversized becomes its own partition,
  dispatched as its own worker by the main chat.
last_validated: '2026-06-02'
position: 2
category: CAT-PROC-DISPATCH-001
edges:
- target: CAT-PROC-DISPATCH-001
  type: BELONGS_TO
---
# Phase: Partition

Non-retrievable structural node of PBK-PROC-AUDIT-FANOUT-001 (phase 2 of 4), surfaced via CONTAINS.
