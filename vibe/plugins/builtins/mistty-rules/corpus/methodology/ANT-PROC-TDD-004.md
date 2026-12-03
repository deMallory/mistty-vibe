---
antipattern_id: ANT-PROC-TDD-004
node_type: AntiPattern
severity: medium
source_attribution: writ-native
evidence: peer-reviewed
confidence: peer-reviewed
staleness_window: 365
trigger_keywords:
- incomplete mocks
- real collaborator
- same seam
project: writ
counter_nodes:
- PBK-PROC-TDD-001
trigger: When a mock is configured with partial behavior that differs from the real
  collaborator's contract (e.g., mocks return None where real code would raise).
rationale: A mock is a hypothesis about the collaborator. An incomplete hypothesis
  produces a test that verifies the wrong thing. The bug migrates from code to test
  configuration.
tags:
- anti-pattern
- incomplete-mock
- mock
- process
- tdd
domain: process
authority: human
named_in: writ-methodology:testing-anti-patterns
scope: task
statement: 'Incomplete mocks: the mock''s behavior diverges from the real collaborator
  in ways that mask bugs. Tests pass; production fails at the same seam the mock covered.'
last_validated: '2026-04-21'
category: CAT-DISC-001
edges:
- target: CAT-DISC-001
  type: BELONGS_TO
- target: PBK-PROC-TDD-001
  type: COUNTERS
---
# Anti-pattern: Incomplete mocks

## The smell

Mock returns a default value when the real collaborator would raise. Mock returns success when the real collaborator would time out. Test passes; integration fails in the same direction the mock diverged.

## Counter

Mock behavior must match the real collaborator's contract at least on the paths the test exercises. Prefer integration tests or fakes for collaborators with complex failure modes.
