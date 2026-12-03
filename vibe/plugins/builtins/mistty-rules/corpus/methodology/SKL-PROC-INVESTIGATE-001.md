---
skill_id: SKL-PROC-INVESTIGATE-001
node_type: Skill
severity: medium
source_attribution: writ-native
evidence: 'vibe/core/governance/policy.py: investigate mode refuses edits until the
  write gate is approved'
confidence: peer-reviewed
staleness_window: 180
trigger_keywords:
- investigation
- audit
- explore
- research
- debug
project: writ
trigger: When starting an investigation -- an audit, codebase exploration, web research,
  or debugging a failure -- or whenever the session mode is set to investigate.
rationale: Audit, explore, research, and debug share one evidence-grounded loop; modeling
  them as one engine keeps the discipline consistent and prevents code-first
  investigation. The mode and its write gate live in vibe/core/governance/policy.py;
  this node is the retrievable description.
tags:
- investigate
- audit
- explore
- research
- debug
- process
- skill
domain: process
authority: human
scope: session
always_on: false
statement: Investigation is one engine, not four tools. Audit, explore, research, and
  debug share one evidence-grounded loop; in investigate mode every edit waits for the
  write gate. The evidence discipline, not a source-type switch, owns strictness.
last_validated: '2026-06-02'
category: CAT-PROC-001
floor_modes:
- debug
- investigate
edges:
- target: PBK-PROC-DEBUG-001
  type: RELATED_TO
- target: CAT-PROC-001
  type: BELONGS_TO
- target: PBK-PROC-RESEARCH-001
  type: RELATED_TO
- target: PBK-PROC-AUDIT-FANOUT-001
  type: RELATED_TO
---
# Skill: The investigation engine (one engine, one loop)

Investigate mode carries one gate: the write gate. Audit, explore, research, and debug
share the loop; the source you gather from changes the method, not the discipline:

- One loop: gather evidence, narrow, conclude. Cite evidence; do not assert beyond it.
- code (audit/explore): the at-scale execution fans out per PBK-PROC-AUDIT-FANOUT-001; the
  synthesis review judges coverage sufficiency, not correctness.
- web (research): PBK-PROC-RESEARCH-001 is the spine; triangulation is a HARD standard -- a claim
  needs >=2 independent domains before you rely on it.
- runtime (debug): PBK-PROC-DEBUG-001; record runtime evidence and narrow the locus BEFORE
  reading source (code is investigated last, not first).

In investigate mode, every edit waits for the write gate (`/mistty approve write`); in
debug mode, every edit waits for a recorded root cause.
