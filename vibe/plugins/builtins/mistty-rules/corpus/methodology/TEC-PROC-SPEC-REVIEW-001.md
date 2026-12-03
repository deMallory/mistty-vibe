---
technique_id: TEC-PROC-SPEC-REVIEW-001
node_type: Technique
severity: medium
source_attribution: writ-native
evidence: peer-reviewed
confidence: production-validated
staleness_window: 365
trigger_keywords:
- self-review
- spec
- ambiguity
- placeholder
project: writ
trigger: After a plan or spec is drafted, before it is presented to the user for approval.
rationale: 'Inline self-review replaces full subagent review loops where appropriate:
  comparable defect rates at roughly 25x less time cost on common plan/spec sizes.
  Use subagent review when the plan crosses subsystem boundaries or touches multiple
  security-sensitive domains.'
tags:
- inline
- plan
- process
- self-review
- technique
domain: process
authority: human
scope: task
statement: 'Inline self-review checklist: placeholder scan, internal consistency,
  scope check, ambiguity check. Catches 3-5 real issues per run in seconds, not minutes.'
last_validated: '2026-04-21'
category: CAT-PROC-001
edges:
- target: CAT-PROC-001
  type: BELONGS_TO
- target: SKL-PROC-BRAIN-001
  type: DEMONSTRATES
- target: SKL-PROC-PLAN-001
  type: DEMONSTRATES
---
# Technique: Inline self-review

## Checklist

- [ ] No placeholders (TBD, TODO, "similar to above", vague phrases)
- [ ] Internal consistency (types match across tasks, functions named the same way referenced)
- [ ] Scope matches spec (no silent scope creep, no missing spec items)
- [ ] Unambiguous (each step has exactly one interpretation)

## Time budget

~30 seconds. Not a replacement for external review on large PRs, but eliminates the cheap defect class before presenting.
