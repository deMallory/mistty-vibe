---
skill_id: SKL-PROC-DISPATCH-001
node_type: Skill
severity: high
source_attribution: writ-native
evidence: 'The roles exist as ROL-*-001 corpus nodes; Mistty''s subagents are the TOML
  agents in ~/.mistty/agents/ (large4-worker, large4-review). A child session inherits
  a copy of the parent''s governance state at spawn (ADR 0021), so delegated work stays
  inside the mode and gates.'
confidence: peer-reviewed
staleness_window: 365
trigger_keywords:
- dispatch
- subagent
- sub-agent
- agent
project: writ
trigger: When dispatching a subagent for any governed task -- explore, plan, write
  tests, implement, or review -- regardless of whether the full workflow pipeline is
  running.
rationale: The default failure mode is dispatching work without matching it to a role,
  which loses the role prompt that keeps the subagent on task. In Mistty a child session
  inherits the parent's mode and gates (ADR 0021), so the named subagent keeps the work
  inside governance. Naming the job->role mapping makes the right dispatch the obvious
  one.
tags:
- agents
- dispatch
- subagents
- roles
- process
- work-mode
domain: process
authority: human
scope: session
always_on: false
statement: 'Dispatch the Mistty subagent whose role matches the job: large4-worker to
  plan, write tests, or implement; large4-review to review, audit, or verify completed
  work. Match the role to the job; a dispatch that fits neither is the exception, not
  the default.'
last_validated: '2026-08-06'
category: CAT-PROC-DISPATCH-001
action_triggers:
- dispatch
edges:
- target: ROL-EXPLORER-001
  type: RELATED_TO
- target: SKL-PROC-PARALLEL-001
  type: RELATED_TO
- target: ROL-TEST-WRITER-001
  type: RELATED_TO
- target: ROL-PLANNER-001
  type: RELATED_TO
- target: CAT-PROC-DISPATCH-001
  type: BELONGS_TO
- target: ROL-IMPLEMENTER-001
  type: RELATED_TO
- target: PBK-PROC-ORCHESTRATOR-001
  type: RELATED_TO
- target: ROL-REVIEWER-001
  type: RELATED_TO
---
# Skill: Dispatch the Mistty subagent that matches the job

Mistty ships two subagents, defined as TOML agents in `~/.mistty/agents/`. Pick the one
whose role matches the task; a child session inherits the parent's mode and gates
(ADR 0021), so delegated work stays inside governance.

## Job -> role mapping

| The task is to...                                   | Dispatch                    |
|-----------------------------------------------------|-----------------------------|
| Explore / understand / investigate the codebase     | `large4-review` (read-only) |
| Turn an approved design into an implementation plan  | `large4-worker`             |
| Write test skeletons / failing tests                | `large4-worker`             |
| Implement code from an approved plan                | `large4-worker`             |
| Review a diff (spec-compliance, then code quality)  | `large4-review`             |

`large4-review` is read-only: it reviews diffs, audits code, and verifies completed work.
`large4-worker` plans, writes tests, and implements, and it keeps the main session's
context small.

## No matching role is the exception, not the default

Both roles cover the governed work: read-only investigation and review go to
`large4-review`; planning, tests, and implementation go to `large4-worker`. Dispatch
the closest role rather than improvising a one-off prompt.

## Red flag thoughts (indicators of violation)

- "I'll just look around first." -> dispatch `large4-review` for the read-only pass.
- "A generic subagent can handle this implementation." -> dispatch `large4-worker`.
- "It's a quick lookup, any agent is fine." -> if it touches governed code, a role fits.

## Relationship to the orchestrator playbook

`PBK-PROC-ORCHESTRATOR-001` sequences these roles for a full >5-file Work task
(explore -> plan -> test -> implement). This skill is the narrower, always-applicable rule:
even a single one-off dispatch, outside any pipeline, goes to the matching role.
