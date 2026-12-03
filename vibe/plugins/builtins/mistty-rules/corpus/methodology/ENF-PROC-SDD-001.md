---
rule_id: ENF-PROC-SDD-001
node_type: Rule
evidence: peer-reviewed
project: writ
mandatory: false
scope: task
always_on: false
statement: Within a single review, the spec-compliance pass must complete (and pass)
  before the code-quality pass. Spec-first catches wrong-thing-built before effort
  is spent polishing it.
last_validated: '2026-04-21'
rationalization_counters: '[{"thought": "Code-quality review is fast, let me start
  in parallel.", "counter": "Parallel + out-of-order = polishing unknown correctness.
  Sequential, spec first."}, {"thought": "Self-review by implementer is enough.",
  "counter": "Implementer bias. Fresh reviewer is the whole point of SDD."}]'
severity: high
applicability_scope: []
source_attribution: writ-native
confidence: peer-reviewed
staleness_window: 365
enforcement: Agent-prompt discipline in the reviewer role (ROL-REVIEWER-001, two ordered passes). No mechanical
  gate.
trigger_keywords: []
trigger: When the reviewer evaluates a diff and would judge code-quality before confirming
  spec-compliance.
pass_example: The reviewer runs Pass 1 (spec compliance); only after it passes does
  it run Pass 2 (code quality).
rationale: Spec-first catches wrong-thing-built. Polishing wrong code is wasted work.
tags:
- enforcement
- process
- review-order
- sdd
red_flag_thoughts:
- Save time by parallel reviews
- Skip spec review, it looks right
violation: The reviewer reports code-quality findings without first confirming the
  diff implements the spec.
domain: process
authority: human
category: CAT-PROC-001
edges:
- target: CAT-PROC-001
  type: BELONGS_TO
- target: PBK-PROC-SDD-001
  type: GATES
---
# Rule: Spec-compliance pass before code-quality pass

Advisory. Enforced by agent-prompt discipline in `reviewer` (ROL-REVIEWER-001): the
reviewer runs Pass 1 (spec compliance) and only proceeds to Pass 2 (code quality) if it passes.
No mechanical gate.
