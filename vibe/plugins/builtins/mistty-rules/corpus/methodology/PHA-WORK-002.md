---
phase_id: PHA-WORK-002
node_type: Phase
source_attribution: writ-native
evidence: peer-reviewed
parent_playbook_id: PBK-PROC-WORK-WORKFLOW-001
confidence: peer-reviewed
staleness_window: 180
description: 'Write the test skeleton files; present class names and counts only (the
  user can read the files). Work mode denies every non-test write until the tests
  gate is approved.

  '
project: writ
trigger: Second gate of PBK-PROC-WORK-WORKFLOW-001. Fires after the plan (PHA-WORK-001)
  is approved.
rationale: Reviewing tests before production code lets the user see the intended behavior
  contract before it is implemented; it is the TDD RED gate applied to the workflow.
tags:
- process
- work-mode
- test-skeletons
- phase
- gate
- tdd
domain: process
authority: human
scope: session
name: Test skeletons
statement: 'Write all test skeleton files to disk, then present only ''Test skeletons
  written: ClassName (N tests).'' Do not reproduce method names. Stop and ask the
  user to approve the tests gate (request_gate_approval) before any non-test write.'
last_validated: '2026-06-02'
position: 2
category: CAT-PROC-001
edges:
- target: CAT-PROC-001
  type: BELONGS_TO
---
# Phase: Test skeletons

Non-retrievable structural node of PBK-PROC-WORK-WORKFLOW-001 (gate 2 of 3), surfaced via CONTAINS.
Advance criterion: the user approves the tests gate.
