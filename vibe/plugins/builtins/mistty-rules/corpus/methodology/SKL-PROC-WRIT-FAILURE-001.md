---
skill_id: SKL-PROC-WRIT-FAILURE-001
node_type: Skill
source_commit: pending
evidence: vibe/core/governance/policy.py refuses edits until the mode's gates are
  approved; the refusal text names the /mistty command that opens the gate
project: writ
scope: session
always_on: false
statement: 'Handle Mistty gate edge cases as follows. A gate denial applies to ALL
  files, not just the denied one: STOP, do not retry. The denial names the exit
  (/mistty approve plan, /mistty approve tests); open the gate with the
  request_gate_approval tool and let the user choose. Write plan.md and capabilities.md
  in the session''s plan folder and present the plan before any non-test edit. After
  test skeletons, present only the class names and counts, then ask for the tests
  gate -- never reproduce method names.'
last_validated: '2026-05-20'
severity: high
source_attribution: writ-1.4.0-migration
confidence: peer-reviewed
staleness_window: 180
trigger_keywords:
- test skeleton
- approval
- gate denial
trigger: When a Mistty gate denies a write, or when test skeletons have just been
  written to disk.
rationale: These are the failure modes that look like normal progress from the agent's
  perspective. Each one trips up the gate machine in a different way; naming them
  lets retrieval surface the right correction at the right trigger.
tags:
- process
- gates
- failure-modes
authority: human
domain: process
action_triggers:
- gate-denial
category: CAT-PROC-001
floor_modes:
- work
edges:
- target: PBK-PROC-WORK-WORKFLOW-001
  type: TEACHES
- target: CAT-PROC-001
  type: BELONGS_TO
---
# Skill: Mistty gate edge cases

- Gate denials are global, not per-file. A work-mode denial means every subsequent edit is refused until the right gate is approved. Stop, read the denial message, follow its instructions. Do not retry the same write or batch writes hoping one slips through.
- The denial message is the authority. It names the exact `/mistty` command that opens the gate (`/mistty approve plan`, `/mistty approve tests`). Open the gate with the `request_gate_approval` tool and let the user choose; the server-built question is the user's way to grant the gates.
- Write `plan.md` and `capabilities.md` in the session's plan folder (under `VIBE_HOME/plans/`), present the plan, and wait for the user's approval before any non-test edit. The plan folder is the one place work mode allows writes before the plan gate opens.
- After writing test skeleton files, present only the class names and counts: `"Test skeletons written: ClassName (N tests), ClassName (N tests)."` Do not reproduce method names, do not list test descriptions, do not paste file contents. The user can read the files; the presentation is a confirmation, not a recap. Follow the presentation with the `request_gate_approval` tool.
- Phase boundaries are absolute. Never write non-test files before the tests gate is approved. Never batch writes across phase boundaries (plan -> test -> implementation): each phase ends with a wait state, not a continuation.
