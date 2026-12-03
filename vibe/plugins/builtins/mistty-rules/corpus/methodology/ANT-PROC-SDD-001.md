---
antipattern_id: ANT-PROC-SDD-001
node_type: AntiPattern
severity: high
source_attribution: writ-native
evidence: peer-reviewed
confidence: peer-reviewed
staleness_window: 365
trigger_keywords:
- wrong review order
- spec-compliance pass
- code-quality pass
project: writ
counter_nodes:
- PBK-PROC-SDD-001
- ENF-PROC-SDD-001
trigger: When the reviewer judges code-quality before confirming spec-compliance,
  or skips the spec-compliance pass entirely.
rationale: Spec-compliance is the coarser filter — it catches 'built the wrong thing.'
  Code-quality is the finer filter — it polishes 'built the right thing.' Inverting
  the order polishes wrongness.
tags:
- anti-pattern
- process
- review-order
- sdd
- spec-first
domain: process
authority: human
named_in: writ-methodology:subagent-driven-development
scope: task
statement: 'Wrong review order: running the code-quality pass before the spec-compliance
  pass wastes effort polishing code that implements the wrong spec.'
last_validated: '2026-04-21'
category: CAT-DISC-001
edges:
- target: PBK-PROC-SDD-001
  type: COUNTERS
- target: ENF-PROC-SDD-001
  type: COUNTERS
- target: CAT-DISC-001
  type: BELONGS_TO
---
# Anti-pattern: Wrong review order in SDD

## Counter

Spec compliance first, always. If the spec pass fails: back to implementer. Only when the spec pass passes does the code-quality pass run. See `PBK-PROC-SDD-001`.
