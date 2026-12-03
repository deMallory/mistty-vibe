---
antipattern_id: ANT-PROC-TDD-005
node_type: AntiPattern
severity: high
source_attribution: writ-native
evidence: peer-reviewed
confidence: battle-tested
staleness_window: 365
trigger_keywords:
- test-after
- pass trivially
- sunk cost
project: writ
counter_nodes:
- PBK-PROC-TDD-001
- ENF-PROC-TDD-001
trigger: When the agent writes production code first and adds tests afterward (test-after),
  or rationalizes that 'tests after achieve the same purpose.'
rationale: Test-first forces clear interface design before implementation. Test-after
  forces tests to accommodate whatever got implemented. The former catches design
  errors; the latter ratifies them.
tags:
- anti-pattern
- process
- tdd
- test-after
- test-first-discipline
domain: process
authority: human
named_in: writ-methodology:test-driven-development
scope: task
statement: 'Test-after: tests written after code become confirmations of what was
  built, not specifications of what should be built. They pass trivially and miss
  design-level errors.'
last_validated: '2026-04-21'
category: CAT-DISC-001
edges:
- target: ENF-PROC-TDD-001
  type: COUNTERS
- target: PBK-PROC-TDD-001
  type: COUNTERS
- target: CAT-DISC-001
  type: BELONGS_TO
---
# Anti-pattern: Test after implementation

## The rationalizations

- "I already manually tested it."
- "Tests after achieve the same purpose."
- "Deleting X hours of work to restart is wasteful."
- "The code works, the tests will just confirm."

## The counter

Delete the code. Write the test first. Watch it fail. Then write the code. No exceptions for sunk cost.
