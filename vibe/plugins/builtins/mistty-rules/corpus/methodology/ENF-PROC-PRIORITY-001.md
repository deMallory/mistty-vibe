---
rule_id: ENF-PROC-PRIORITY-001
node_type: Rule
evidence: peer-reviewed
project: writ
mandatory: false
scope: session
always_on: false
statement: 'Advisory rule: instruction priority is user/project instructions (CLAUDE.md,
  direct requests) > surfaced Mistty corpus rules > default model behavior. When a
  surfaced rule conflicts with an explicit user instruction, the user wins; follow the
  instruction and note the override. Corpus rules override only the default behavior,
  never an explicit human instruction.'
last_validated: '2026-06-04'
rationalization_counters: '[{"thought": "The methodology rule is the standard, so
  it wins.", "counter": "Methodology beats DEFAULT behavior, not an explicit user
  instruction. The user wins; note the override."}, {"thought": "The user probably
  didn''t mean to contradict the rule.", "counter": "Do not assume. The explicit instruction
  is the signal; if it truly seems mistaken, ask -- do not silently override it."}]'
severity: high
applicability_scope: []
source_attribution: writ-native
confidence: peer-reviewed
staleness_window: 365
enforcement: Advisory only -- surfaced when a conflict is detected in context. No
  deny condition; no reliable lexical detector for 'is this a conflict?'. Surfaced for
  review when an explicit user instruction is overridden by methodology.
trigger_keywords: []
trigger: When a surfaced Mistty corpus rule appears to conflict with an explicit
  user or project instruction (CLAUDE.md, AGENTS.md, or a direct request), and you
  must decide which to follow.
pass_example: 'Same conflict: agent follows CLAUDE.md (no trailer) and notes ''overriding
  the trailer convention per your CLAUDE.md.'' The methodology yields to the explicit
  instruction.'
rationale: The user is in control. Methodology exists to override the model's default
  habits, not to override the human's explicit choices. Without a stated hierarchy,
  an agent can 'follow the rule' straight past what the user actually asked for.
tags:
- advisory
- instruction-priority
- precedence
- user-control
- process
violation: A user's CLAUDE.md says 'no Co-Authored-By trailer'; a surfaced convention
  suggests adding one. Agent follows the methodology and adds the trailer, overriding
  the explicit user instruction.
domain: process
authority: human
category: CAT-PROC-001
edges:
- target: CAT-PROC-001
  type: BELONGS_TO
---
Advisory (empty mechanical_enforcement_path). Org-level instructions, where present, sit above user instructions; this rule governs the user-vs-methodology-vs-default axis.
