---
antipattern_id: ANT-PROC-TDD-003
node_type: AntiPattern
severity: high
source_attribution: writ-native
evidence: peer-reviewed
confidence: peer-reviewed
staleness_window: 365
trigger_keywords:
- test-only methods
- public surface
- coupled to implementation
project: writ
counter_nodes:
- PBK-PROC-TDD-001
trigger: When a test calls private/internal methods (e.g., Python `_name` prefix,
  or class-private fields exposed only for test access).
rationale: Tests that reach internals break on refactor even when behavior is unchanged.
  A test that tests behavior should not care how the behavior is produced internally.
tags:
- anti-pattern
- encapsulation
- process
- tdd
- test-only-method
domain: process
authority: human
named_in: writ-methodology:testing-anti-patterns
scope: task
statement: 'Test-only methods: production code gains a public surface that exists
  only so tests can reach internal state. The test is then coupled to implementation,
  not behavior.'
last_validated: '2026-04-21'
category: CAT-DISC-001
edges:
- target: CAT-DISC-001
  type: BELONGS_TO
- target: PBK-PROC-TDD-001
  type: COUNTERS
---
# Anti-pattern: Test-only methods

## The smell

Public method, field, or getter added "just so tests can verify X." Removed in refactor → tests break, production unaffected.

## Counter

Test through the public interface. If behavior is hard to reach through public methods, the public interface is missing something the user of the class also needs — not just the test.
