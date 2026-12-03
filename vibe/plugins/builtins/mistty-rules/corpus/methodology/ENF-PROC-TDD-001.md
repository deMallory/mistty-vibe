---
rule_id: ENF-PROC-TDD-001
node_type: Rule
evidence: peer-reviewed
project: writ
mandatory: true
mechanical_enforcement_path: 'vibe/core/governance/policy.py (work mode: non-test
  edits refused until the tests gate is approved)'
scope: task
always_on: true
statement: 'Production code requires a failing test before implementation. Work
  mode enforces the order: non-test edits are refused until the tests gate is
  approved.'
last_validated: '2026-04-21'
rationalization_counters: '[{"thought": "I''ll write the test after confirming the
  fix works.", "counter": "After-confirm is test-after, see ANT-PROC-TDD-005. Delete
  code, write test first."}, {"thought": "I already manually tested it.", "counter":
  "Manual tests don''t regress-test. A committed test does."}]'
severity: critical
applicability_scope: []
source_attribution: writ-native
confidence: battle-tested
staleness_window: 365
enforcement: 'Work mode refuses non-test edits until the tests gate is approved;
  the refusal names /mistty approve tests.'
trigger_keywords: []
trigger: 'In Work mode: when a Write or Edit to a production source file is attempted
  without a corresponding test file containing assertions.'
pass_example: 'Agent writes tests/test_api.py with test_fetch_returns_json (containing
  assert statement), runs pytest (fails as expected — function doesn''t exist), then
  Write(src/api.py, ''def fetch(url): ...''). Gate permits because test exists.'
rationale: Test-first discipline is what the skill teaches. Mechanical enforcement
  makes the discipline impossible to rationalize around.
tags:
- enforcement
- process
- tdd
- test-first
- work-mode
red_flag_thoughts:
- Just this once
- Tests slow me down
- Manual test is faster
- Already spent X hours
violation: 'Agent in Work mode attempts Write(src/api.py, ''def fetch(url): ...'')
  without tests/test_api.py existing or containing assertions. Gate denies. The session
  log records ''gate_denied: ENF-PROC-TDD-001''.'
domain: process
authority: human
category: CAT-PROC-001
edges:
- target: PBK-PROC-TDD-001
  type: GATES
- target: CAT-PROC-001
  type: BELONGS_TO
---
In work mode, non-test edits are refused until the tests gate is approved; patch mode is gateless.
