---
antipattern_id: ANT-PROC-VERIFY-001
node_type: AntiPattern
evidence: peer-reviewed
project: writ
scope: session
named_in: writ-methodology:verification-before-completion
statement: 'Trusting subagent success reports: the implementer subagent says ''done'';
  the agent marks task complete without fresh verification. Subagent was wrong; bug
  ships.'
last_validated: '2026-04-21'
severity: critical
source_attribution: writ-native
confidence: battle-tested
staleness_window: 365
trigger_keywords:
- fresh verification
- reported success
- run the verification
counter_nodes:
- SKL-PROC-VERIFY-001
- ENF-PROC-VERIFY-001
trigger: When the agent claims success based on a subagent's reported success, without
  running the verification command itself.
rationale: Subagents can be wrong. Their confidence is not evidence. The verification
  discipline exists precisely because confidence-as-evidence is the canonical agentic-coding
  failure mode.
tags:
- anti-pattern
- process
- subagent-trust
- verification
authority: human
domain: process
category: CAT-DISC-001
floor_modes:
- conversation
- debug
- review
- work
- investigate
edges:
- target: SKL-PROC-VERIFY-001
  type: COUNTERS
- target: ENF-PROC-VERIFY-001
  type: COUNTERS
- target: CAT-DISC-001
  type: BELONGS_TO
---
# Anti-pattern: Trust subagent success reports

## Counter

Run the verification command yourself, in this message. Subagent reports are hypotheses, not evidence. Fresh run is evidence.
