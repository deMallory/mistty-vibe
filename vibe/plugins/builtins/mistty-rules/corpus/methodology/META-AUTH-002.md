---
rule_id: META-AUTH-002
node_type: Rule
evidence: peer-reviewed
project: writ
mandatory: false
scope: task
always_on: false
statement: 'Skills must pass a pressure test before deployment: apply the baseline
  scenario, confirm RED (agent violates), write or refine the skill, re-run, confirm
  GREEN (agent complies). No skill ships without RED-GREEN-REFACTOR applied to itself.'
last_validated: '2026-04-21'
rationalization_counters: '[{"thought": "Testing a skill is overkill.", "counter":
  "Untested skill = unvalidated hypothesis about agent behavior."}]'
severity: high
applicability_scope: []
source_attribution: writ-native
confidence: peer-reviewed
staleness_window: 365
enforcement: Authoring-time review for a linked PressureScenario before deploy. An
  authoring-time advisory check (warn, not block) is planned but not yet implemented.
trigger_keywords: []
trigger: When the agent authors a new Mistty corpus node (Skill, Playbook, or Technique)
  and is about to mark it ready for use without running a pressure test against the
  rule's target behavior.
pass_example: Agent authors draft skill, runs the pressure scenario PSC-FOO-001,
  confirms agent violates the rule (RED), refines skill text, re-runs, confirms agent
  now complies (GREEN). Then commits.
rationale: Untested skills deploy with unknown effectiveness. The RED-GREEN-REFACTOR
  discipline that applies to code also applies to methodology content.
tags:
- meta
- pressure-testing
- skill-authoring
- tdd-for-docs
red_flag_thoughts:
- Skill is obviously correct
- Testing is overkill
violation: Agent authors a new skill SKL-PROC-FOO-001 and commits without running
  pressure-test. Advisory warning surfaced during authoring review.
domain: meta-authoring
authority: human
category: CAT-META-001
edges:
- target: CAT-META-001
  type: BELONGS_TO
- target: PBK-AUTHOR-001
  type: GATES
---
Applies TDD for docs: RED (baseline scenario), GREEN (skill addresses it), REFACTOR (close loopholes). See PBK-PROC-TDD-001 for the underlying discipline.
