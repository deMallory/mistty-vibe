---
antipattern_id: ANT-PROC-DEBUG-001
node_type: AntiPattern
severity: high
source_attribution: writ-native
evidence: peer-reviewed
confidence: peer-reviewed
staleness_window: 365
trigger_keywords:
- fourth fix
- simultaneous changes
- one change at a time
project: writ
counter_nodes:
- PBK-PROC-DEBUG-001
- ENF-PROC-DEBUG-001
trigger: When the agent attempts multiple fixes simultaneously, or attempts a fourth
  fix after three have failed on the same bug.
rationale: Parallel changes destroy the ability to attribute cause. Repeated fix attempts
  without new hypotheses indicate the bug model is wrong — the bug is architectural,
  not tactical.
tags:
- anti-pattern
- debugging
- multi-fix
- process
- three-fix-rule
domain: process
authority: human
named_in: writ-methodology:systematic-debugging
scope: task
statement: 'Multiple fixes at once or one-more-fix-attempt: attempting simultaneous
  changes makes it impossible to attribute cause; attempting a fourth fix after three
  failures means the architecture is wrong, not the patch.'
last_validated: '2026-04-21'
category: CAT-DISC-001
edges:
- target: CAT-DISC-001
  type: BELONGS_TO
- target: PBK-PROC-DEBUG-001
  type: COUNTERS
- target: ENF-PROC-DEBUG-001
  type: COUNTERS
---
# Anti-pattern: Multiple fixes / fourth-fix

## Counter

One change at a time. Verify each. If three fixes failed: stop. Re-examine the architecture. The bug is bigger than a patch.
