---
category_id: CAT-PROC-DISPATCH-001
node_type: Category
parent: CAT-PROC-001
evidence: peer-reviewed
staleness_window: 365
confidence: peer-reviewed
description: Dispatch and orchestration category.
project: writ
trigger: Routing metadata for the Dispatch and orchestration category; not retrievable.
rationale: Categories carry routing metadata so retrieval routing is graph data, not
  hardcoded exclusion (Phase 0 Move-B).
routes:
- state
- action
- pull
domain: routing
authority: human
scope: global
name: Dispatch and orchestration
statement: Members of CAT-PROC-DISPATCH-001 surface via routes [state, action, pull].
last_validated: '2026-06-12'
edges:
- target: CAT-PROC-001
  type: BELONGS_TO
---
# Category: Dispatch and orchestration

Routing category `CAT-PROC-DISPATCH-001`. Routes: state, action, pull. Parent: CAT-PROC-001.
