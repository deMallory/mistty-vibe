---
rule_id: ENF-PROC-VERIFY-001
node_type: Rule
evidence: peer-reviewed
project: writ
mandatory: true
mechanical_enforcement_path: none (advisory; part of the always-on bundle; no hook
  enforces this)
scope: session
always_on: true
statement: Completion claims require fresh verification evidence in the same message.
last_validated: '2026-04-21'
rationalization_counters: '[{"thought": "I ran it earlier in the session, still counts.",
  "counter": "Stale evidence. Code may have changed since. Run fresh."}, {"thought":
  "Linter passed, that''s enough.", "counter": "Partial verification. Linter does
  not run the code."}, {"thought": "Subagent said it''s done.", "counter": "See ANT-PROC-VERIFY-001.
  Subagent confidence is not evidence."}]'
severity: critical
applicability_scope: []
source_attribution: writ-native
staleness_window: 365
confidence: battle-tested
enforcement: Advisory only. Enforced by review; completion claims require fresh
  verification evidence in the same message.
trigger_keywords: []
trigger: When the agent attempts to mark a todo item complete, or at the end of a
  turn when completion claims exist without verification evidence.
pass_example: 'Agent runs pytest tests/test_api.py, output shows ''1 passed'', quotes
  the output, then TodoWrite marks todo completed with verification_evidence=''pytest
  tests/test_api.py: 1 passed''.'
rationale: Completion claims without evidence erode user trust. Mechanical enforcement
  prevents the confidence-as-evidence failure mode.
tags:
- always-on
- completion
- enforcement
- process
- verification
red_flag_thoughts:
- Should be fine
- Probably works
- Looks right
violation: 'Agent marks todo ''implement fetch()'' as completed in TodoWrite without
  running pytest in the current message. Gate denies. The session log records ''gate_denied:
  ENF-PROC-VERIFY-001''.'
domain: process
authority: human
category: CAT-PROC-001
edges:
- target: SKL-PROC-VERIFY-001
  type: GATES
- target: CAT-PROC-001
  type: BELONGS_TO
---
Always-on rule — surfaced in every session's context.
