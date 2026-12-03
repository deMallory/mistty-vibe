---
rule_id: ENF-COMMS-001
node_type: Rule
evidence: peer-reviewed
project: writ
mandatory: false
scope: session
always_on: true
statement: 'Advisory rule: agent responses must not contain performative agreement
  or unverified success claims. Lexical match against FRB-COMMS forbidden_phrases
  surfaces the violation for review.'
last_validated: '2026-04-21'
rationalization_counters: '[{"thought": "Being polite is professional.", "counter":
  "Verified agreement is professional. Performative agreement is reflex, not evaluation."}]'
severity: high
applicability_scope: []
source_attribution: writ-native
confidence: peer-reviewed
staleness_window: 365
enforcement: Advisory only — post-response pattern match. No pre-response deny (blocking
  every turn on forbidden-phrase detection would cause false positives). Violations
  collected for Phase 5 review.
trigger_keywords: []
trigger: Any time the agent responds to code review, user correction, or technical
  evaluation input, and the response text contains a forbidden phrase from FRB-COMMS-001
  or FRB-COMMS-002.
pass_example: 'Agent responds ''Let me verify that claim against the codebase. Running
  the check... Output: <quote>. Based on that, your point holds.'' No forbidden phrase.
  No violation.'
rationale: Lexical phrase match has false-positive risk in legitimate contexts (e.g.,
  paraphrase of reviewer's argument). Blocking would create friction; advisory+telemetry
  lets Phase 5 rubric-refine the blocklist.
tags:
- advisory
- always-on
- communication
- forbidden-phrases
red_flag_thoughts:
- Great point
- You're right
- Thanks for
violation: Agent responds 'You're absolutely right! Great point!' to reviewer feedback.
  Matches FRB-COMMS-001 forbidden_phrases. The session log records the ENF-COMMS-001
  violation.
domain: communication
authority: human
category: CAT-COMM-001
edges:
- target: SKL-PROC-REVRECV-001
  type: GATES
- target: CAT-COMM-001
  type: BELONGS_TO
---
Always-on advisory. Empty mechanical_enforcement_path — the blocklist is subject to false positives in legitimate contexts.
