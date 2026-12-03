---
phase_id: PHA-WORK-003
node_type: Phase
source_attribution: writ-native
evidence: peer-reviewed
parent_playbook_id: PBK-PROC-WORK-WORKFLOW-001
confidence: peer-reviewed
staleness_window: 180
description: 'Write production code in dependency order against the approved skeletons;
  update capabilities.md checkboxes. No gate follows; verification and finishing are
  separate playbooks.

  '
project: writ
trigger: Third phase of PBK-PROC-WORK-WORKFLOW-001. Fires after the test-skeletons
  gate (PHA-WORK-002) is approved.
rationale: Implementation lands last so the user has already approved both the design
  and the test contract; the gates guarantee nothing was written ahead of review.
tags:
- process
- work-mode
- implementation
- phase
domain: process
authority: human
scope: session
name: Implementation
statement: Implement files in dependency order, fleshing out the approved test skeletons,
  and check off completed items in capabilities.md as [x]. Only now may non-test files
  be written.
last_validated: '2026-06-02'
position: 3
category: CAT-PROC-001
edges:
- target: CAT-PROC-001
  type: BELONGS_TO
---
# Phase: Implementation

Non-retrievable structural node of PBK-PROC-WORK-WORKFLOW-001 (phase 3 of 3), surfaced via CONTAINS.
