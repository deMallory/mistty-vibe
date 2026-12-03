---
category_id: CAT-COMM-EDIT-001
node_type: Category
parent: CAT-COMM-001
evidence: peer-reviewed
staleness_window: 365
confidence: peer-reviewed
description: Editorial design category.
project: writ
trigger: Routing metadata for the Editorial Design category; not retrievable.
rationale: Categories carry routing metadata so retrieval routing is graph data, not
  hardcoded exclusion (Phase 0 Move-B). Editorial design rules are consultative craft
  knowledge retrieved by query relevance, unlike the always_on communication output
  gates under CAT-COMM-001.
routes:
- semantic
domain: routing
authority: human
scope: global
name: Editorial Design
statement: Members of CAT-COMM-EDIT-001 surface via routes [semantic].
last_validated: '2026-08-01'
edges:
- target: CAT-COMM-001
  type: BELONGS_TO
---
# Category: Editorial Design

Routing category `CAT-COMM-EDIT-001`. Routes: semantic. Parent: CAT-COMM-001.
