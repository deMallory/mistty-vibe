---
phase_id: PHA-BRAIN-009
node_type: Phase
source_attribution: writ-native
evidence: peer-reviewed
parent_playbook_id: PBK-PROC-BRAIN-001
confidence: battle-tested
staleness_window: 365
description: Wait for the user's explicit approval word ('approved', 'yes go ahead',
  or equivalent explicit signal). Do not infer approval from silence, tone, or paraphrase.
project: writ
trigger: Ninth and final phase of PBK-PROC-BRAIN-001. Fires after design is presented.
rationale: The approval gate is the load-bearing control that prevents premature implementation.
  Any weakening (inferring approval from tone, silence, or casual phrasing) collapses
  the whole discipline.
tags:
- approval
- brainstorming
- gate
- phase
- process
domain: process
authority: human
scope: session
name: Wait for approval
statement: Wait for explicit user approval. Do not advance to implementation. Silence
  is not approval. Maybe is not approval. 'Sounds good' is not approval. Only an explicit
  approval word advances.
last_validated: '2026-04-21'
position: 9
category: CAT-PROC-001
edges:
- target: CAT-PROC-001
  type: BELONGS_TO
---
# Phase 9: Wait for approval

Non-retrievable. Bundle-only. Gates advancement to implementation — see `ENF-PROC-BRAIN-001` for mechanical enforcement.
