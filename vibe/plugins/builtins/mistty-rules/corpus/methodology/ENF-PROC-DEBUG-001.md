---
rule_id: ENF-PROC-DEBUG-001
node_type: Rule
evidence: peer-reviewed
project: writ
mandatory: false
scope: task
always_on: true
statement: 'Advisory rule: fixes during debug mode should cite root-cause evidence
  in the same response. No mechanical enforcement path — advisory because lexical
  detection of ''evidence'' is unreliable.'
last_validated: '2026-04-21'
rationalization_counters: '[{"thought": "Quick fix now, investigate later.", "counter":
  "Fix without cause is patching symptoms. Later never comes."}, {"thought": "Emergency,
  no time.", "counter": "Emergency is when process saves you. Fix without cause and
  you''ll debug the fix in an hour."}]'
severity: high
applicability_scope: []
source_attribution: writ-native
confidence: peer-reviewed
staleness_window: 365
enforcement: Advisory only — surfaced as part of debug-mode always-on bundle. No deny
  condition. Surfaced for review when agent claims success on fix without evidence.
trigger_keywords: []
trigger: When the agent is actively debugging (session.mode == 'debug') and proposes
  a fix without documented root-cause evidence.
pass_example: 'Agent in debug mode says ''The failure appears at line 42 when request.body
  is empty. Fix: validate body before accessing. Evidence: traceback shows KeyError
  at line 42.'' Advisory passes.'
rationale: Symptom-patching is the canonical debug-mode failure. Forcing evidence-cite
  discipline reduces it, but no reliable lexical detector exists for 'is this evidence?'
  so the rule stays advisory.
tags:
- advisory
- always-on
- debug-mode
- debugging
- process
red_flag_thoughts:
- Just try X
- Quick fix
- Probably it
violation: Agent in debug mode says 'let me try changing X' without having explained
  why X is the cause. Advisory warning surfaced to agent in response bundle.
domain: process
authority: human
category: CAT-PROC-001
edges:
- target: CAT-PROC-001
  type: BELONGS_TO
- target: PBK-PROC-DEBUG-001
  type: GATES
---
Always-on in debug mode only. Empty mechanical_enforcement_path advisory-vs-mandatory distinction.
