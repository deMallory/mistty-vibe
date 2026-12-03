---
phase_id: PHA-BRAIN-002
node_type: Phase
source_attribution: writ-native
evidence: peer-reviewed
parent_playbook_id: PBK-PROC-BRAIN-001
confidence: peer-reviewed
staleness_window: 365
description: 'Enumerate known constraints (platform, language, deadline, existing
  code, dependencies). Name unknowns explicitly as questions to resolve before proposing
  approaches. Constraints determine which approaches are viable.

  '
project: writ
trigger: Second phase of PBK-PROC-BRAIN-001. Fires after PHA-BRAIN-001 restatement
  is confirmed.
rationale: Constraints that are not surfaced become implicit assumptions. Implicit
  assumptions produce designs that fail at implementation time.
tags:
- brainstorming
- constraints
- phase
- process
domain: process
authority: human
scope: session
name: Clarify constraints
statement: 'Clarify known constraints: platform, language, time, dependencies, prior
  art. Surface unknowns explicitly.'
last_validated: '2026-04-21'
position: 2
category: CAT-PROC-001
edges:
- target: CAT-PROC-001
  type: BELONGS_TO
---
# Phase 2: Clarify constraints

Non-retrievable. Bundle-only.
