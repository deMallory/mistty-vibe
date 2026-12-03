---
phase_id: PHA-ORCH-004
node_type: Phase
source_attribution: writ-native
evidence: peer-reviewed
parent_playbook_id: PBK-PROC-ORCHESTRATOR-001
confidence: peer-reviewed
staleness_window: 180
description: 'Foreground-dispatch the implementer worker (ROL-IMPLEMENTER-001) to
  write production code + update capabilities.md. Corresponds to work-mode implementation
  (PHA-WORK-003).

  '
project: writ
trigger: Final phase of PBK-PROC-ORCHESTRATOR-001. Fires after the test-skeletons
  gate is approved.
rationale: Implementation lands last and in isolation; the worker writes freely because
  the master already secured both approvals, so no gate is bypassed that the user
  did not clear.
tags:
- process
- orchestrator
- implement
- phase
- dispatch
domain: process
authority: human
scope: session
name: Implement
statement: Dispatch the implementer worker (large4-worker, foreground) to write
  production code and update capabilities. The child session inherits the parent's
  approved gates (ADR 0021); the master integrates the result.
last_validated: '2026-06-02'
position: 4
category: CAT-PROC-DISPATCH-001
edges:
- target: CAT-PROC-DISPATCH-001
  type: BELONGS_TO
---
# Phase: Implement

Non-retrievable structural node of PBK-PROC-ORCHESTRATOR-001 (phase 4 of 4), surfaced via CONTAINS.
