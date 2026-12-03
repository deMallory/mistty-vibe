---
antipattern_id: ANT-PROC-FINISH-001
node_type: AntiPattern
evidence: peer-reviewed
project: writ
named_in: writ-methodology:finishing-a-development-branch
scope: task
statement: Finish-time improvisation is an anti-pattern. Present exactly the four
  fixed options (merge+cleanup, push+PR, keep, discard); never invent a fifth path.
  Order cleanup merge -> remove worktree -> delete branch (never delete a branch whose
  worktree still exists). Only remove worktrees this workflow created. Re-run tests
  on the merged result before declaring done.
last_validated: '2026-06-02'
severity: medium
source_attribution: writ-native
staleness_window: 365
confidence: peer-reviewed
trigger_keywords:
- fixed four
- fifth path
- post-merge test
counter_nodes:
- PBK-PROC-FINISH-001
trigger: 'When wrapping up a completed branch: improvising a custom merge/cleanup
  flow, offering options beyond the fixed four, deleting a branch before removing
  its worktree, removing a worktree the workflow did not create, or skipping post-merge
  test re-verification.'
rationale: A fixed option set and a fixed cleanup order eliminate novel-path improvisation
  when attention is lowest (work feels done). Wrong cleanup order orphans worktrees
  or loses commits; removing un-owned worktrees destroys others' state; skipping post-merge
  verification ships an unverified merge.
tags:
- anti-pattern
- branch
- cleanup
- finish
- merge
- process
- worktree
domain: process
authority: human
category: CAT-DISC-001
action_triggers:
- finish
edges:
- target: CAT-DISC-001
  type: BELONGS_TO
- target: PBK-PROC-FINISH-001
  type: COUNTERS
---
# Anti-pattern: Finish-time improvisation

Non-retrievable companion to PBK-PROC-FINISH-001. Captures the finish-time mistakes the
playbook's fixed four-option flow and ordered cleanup exist to prevent.
