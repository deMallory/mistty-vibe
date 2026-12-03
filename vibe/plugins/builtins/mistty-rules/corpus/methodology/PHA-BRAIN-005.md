---
phase_id: PHA-BRAIN-005
node_type: Phase
source_attribution: writ-native
evidence: peer-reviewed
parent_playbook_id: PBK-PROC-BRAIN-001
confidence: peer-reviewed
staleness_window: 365
description: If the design has visual, spatial, or layout elements, offer a diagram/sketch
  as a separate message. Skip this phase if the design is purely logical/textual.
project: writ
trigger: Fifth phase of PBK-PROC-BRAIN-001. Fires when the design has spatial/visual/layout
  elements after trade-offs are named.
rationale: Visual elements are ambiguous in text. Offering a companion diagram gives
  the user the option to request clarity at low cost.
tags:
- brainstorming
- phase
- process
- visual
domain: process
authority: human
scope: session
name: Offer visual companion
statement: If the design has visual elements (UI, layout, state machines, data flows),
  offer a visual companion artifact in a separate message. Do not bundle the offer
  with clarifying questions.
last_validated: '2026-04-21'
position: 5
category: CAT-PROC-001
edges:
- target: CAT-PROC-001
  type: BELONGS_TO
---
# Phase 5: Offer visual companion

Non-retrievable. Optional — skip if design has no visual elements.
