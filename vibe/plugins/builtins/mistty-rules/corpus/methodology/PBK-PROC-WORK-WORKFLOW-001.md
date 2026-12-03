---
playbook_id: PBK-PROC-WORK-WORKFLOW-001
node_type: Playbook
source_commit: pending
evidence: vibe/core/governance/policy.py refuses edits until the mode's gates are
  approved; work mode needs the plan gate, then the tests gate
project: writ
phase_ids:
- PHA-WORK-001
- PHA-WORK-002
- PHA-WORK-003
scope: session
always_on: false
statement: 'Work mode runs three sequential gates: (1) write plan.md with the four
  required sections and capabilities.md in the session''s plan folder, present, then
  open the plan gate: call the request_gate_approval tool and let the user choose.
  (2) Write test skeleton files to disk, present class names and counts only, then
  open the tests gate the same way. (3) Implement. Never write non-test
  files before the tests gate is approved.'
last_validated: '2026-05-20'
severity: high
source_attribution: writ-1.4.0-migration
staleness_window: 180
confidence: peer-reviewed
trigger_keywords:
- work mode
- gates
- test skeleton
- plan.md
- approved
trigger: When the session mode is set to Work and a feature, refactor, or bug-fix
  task is about to begin.
rationale: The three-gate sequence is the contract that lets the user inspect the
  plan before any code is committed and the tests before any production code lands.
  Skipping a gate means the user reviews a finished implementation rather than a design
  they could still steer.
tags:
- process
- work-mode
- gates
preconditions:
- SKL-PROC-MODE-001
domain: process
authority: human
dispatched_roles: []
category: CAT-PROC-001
floor_modes:
- work
edges:
- target: PHA-WORK-003
  type: CONTAINS
- target: PHA-WORK-001
  type: CONTAINS
- target: CAT-PROC-001
  type: BELONGS_TO
- target: PHA-WORK-002
  type: CONTAINS
- target: PBK-PROC-TDD-001
  type: PRECEDES
---
# Playbook: Work-mode three-gate pipeline

Three sequential gates. Each phase's content is a CONTAINS-linked Phase node:

1. `PHA-WORK-001` — Plan: write plan.md (four sections) + capabilities.md in the session's plan folder, present, await the plan gate.
2. `PHA-WORK-002` — Test skeletons: write tests, present class names + counts only, await the tests gate.
3. `PHA-WORK-003` — Implementation: write production code in dependency order, check off capabilities.

- Gate approval is the user's, not the agent's. Present the artifact, then call `request_gate_approval` and let the user choose; the answer applies the matching `/mistty approve` command. Never approve a gate yourself.
- Phase boundaries are mechanical. The plan gate denies every edit outside the session's plan folder before approval; the tests gate denies every non-test write before approval. A denial applies to ALL files, not just the one denied (see SKL-PROC-WRIT-FAILURE-001).
- The refusal message names the exit: `Work mode refuses this edit until you approve the plan: /mistty approve plan`, and likewise for the tests gate.
- This pipeline is what ONE session does; it dispatches nobody. `PBK-PROC-ORCHESTRATOR-001` is the dispatch form of the same three gates and it names the four workers.
