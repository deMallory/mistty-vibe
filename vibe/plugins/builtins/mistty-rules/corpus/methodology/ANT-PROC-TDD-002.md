---
antipattern_id: ANT-PROC-TDD-002
node_type: AntiPattern
severity: high
source_attribution: writ-native
evidence: peer-reviewed
confidence: peer-reviewed
staleness_window: 365
trigger_keywords:
- testing the mock
- mock the collaborators
- real output values
project: writ
counter_nodes:
- PBK-PROC-TDD-001
trigger: When a test uses a mock for the very function or class it claims to verify.
rationale: Mocks exist to isolate collaborators, not the subject under test. Mocking
  the subject replaces behavior verification with call-pattern verification, which
  is vacuous.
tags:
- anti-pattern
- mock
- process
- tdd
- testing-the-mock
domain: process
authority: human
named_in: writ-methodology:testing-anti-patterns
scope: task
statement: 'Testing the mock instead of the behavior: the test asserts that the mock
  was called with certain arguments instead of that the real code produces correct
  output. Passes when the real code is broken.'
last_validated: '2026-04-21'
category: CAT-DISC-001
edges:
- target: PBK-PROC-TDD-001
  type: COUNTERS
- target: CAT-DISC-001
  type: BELONGS_TO
---
# Anti-pattern: Testing the mock

## The smell

`mock.assert_called_with(expected_args)` as the primary assertion. No assertion against real output. Real code could be returning wrong values; test still passes.

## Counter

Mock the collaborators, not the subject. Assert on real output values. If you can't avoid mocking the subject, the test design is wrong — consider integration-level test instead.
