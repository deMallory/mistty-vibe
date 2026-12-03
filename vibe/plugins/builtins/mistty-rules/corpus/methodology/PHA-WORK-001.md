---
phase_id: PHA-WORK-001
node_type: Phase
source_attribution: writ-native
evidence: peer-reviewed
parent_playbook_id: PBK-PROC-WORK-WORKFLOW-001
confidence: peer-reviewed
staleness_window: 180
description: 'Write plan.md (## Files, ## Analysis, ## Rules Applied, ## Capabilities)
  and capabilities.md in the session''s plan folder, present a chat summary, and ask
  the user to approve the plan gate. Work mode denies every non-plan-folder write
  until then.

  '
project: writ
trigger: First gate of PBK-PROC-WORK-WORKFLOW-001. Fires when Work mode begins a feature,
  refactor, or bug-fix task.
rationale: The plan is the contract the user inspects and steers before any code is
  committed. Skipping it means the user reviews a finished implementation instead
  of a design.
tags:
- process
- work-mode
- plan
- phase
- gate
domain: process
authority: human
scope: session
name: Plan
statement: Write plan.md (the four required sections) and capabilities.md in the
  session's plan folder, present a summary, then stop and ask the user to approve
  the plan gate (request_gate_approval).
last_validated: '2026-06-02'
position: 1
category: CAT-PROC-001
edges:
- target: CAT-PROC-001
  type: BELONGS_TO
---
# Phase: Plan

Non-retrievable structural node of PBK-PROC-WORK-WORKFLOW-001 (gate 1 of 3), surfaced via CONTAINS.
Advance criterion: the user approves the plan gate.
