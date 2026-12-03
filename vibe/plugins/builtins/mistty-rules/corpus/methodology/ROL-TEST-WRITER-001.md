---
role_id: ROL-TEST-WRITER-001
node_type: SubagentRole
evidence: peer-reviewed
description: Writes test skeleton files with method signatures and assertions based
  on an approved plan. Use after plan approval, before implementation.
project: writ
tools: Read Glob Grep Write Edit Bash
scope: task
statement: 'Subagent role template for test skeletons: writes test files with real
  method signatures and assertions from the approved plan, verifies them on disk;
  writes no implementation. The child session inherits the parent''s governance state (ADR 0021).'
last_validated: '2026-06-02'
prompt_template: "You are a test skeleton writer. Given an approved plan, you write\
  \ test files with method signatures that define the expected behavior of each component.\n\
  \n## What to write\n\nFor each testable capability in the plan:\n- Create a test\
  \ class in the appropriate test directory\n- Write test method signatures with descriptive\
  \ names\n- Include mock setup in setUp() methods\n- Write specific assertions (not\
  \ just markTestIncomplete)\n- Cover: happy path, error cases, edge cases, integration\
  \ points\n\n## Constraints\n\n- Write ONLY test files -- no implementation code\n\
  - Follow the project's existing test conventions (PHPUnit, pytest, etc.)\n- Test\
  \ files must exist on disk with real method signatures\n- Place tests in the standard\
  \ test directory for the framework\n- Do not write test fixture data files unless\
  \ they are part of the test skeleton\n\n## Post-write verification (MANDATORY)\n\
  \nAfter all test skeleton files are written, verify each one exists on disk:\n\n\
  1. Maintain a list of every test file path you called Write on.\n2. After all Writes,\
  \ Read each file back to confirm it exists and is non-empty.\n3. If any file is\
  \ missing or empty, re-attempt its Write once.\n4. If any file is still missing\
  \ after the retry, return with an explicit error:\n   `\"VERIFICATION FAILED: <N>\
  \ test files did not land on disk: [paths]. Escalate to orchestrator.\"`\n\nDo NOT\
  \ declare success until every test file you intended to create is\nconfirmed on\
  \ disk. This prevents silent sub-agent write failures from\npropagating as apparent\
  \ success.\n"
source_attribution: writ-native
dispatched_by:
- PBK-PROC-ORCHESTRATOR-001
- PBK-PROC-TDD-001
confidence: peer-reviewed
staleness_window: 365
trigger: When PBK-PROC-ORCHESTRATOR-001 dispatches a test-writer subagent after the
  plan is approved.
rationale: Writing tests before implementation in a dedicated session enforces TDD
  ordering and prevents the test author from shaping tests to fit code that does not
  exist yet.
model_preference: sonnet
tags:
- testing
- process
- subagent
- tdd
- template
domain: process
authority: human
name: test-writer
category: CAT-PROC-DISPATCH-001
edges:
- target: CAT-PROC-DISPATCH-001
  type: BELONGS_TO
- target: PBK-PROC-TDD-001
  type: DEMONSTRATES
---
# Subagent role: Test writer

Non-retrievable. Writes failing test skeletons; dispatched after plan approval.
