---
rule_id: META-AUTH-001
node_type: Rule
evidence: peer-reviewed
project: writ
mandatory: false
scope: task
always_on: false
statement: The trigger field of a node must describe WHEN the node should activate,
  not WHAT the node does. Description-as-workflow-summary causes Claude to follow
  descriptions instead of reading skill bodies, fragmenting methodology retrieval
  at scale.
last_validated: '2026-04-21'
rationalization_counters: '[{"thought": "A workflow summary is clearer.", "counter":
  "Clearer to you as author; fatal to retrieval at scale. Agents see the summary,
  skip the body, miss the nuance."}, {"thought": "Both WHEN and WHAT in one field
  is fine.", "counter": "The field is a trigger predicate, not documentation. Keep
  the WHAT for the body."}]'
severity: high
applicability_scope: []
source_attribution: writ-native
confidence: peer-reviewed
staleness_window: 365
enforcement: Authoring-time review of the trigger field for action-verb / workflow-summary
  phrasing.
trigger_keywords: []
trigger: When the agent authors a new Mistty corpus node (Skill, Playbook, or Technique),
  and is about to populate the trigger or description field.
pass_example: 'New skill authored with trigger: ''When a bug is reported, a test fails,
  an error is observed, or the same fix attempt has failed three times.'' Field describes
  when; agent retrieves the node and reads the body for the how. Authoring-gate passes.'
rationale: At scale (>30 skills), agent-side selection of which skill to use becomes
  the bottleneck. If descriptions summarize workflow, the agent has enough information
  to act without reading the body — and it acts on the summary, which is incomplete.
  Triggering-conditions descriptions force the agent to the body, where the actual
  methodology lives.
tags:
- description-field
- meta
- skill-authoring
- triggering-conditions
red_flag_thoughts:
- This skill does the following...
- This is a skill for...
- Performs the following steps...
violation: 'New skill authored with trigger: ''This skill performs systematic debugging
  by gathering evidence, forming hypotheses, testing them, and implementing fixes
  in four phases.'' Field describes what; agent sees the summary at retrieval and
  skips the body. Authoring-gate warns on action verbs in trigger text.'
domain: meta-authoring
authority: human
category: CAT-META-001
edges:
- target: META-AUTH-002
  type: PRECEDES
- target: PBK-AUTHOR-001
  type: GATES
- target: CAT-META-001
  type: BELONGS_TO
---
The anti-pattern was discovered through retrieval-quality testing at scale: summary-style descriptions cut retrieval effectiveness measurably because agents act on descriptions without traversing to bodies. Trigger predicates force the agent to the body, where the actual methodology lives.
