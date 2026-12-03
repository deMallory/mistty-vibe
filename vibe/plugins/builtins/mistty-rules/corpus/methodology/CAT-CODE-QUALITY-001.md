---
category_id: CAT-CODE-QUALITY-001
node_type: Category
parent: CAT-CODE-001
evidence: peer-reviewed
staleness_window: 365
confidence: peer-reviewed
description: Code quality category.
project: writ
trigger: Routing metadata for the Code quality category; not retrievable.
rationale: Categories carry routing metadata so retrieval routing is graph data, not
  hardcoded exclusion (Phase 0 Move-B).
routes:
- semantic
domain: routing
authority: human
scope: global
name: Code quality
statement: Members of CAT-CODE-QUALITY-001 surface via routes [semantic].
last_validated: '2026-06-12'
edges:
- target: CAT-CODE-001
  type: BELONGS_TO
---
# Category: Code quality

Routing category `CAT-CODE-QUALITY-001`. Routes: semantic. Parent: CAT-CODE-001.
