---
phase_id: PHA-ORCH-001
node_type: Phase
source_attribution: writ-native
evidence: peer-reviewed
parent_playbook_id: PBK-PROC-ORCHESTRATOR-001
confidence: peer-reviewed
staleness_window: 180
description: 'Foreground-dispatch the read-only worker (ROL-EXPLORER-001) to report
  structure, patterns, and relevant files. No user gate; feeds the plan phase.

  '
project: writ
trigger: First phase of PBK-PROC-ORCHESTRATOR-001. Fires after the master sets work
  mode.
rationale: Exploration is its own dispatch so the planner receives unbiased codebase
  facts and the master's context stays clean for coordination.
tags:
- process
- orchestrator
- explore
- phase
- dispatch
domain: process
authority: human
scope: session
name: Explore
statement: 'Dispatch the read-only worker (large4-review, foreground) to gather the
  codebase facts a planner needs: structure, framework, conventions, and the files
  relevant to the task. The child session inherits the parent''s governance state
  (ADR 0021).'
last_validated: '2026-06-02'
position: 1
category: CAT-PROC-DISPATCH-001
edges:
- target: CAT-PROC-DISPATCH-001
  type: BELONGS_TO
---
# Phase: Explore

Non-retrievable structural node of PBK-PROC-ORCHESTRATOR-001 (phase 1 of 4), surfaced via CONTAINS.
Folds into work-mode planning (PHA-WORK-001); the orchestrator splits it out as its own worker.
