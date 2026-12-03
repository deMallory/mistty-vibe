---
rule_id: ENF-PROC-WORKTREE-001
node_type: Rule
evidence: peer-reviewed
project: writ
mandatory: true
mechanical_enforcement_path: none (advisory)
scope: task
always_on: false
statement: Project-local worktree directories must be gitignored. 'git worktree add'
  targeting a non-ignored repo-local path counts as an edit and is gated like any
  other write.
last_validated: '2026-04-21'
rationalization_counters: '[{"thought": "I''ll add to gitignore later.", "counter":
  "Later means never. Add first, then create the worktree."}, {"thought": "It''s fine,
  I''ll remember to clean up.", "counter": "Memory is not a safety mechanism. gitignore
  is."}]'
severity: high
applicability_scope: []
source_attribution: writ-native
confidence: battle-tested
staleness_window: 365
enforcement: 'Advisory: no hook checks .gitignore in native Mistty; the mode gates
  still apply because git worktree add counts as an edit.'
trigger_keywords: []
trigger: When the agent runs git worktree add <path> where <path> is inside the repo
  tree and is not listed in .gitignore.
pass_example: Agent confirms .gitignore contains '.worktrees/' or equivalent, then
  runs 'git worktree add .worktrees/feature-x'. Gate permits.
rationale: Non-ignored project-local worktrees pollute the main branch's working tree
  and cause accidental commits. The mode gates still apply because git worktree
  add counts as an edit.
tags:
- enforcement
- git
- gitignore
- process
- worktree
red_flag_thoughts:
- Skip the gitignore check
- I'm sure it's fine
- Just this once
violation: Agent runs 'git worktree add ./work_trees/feature-x' without adding './work_trees/'
  to .gitignore. Gate denies the Bash call.
domain: process
authority: human
category: CAT-PROC-001
edges:
- target: CAT-PROC-001
  type: BELONGS_TO
- target: SKL-PROC-WORKTREE-001
  type: GATES
---
# Rule: Worktree gitignore safety

Advisory: the mode gates still apply because git worktree add counts as an edit.
