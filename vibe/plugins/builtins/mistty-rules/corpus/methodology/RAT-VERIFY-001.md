---
rationalization_id: RAT-VERIFY-001
node_type: Rationalization
source_attribution: writ-native
thought: I ran the tests earlier in this session, the claim is fine.
evidence: peer-reviewed
confidence: peer-reviewed
staleness_window: 365
project: writ
counter: Stale evidence. Code may have changed since. Run the verification command
  fresh in this message, quote the output, then claim.
trigger: When the agent is about to claim completion and has recent (but not fresh)
  verification evidence in session memory.
rationale: Session-stale evidence is a common trap. Earlier runs attest to an earlier
  state. Fresh runs attest to the current state. Only fresh runs back a current claim.
tags:
- completion-claim
- process
- rationalization
- stale-evidence
- verification
attached_to: ENF-PROC-VERIFY-001
authority: human
domain: process
scope: session
statement: '''I ran the tests earlier in this session, the claim is fine.'' The counter:
  stale evidence. Code has potentially changed since. Run fresh in this message.'
last_validated: '2026-04-21'
category: CAT-DISC-001
edges:
- target: ENF-PROC-VERIFY-001
  type: ATTACHED_TO
- target: CAT-DISC-001
  type: BELONGS_TO
- target: SKL-PROC-VERIFY-001
  type: COUNTERS
---
# Rationalization: Earlier-in-session evidence is enough

Non-retrievable. Bundle-only.
