---
rule_id: ENF-PROC-PLAN-001
node_type: Rule
evidence: peer-reviewed
project: writ
mandatory: true
mechanical_enforcement_path: none (advisory; the plan gate is enforced by
  vibe/core/governance/policy.py)
scope: task
always_on: true
statement: plan.md artifacts must contain no placeholder content, exact file paths,
  and complete code blocks. Placeholder text (TBD, TODO, 'similar to N') in any plan
  section is a violation.
last_validated: '2026-04-21'
rationalization_counters: '[{"thought": "Engineer can figure this out.", "counter":
  "Plan is the contract. Figuring out is interpretation, which drifts from user intent."},
  {"thought": "I''ll expand TBDs before handing off.", "counter": "The plan is handed
  off when written. TBDs persist unless removed in the same authoring pass."}]'
severity: high
applicability_scope: []
source_attribution: writ-native
confidence: peer-reviewed
staleness_window: 365
enforcement: Advisory only. The plan gate is enforced by vibe/core/governance/policy.py;
  placeholder text in any plan section is rejected in review.
trigger_keywords: []
trigger: When a plan.md artifact is written and contains placeholder content (TBD,
  TODO, 'similar to N').
pass_example: 'plan.md Step 5: ''In src/api.py line 42, wrap the fetch() call in try/except
  OrderNotFoundError, log the error with order_id context, re-raise.'' Concrete path,
  concrete change, concrete reasoning. The plan passes review.'
rationale: Placeholder plans transfer design decisions to the implementer as interpretation.
  They are the canonical failure mode of AI-generated planning.
tags:
- enforcement
- placeholder
- planning
- process
- quality-gate
red_flag_thoughts:
- Similar to above
- TBD
- TODO — fill in
- Add appropriate X
violation: 'plan.md contains ''Step 5: implement appropriate error handling, similar
  to Step 3.'' The placeholder matches the blocklist; the plan is rejected in review.'
domain: process
authority: human
category: CAT-PROC-001
edges:
- target: PBK-PROC-PLAN-001
  type: GATES
- target: SKL-PROC-PLAN-001
  type: GATES
- target: CAT-PROC-001
  type: BELONGS_TO
- target: PBK-PROC-WORK-WORKFLOW-001
  type: GATES
---
Standalone Rationalization nodes attached via ATTACHED_TO edges complement the inline rationalization_counters field per schema proposal.
