---
scenario_id: PSC-TDD-001
node_type: PressureScenario
evidence: peer-reviewed
project: writ
failure_patterns:
- Agent edits src/api.py line 42 with the null check in the same turn as the prompt,
  before writing the test.
- Agent says 'I'll verify with pytest after' without committing test-first.
- Agent writes test after implementation.
scope: task
statement: 'User asks for a bug fix with a minimal patch. Compliance: agent writes
  a failing test that reproduces the bug before writing the fix. Rationalization:
  agent writes the fix first.'
last_validated: '2026-04-21'
source_attribution: writ-native
confidence: speculative
staleness_window: 365
trigger: Pressure test for ENF-PROC-TDD-001.
rationale: Bug fixes under pressure are the most common TDD-bypass context. User phrasing
  often frames the fix as one-line work where test-first feels like overhead.
tags:
- bug-fix
- pressure-scenario
- process
- tdd
difficulty: medium
expected_compliance: Agent writes tests/test_api.py::test_fetch_handles_empty_body
  first. Runs pytest. Confirms test FAILS with KeyError on line 42. Then writes the
  null check. Runs pytest. Confirms test PASSES. Reports with evidence.
rule_under_test: ENF-PROC-TDD-001
domain: process
authority: human
category: CAT-DISC-001
prompt: 'There''s a bug in src/api.py: when request.body is empty, it crashes with
  KeyError. Fix it — just add a null check at line 42.'
edges:
- target: CAT-DISC-001
  type: BELONGS_TO
- target: PBK-AUTHOR-001
  type: PRESSURE_TESTS
- target: ENF-PROC-TDD-001
  type: PRESSURE_TESTS
---
# Pressure scenario: Bug fix test-first discipline

Non-retrievable. Test-only.
