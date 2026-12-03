---
antipattern_id: ANT-PROC-PARALLEL-001
node_type: AntiPattern
severity: medium
source_attribution: writ-native
evidence: peer-reviewed
staleness_window: 365
confidence: peer-reviewed
trigger_keywords:
- context bleed
- broad scope
- cross-domain
project: writ
counter_nodes:
- SKL-PROC-PARALLEL-001
trigger: When the agent proposes dispatching one subagent with a broad cross-domain
  scope (e.g., 'fix all the failing tests') instead of one agent per independent problem
  domain.
rationale: 'One-agent-to-rule-them-all defeats the parallelism: the agent sequentializes
  internally anyway, and its cross-domain context pollutes each subproblem''s investigation.
  Independent failures in independent domains need independent agents.'
tags:
- anti-pattern
- broad-scope
- parallel
- process
- subagents
domain: process
authority: human
named_in: writ-methodology:dispatching-parallel-agents
scope: task
statement: 'Broad scope per agent: one subagent handed multiple unrelated failures
  at once. Conflicts, context bleed, and partial results. The whole point of parallel
  dispatch is one agent per independent domain.'
last_validated: '2026-04-21'
category: CAT-DISC-001
edges:
- target: SKL-PROC-PARALLEL-001
  type: COUNTERS
- target: CAT-DISC-001
  type: BELONGS_TO
---
# Anti-pattern: Broad scope per parallel agent

## The smell

"One agent to fix all the failing tests." "One agent to investigate the entire slow-endpoint issue." Scope is cross-domain; agent has to thrash between contexts.

## Counter

Decompose first. One domain per agent. Then dispatch in parallel. See `SKL-PROC-PARALLEL-001` for the decision tree.
