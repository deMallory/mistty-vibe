---
playbook_id: PBK-PROC-MODE-SELECT-001
node_type: Playbook
source_commit: pending
evidence: vibe/core/tools/builtins/governance_set_mode.py implements the model-callable
  mode tool; vibe/core/governance/policy.py mode_transition_allowed enforces the
  transition rules
project: writ
scope: session
always_on: false
statement: 'The model sets the session mode itself with the governance_set_mode tool,
  without asking the user. Every transition is allowed except into debug, which needs
  a recorded root cause. Gate approval (plan, tests) always stays with the user.'
last_validated: '2026-10-08'
severity: medium
source_attribution: writ-native
staleness_window: 180
confidence: peer-reviewed
trigger_keywords:
- governance_set_mode
- mode
- self-select
trigger: 'When the task changes shape and the current mode no longer fits: a question
  turns into a research task, an investigation turns into implementation, a bug needs
  a systematic diagnosis, or the work is done and the session should return to conversation.'
rationale: Mode switching used to be user-only, and the friction pushed users to over-scope
  the initial mode or to abandon governance entirely. Letting the model self-select
  within transition rules removes the friction while the work-mode gates stay the
  approval mechanism, and the user can always override with /mistty mode.
tags:
- process
- mode
- governance
preconditions:
- SKL-PROC-MODE-001
domain: process
authority: human
dispatched_roles: []
category: CAT-PROC-001
floor_modes:
- conversation
- investigate
- work
- patch
- debug
- review
edges:
- target: CAT-PROC-001
  type: BELONGS_TO
- target: SKL-PROC-MODE-001
  type: RELATED_TO
---
# Playbook: Let the model select the session mode

- The model owns mode selection. When the task changes shape, call `governance_set_mode` with the mode that fits; do not ask the user first.
- Every transition is allowed except into `debug`: debug mode requires a recorded root cause (`/mistty root-cause <text>`), and the tool refuses the transition until one exists.
- The tool result lists the gates still pending. Entering `work` mode means the plan and tests gates are open: present the plan, then the test skeletons, and wait for the user's approval. Mode self-selection never approves a gate.
- The user can always override the model's choice with `/mistty mode <mode>`; the next tool call sees the user's mode.
- A mode change is journaled in the governance state and visible in the status feed, so the user always sees who moved the session and when.
