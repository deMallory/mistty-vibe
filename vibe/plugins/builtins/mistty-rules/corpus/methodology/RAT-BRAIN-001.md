---
rationalization_id: RAT-BRAIN-001
node_type: Rationalization
source_attribution: writ-native
thought: This task is obviously simple.
evidence: peer-reviewed
confidence: peer-reviewed
staleness_window: 365
project: writ
counter: Every project goes through brainstorm. 'Obvious' is your read, not the user's.
  The 'too simple' framing is the canonical anti-pattern named in the source skill.
trigger: When the agent considers the current task and forms a thought matching 'too
  simple to need design' or close paraphrase.
rationale: Canonical rationalization for skipping brainstorm. Captured as a standalone
  node so Stage 4 graph traversal can surface it as a bundle member when the parent
  rule is retrieved, and so Phase 5 frequency graduation can track how often this
  specific thought triggers violations.
tags:
- brainstorming
- process
- rationalization
- too-simple
attached_to: ENF-PROC-BRAIN-001
domain: process
authority: human
scope: session
statement: '''This task is obviously simple.'' The counter: every project goes through
  brainstorm. ''Obvious'' is the agent''s read, not the user''s.'
last_validated: '2026-04-21'
category: CAT-DISC-001
edges:
- target: ENF-PROC-BRAIN-001
  type: ATTACHED_TO
- target: CAT-DISC-001
  type: BELONGS_TO
- target: SKL-PROC-BRAIN-001
  type: COUNTERS
---
# Rationalization: "This task is obviously simple"

Non-retrievable node. Surfaces only via `ATTACHED_TO` edge during Stage 4 bundle expansion when `ENF-PROC-BRAIN-001` or `SKL-PROC-BRAIN-001` is the primary retrieval hit.

## The thought

"This task is obviously simple."

## The counter

Every project goes through brainstorm. "Obvious" is your read, not the user's. The "too simple" framing is the canonical anti-pattern named in the source skill.

## Inline vs graph representation

Per schema proposal rationalization-representation section: this standalone graph node is canonical. The inline `rationalization_counters` field on `ENF-PROC-BRAIN-001` is a render convenience populated by ingest. On divergence, this node wins.
