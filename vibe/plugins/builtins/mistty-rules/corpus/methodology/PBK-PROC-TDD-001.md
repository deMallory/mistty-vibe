---
playbook_id: PBK-PROC-TDD-001
node_type: Playbook
evidence: peer-reviewed
project: writ
phase_ids: []
scope: task
statement: RED-GREEN-REFACTOR. Write failing test first. Watch it fail for the right
  reason. Minimal code to pass. Watch it pass. Refactor. No production code without
  a failing test first.
last_validated: '2026-04-21'
severity: critical
source_attribution: writ-native
confidence: battle-tested
staleness_window: 365
trigger_keywords:
- failing test
- red-green-refactor
- refactor
trigger: When writing any new behavior, bug fix, or feature that produces production
  code.
rationale: 'The RED phase is the evidence that the test works. Skipping it produces
  false-positive tests that silently erode suite trust. The discipline is absolute:
  violating the letter = violating the spirit.'
tags:
- green
- playbook
- process
- red
- refactor
- tdd
preconditions: []
authority: human
domain: process
dispatched_roles:
- ROL-TEST-WRITER-001
- ROL-IMPLEMENTER-001
category: CAT-PROC-001
floor_modes:
- work
edges:
- target: CAT-PROC-001
  type: BELONGS_TO
- target: META-AUTH-002
  type: TEACHES
- target: ENF-PROC-TDD-001
  type: TEACHES
- target: ROL-IMPLEMENTER-001
  type: DISPATCHES
- target: ROL-TEST-WRITER-001
  type: DISPATCHES
---
# Playbook: TDD

## The cycle

1. **RED** — write the smallest failing test that captures the next behavior. Watch it fail.
2. **GREEN** — write the minimal code that makes it pass. No more, no less.
3. **REFACTOR** — clean up. Both test and code. Tests still pass.
4. Repeat.

## Hard rules

- No production code before a failing test exists.
- If you wrote code before a test: delete the code. Start over. No exceptions.
- If a test passes on first run: see `ANT-PROC-TDD-001`.

## Who does the work

When the cycle is dispatched rather than run in one session: `test-writer`
(`ROL-TEST-WRITER-001`) owns RED, and `implementer` (`ROL-IMPLEMENTER-001`) owns GREEN and
REFACTOR. The split is the point: the author of a test that must fail first is not the author of
the code that makes it pass.

## Related

TDD integrates with `SKL-PROC-PLAN-001` (test-per-task in plan), `PBK-PROC-DEBUG-001` (failing test before fix in Phase 4), `PBK-PROC-SDD-001` (implementer does TDD per task).
