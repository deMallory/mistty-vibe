---
skill_id: SKL-PROC-METHODOLOGY-CHECK-001
node_type: Skill
severity: high
source_attribution: writ-native
evidence: peer-reviewed
confidence: peer-reviewed
staleness_window: 365
trigger_keywords:
- methodology
- retrieved rule
- override
project: writ
trigger: When Mistty's native governance has surfaced a corpus rule in your context
  (the 'Rules from the Mistty corpus' block, a retrieved Skill/Playbook/AntiPattern)
  and you are about to act -- especially if the task feels too simple to need it,
  or you are tempted to skip it to move faster.
rationale: Other skill systems fail at INVOCATION (forgetting to load the skill);
  Mistty's governance already retrieves automatically, so its failure mode is
  APPLICATION -- reading the surfaced rule and acting as if it were optional.
  Naming that as a discipline closes the gap retrieval alone cannot.
tags:
- methodology
- apply
- surfaced-rules
- discipline
- rule-injection
- process
- skill
domain: process
authority: human
scope: session
always_on: false
statement: 'Mistty''s native governance surfaces the relevant corpus rules for you
  automatically (in-process retrieval, no hook); your job is to APPLY them. A surfaced
  rule is mandatory to address, not advisory mood music: comply, or state an explicit
  reason to override it. The failure mode is ignoring a retrieved rule, not failing
  to find one.'
last_validated: '2026-06-04'
category: CAT-PROC-001
floor_modes:
- conversation
edges:
- target: SKL-PROC-MODE-001
  type: RELATED_TO
- target: ENF-PROC-PRIORITY-001
  type: TEACHES
- target: CAT-PROC-001
  type: BELONGS_TO
---
# Skill: Apply the corpus rules Mistty surfaces

Mistty's native governance does the retrieval for you. The rule that lands in your context this turn was selected
because it is relevant -- treat it as a checklist item, not background noise.

- **A surfaced rule is not optional.** Read it. Either comply, or state an explicit, specific
  reason to override it this once. Silent skipping is the failure mode.
- **Apply before acting, not after.** The rule tells you HOW to do the task; do not finish the
  task your way and reconcile later.
- **Conflicts resolve by priority, not by convenience.** When a surfaced rule appears to clash
  with an explicit user or project instruction, `ENF-PROC-PRIORITY-001` governs: the user wins,
  and you note the override.
- **Set the mode first.** Mode (`SKL-PROC-MODE-001`) decides which gates apply to your
  edits; pick it before acting on a surfaced rule.

"This task is too simple to need the rule" is a rationalization, not a judgment -- see the
companion `RAT-PROC-SKILLCHECK-001`.
