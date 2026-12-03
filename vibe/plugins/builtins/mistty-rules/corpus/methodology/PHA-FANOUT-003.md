---
phase_id: PHA-FANOUT-003
node_type: Phase
source_attribution: writ-native
evidence: peer-reviewed
parent_playbook_id: PBK-PROC-AUDIT-FANOUT-001
confidence: peer-reviewed
staleness_window: 180
description: 'The main chat dispatches one worker per partition; each locks its
  partition as its scope, audits, returns a coverage-map. Over-budget partitions
  are re-partitioned by the main chat and dispatched as more workers.

  '
project: writ
trigger: Third phase of PBK-PROC-AUDIT-FANOUT-001. Fires after the main chat partitions
  the scope.
rationale: Each worker holds only its partition plus the rules its own retrieval
  surfaces; nothing accumulates in the main chat. Re-partitioning by the main chat
  bounds every worker's working set.
tags:
- audit
- fan-out
- delegate
- workers
- phase
- process
authority: human
domain: process
scope: session
name: Delegate
statement: The main chat dispatches one worker sub-agent per partition. Each worker
  locks partition.files as ITS scope, audits it, and returns its coverage-map --
  workers never spawn sub-agents. A partition that still exceeds budget is re-partitioned
  by the main chat and dispatched as more workers (the re-partition loop is the orchestrator's,
  one level), instead of overflowing.
last_validated: '2026-06-02'
position: 3
category: CAT-PROC-DISPATCH-001
edges:
- target: CAT-PROC-DISPATCH-001
  type: BELONGS_TO
---
# Phase: Delegate

Non-retrievable structural node of PBK-PROC-AUDIT-FANOUT-001 (phase 3 of 4), surfaced via CONTAINS.
