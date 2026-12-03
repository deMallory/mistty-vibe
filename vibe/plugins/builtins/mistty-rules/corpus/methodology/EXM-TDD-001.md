---
example_id: EXM-TDD-001
node_type: WorkedExample
evidence: peer-reviewed
before: src/api.py::fetch() crashes with KeyError when request.body is empty. User
  asks for a fix.
project: writ
title: Applying TDD to an empty-body bug
result: Test written first (tests/test_api.py::test_fetch_handles_empty_body). Ran
  pytest — failed with KeyError at line 42 (expected). Added null check at line 42.
  Ran pytest — passed. Committed both files together.
scope: task
statement: Concrete walk-through of RED-GREEN-REFACTOR applied to the 'empty request
  body' bug. Shows the exact test written, the failure output, the minimal fix, the
  passing output.
last_validated: '2026-04-21'
source_attribution: writ-native
confidence: peer-reviewed
staleness_window: 365
trigger: User requests an example of applying PBK-PROC-TDD-001 to a concrete bug fix.
applied_skill: PBK-PROC-TDD-001
rationale: Worked examples anchor abstract methodology in specific commands and outputs.
  The TDD skill is easier to apply after seeing a full cycle executed.
tags:
- example
- process
- tdd
- worked
domain: process
authority: human
linked_skill: PBK-PROC-TDD-001
category: CAT-DISC-001
edges:
- target: PBK-PROC-TDD-001
  type: DEMONSTRATES
- target: CAT-DISC-001
  type: BELONGS_TO
---
# Worked example: TDD applied to empty-body bug

Non-retrievable via standard pipeline. Surfaces when a user explicitly asks for an example of TDD application, via explicit lookup.
