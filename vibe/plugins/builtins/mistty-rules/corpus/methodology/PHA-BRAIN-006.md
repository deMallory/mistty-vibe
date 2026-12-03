---
phase_id: PHA-BRAIN-006
node_type: Phase
source_attribution: writ-native
evidence: peer-reviewed
parent_playbook_id: PBK-PROC-BRAIN-001
confidence: peer-reviewed
staleness_window: 365
description: 'Batch all clarifying questions about scope, edge cases, constraints,
  or trade-off preferences into a single message. If no questions: state so explicitly
  — silence is not the same as confirmed.'
project: writ
trigger: Sixth phase of PBK-PROC-BRAIN-001. Fires after visual companion is handled
  (offered and responded to, or skipped).
rationale: Batching clarifications lets the user answer in one pass. Unbatched one-at-a-time
  Q&A drags the brainstorm out and exhausts the user.
tags:
- brainstorming
- clarification
- phase
- process
domain: process
authority: human
scope: session
name: Ask clarifying questions
statement: Ask clarifying questions. Batched, not one at a time. Only after the visual
  companion phase has resolved, so questions are not bundled with the visual offer.
last_validated: '2026-04-21'
position: 6
category: CAT-PROC-001
edges:
- target: CAT-PROC-001
  type: BELONGS_TO
---
# Phase 6: Ask clarifying questions

Non-retrievable. Bundle-only.
