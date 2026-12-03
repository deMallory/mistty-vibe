---
phase_id: PHA-BRAIN-004
node_type: Phase
source_attribution: writ-native
evidence: peer-reviewed
parent_playbook_id: PBK-PROC-BRAIN-001
confidence: peer-reviewed
staleness_window: 365
description: 'For each proposed approach, name what it''s good at and what it costs.
  At minimum: one pro, one con. Preferred: pro and con tied to the user''s stated
  constraints.'
project: writ
trigger: Fourth phase of PBK-PROC-BRAIN-001. Fires after approaches are proposed.
rationale: Approaches without trade-offs are suggestions. Trade-offs make the choice
  legible and let the user pick based on their actual priorities.
tags:
- brainstorming
- phase
- process
- trade-offs
domain: process
authority: human
scope: session
name: Name trade-offs
statement: For each approach, state what it is good at and what it costs. Trade-offs
  are the design decision the user is being asked to make.
last_validated: '2026-04-21'
position: 4
category: CAT-PROC-001
edges:
- target: CAT-PROC-001
  type: BELONGS_TO
---
# Phase 4: Name trade-offs

Non-retrievable. Bundle-only.
