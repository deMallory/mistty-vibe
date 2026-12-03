---
rationalization_id: RAT-PROC-SKILLCHECK-001
node_type: Rationalization
source_attribution: writ-native
thought: This is just a simple task / I'll do it quickly / the rule is overkill /
  I already know this.
evidence: peer-reviewed
confidence: peer-reviewed
staleness_window: 365
project: writ
counter: A surfaced rule was retrieved because it is relevant; apply it or state an
  explicit reason to override. Simple tasks become complex, and knowing the concept
  is not applying the rule.
trigger: When the agent has a surfaced rule in context but is about to act without
  addressing it, telling itself the task is too small, too obvious, or too urgent
  to bother.
rationale: The most common way a surfaced rule gets ignored in Mistty's governance is
  not disagreement but dismissal -- the task feels too small to warrant the rule. Naming
  the bypass thought lets the agent catch itself.
tags:
- rationalization
- methodology
- skill-check
- discipline
- process
attached_to: SKL-PROC-METHODOLOGY-CHECK-001
authority: human
domain: process
scope: task
statement: '''This task is too simple to need the surfaced rule, I''ll just do it
  quickly.'' The counter: a surfaced rule was retrieved because it is relevant; simple
  tasks become complex, and ''I already know this'' is not the same as applying it.'
last_validated: '2026-06-04'
category: CAT-DISC-001
edges:
- target: SKL-PROC-METHODOLOGY-CHECK-001
  type: ATTACHED_TO
- target: CAT-DISC-001
  type: BELONGS_TO
- target: SKL-PROC-METHODOLOGY-CHECK-001
  type: COUNTERS
---
# Rationalization: The task is too simple to need the rule

Non-retrievable. Surfaces via bundle expansion when `SKL-PROC-METHODOLOGY-CHECK-001` is
retrieved. The bypass is dismissal ("too simple", "too quick", "overkill", "I already know
this"), not disagreement -- and dismissal is how a relevant rule gets silently skipped.
