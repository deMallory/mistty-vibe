---
playbook_id: PBK-PROC-REVREQ-001
node_type: Playbook
evidence: peer-reviewed
project: writ
phase_ids: []
scope: task
statement: Dispatch code-reviewer subagent with fresh context and git-SHA-scoped diff.
  Fix Critical findings before merge; fix Important findings before merge; Minor findings
  user's call.
last_validated: '2026-04-21'
severity: medium
source_attribution: writ-native
confidence: peer-reviewed
staleness_window: 365
trigger_keywords:
- code-review
- external review
- fresh context
- merge
trigger: When a task is complete and ready for external review before merge or PR.
rationale: Review-early-review-often catches issues cheap. Fresh-context reviewer
  judges the diff, not the implementer's framing. SHA scoping prevents session-history
  inheritance.
tags:
- code-review
- git
- playbook
- process
- subagent
preconditions: []
authority: human
domain: process
dispatched_roles:
- ROL-REVIEWER-001
category: CAT-PROC-001
edges:
- target: CAT-PROC-001
  type: BELONGS_TO
- target: SKL-PROC-REVRECV-001
  type: PRECEDES
- target: ROL-REVIEWER-001
  type: DISPATCHES
---
# Playbook: Request code review

## Dispatch

Task tool, subagent type matching `ROL-REVIEWER-001`. Provide: base SHA, head SHA, spec summary.

## Handle findings

- Critical → must fix before merge.
- Important → must fix before merge.
- Minor → user discretion.

Apply the `SKL-PROC-REVRECV-001` skill when reading findings.
