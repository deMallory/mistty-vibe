---
antipattern_id: ANT-PROC-PLAN-001
node_type: AntiPattern
severity: high
source_attribution: writ-native
evidence: peer-reviewed
confidence: peer-reviewed
staleness_window: 365
trigger_keywords:
- placeholder content
- deferred design decision
- TBD
project: writ
counter_nodes:
- SKL-PROC-PLAN-001
- ENF-PROC-PLAN-001
trigger: When a plan contains placeholder content (TBD, TODO, 'similar to task N',
  'implement appropriate error handling', 'write tests for above').
rationale: The plan is a contract between design and implementation. Placeholders
  break the contract — they force the implementer to guess. Guesses drift from user
  intent.
tags:
- anti-pattern
- placeholder
- planning
- process
- tbd
authority: human
domain: process
named_in: writ-methodology:writing-plans
scope: task
statement: 'Placeholder content in plans: each placeholder is a deferred design decision
  transferred to the implementer as interpretation. Non-reproducible plans.'
last_validated: '2026-04-21'
category: CAT-DISC-001
edges:
- target: SKL-PROC-PLAN-001
  type: COUNTERS
- target: CAT-DISC-001
  type: BELONGS_TO
- target: ENF-PROC-PLAN-001
  type: COUNTERS
---
# Anti-pattern: Placeholder content

## Counter

Every step has: exact file path, complete code block, exact command. See `SKL-PROC-PLAN-001` and `TEC-PROC-SPEC-REVIEW-001` for the authoring + self-review discipline.
