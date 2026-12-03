---
skill_id: SKL-PROC-MODE-001
node_type: Skill
source_commit: pending
evidence: vibe/core/tools/builtins/governance_set_mode.py implements the model-callable
  mode tool; vibe/core/governance/policy.py holds the mode state machine and the
  per-mode edit rules
project: writ
scope: session
always_on: false
statement: 'Before any code generation, set the session mode with the governance_set_mode
  tool; the user can override it with /mistty mode. The mode decides what may be edited:
  work refuses edits until the plan and tests gates are approved, debug until a root
  cause is recorded, investigate until the write gate is approved; review and
  conversation refuse every edit, and patch allows bounded writes with no gates.'
last_validated: '2026-05-20'
severity: medium
source_attribution: writ-1.4.0-migration
confidence: peer-reviewed
staleness_window: 180
trigger_keywords:
- mode
- code generation
- gate
trigger: When a new Mistty session begins, before the first tool call that could
  write or modify files.
rationale: Mode is the root of Mistty's gate machine. The mode decides which gates exist
  and what the agent may edit; setting it picks the workflow for the task at hand
  (plan and tests gates for work, a root cause for debug, the write gate for investigate).
tags:
- process
- mode
- workflow
domain: process
authority: human
category: CAT-PROC-001
floor_modes:
- conversation
- work
edges:
- target: CAT-PROC-001
  type: BELONGS_TO
- target: PBK-PROC-WORK-WORKFLOW-001
  type: RELATED_TO
---
# Skill: Set the session mode before generating code

- Mode declaration is mechanical, not advisory. Set the mode with the `governance_set_mode` tool before any tool call that writes; the user can override your choice with `/mistty mode <name>`.
- The six modes have non-overlapping intents. Conversation and Review refuse every edit; Debug allows edits once a root cause is recorded; Investigate once the write gate is approved; Work engages the plan / tests / implementation gate sequence; Patch allows bounded writes with no gates.
- The mode's gates deny edits mechanically: in work mode every edit is refused until the plan gate is approved, so skipping the mode step does not produce a silent regression, it produces an immediate refusal that names the `/mistty` command to run.
- Re-declare mode whenever the task changes shape. A Debug session that uncovers a fix should switch to Work before writing the patch; the new mode's gates apply from the next tool call.
- Mode selection never approves a gate. Only the user opens one, with `/mistty approve` or the gate approval question.
