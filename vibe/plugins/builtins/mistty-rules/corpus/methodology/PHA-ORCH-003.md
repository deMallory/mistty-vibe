---
phase_id: PHA-ORCH-003
node_type: Phase
source_attribution: writ-native
evidence: peer-reviewed
parent_playbook_id: PBK-PROC-ORCHESTRATOR-001
confidence: peer-reviewed
staleness_window: 180
description: 'Foreground-dispatch the test-writer worker (ROL-TEST-WRITER-001); the
  master presents counts and asks the user to approve the tests gate. Corresponds
  to work-mode testing (PHA-WORK-002).

  '
project: writ
trigger: Third phase of PBK-PROC-ORCHESTRATOR-001. Fires after the plan is approved.
rationale: Test authoring in its own session enforces TDD ordering; the master gates
  on the user before implementation, mirroring the manual work-mode test-skeletons
  gate.
tags:
- process
- orchestrator
- test-skeletons
- phase
- dispatch
- gate
- tdd
domain: process
authority: human
scope: session
name: Test skeletons
statement: Dispatch the test-writer worker (large4-worker, foreground) to lay down
  the test skeletons. When it returns, the master presents class names and counts
  only and asks the user to approve the tests gate.
last_validated: '2026-06-02'
position: 3
category: CAT-PROC-DISPATCH-001
edges:
- target: CAT-PROC-DISPATCH-001
  type: BELONGS_TO
---
# Phase: Test skeletons

Non-retrievable structural node of PBK-PROC-ORCHESTRATOR-001 (phase 3 of 4), surfaced via CONTAINS.
