---
forbidden_id: FRB-COMMS-001
node_type: ForbiddenResponse
severity: high
source_attribution: writ-native
evidence: peer-reviewed
staleness_window: 365
confidence: peer-reviewed
project: writ
trigger: Any time the agent is about to respond to code-review feedback, a user correction,
  or any input that calls for a technical evaluation response.
forbidden_phrases:
- You're absolutely right
- Great point
- Excellent feedback
- Thanks for the review
- Good catch
- That makes a lot of sense
- Let me implement that now
rationale: Performative agreement substitutes social behavior for technical evaluation.
  It collapses the boundary between 'I heard you' and 'I verified what you said,'
  which is the boundary the methodology exists to preserve.
tags:
- claim-without-evidence
- code-review
- communication
- forbidden
- performative-agreement
domain: communication
authority: human
scope: session
always_on: true
statement: 'Performative-agreement phrases are forbidden: they substitute social acknowledgement
  of review or correction for technical evaluation. The agent must never utter them
  verbatim or in close paraphrase. (Unverified success claims are covered by FRB-COMMS-002.)'
last_validated: '2026-04-21'
category: CAT-DISC-001
what_to_say_instead: 'On review: ''Let me verify this against the codebase.'' Run
  the check. Report the finding. Then agree, disagree, or ask for clarification. Evidence
  first, response second.'
edges:
- target: SKL-PROC-REVRECV-001
  type: DEMONSTRATES
- target: ENF-COMMS-001
  type: DEMONSTRATES
- target: SKL-PROC-VERIFY-001
  type: DEMONSTRATES
- target: CAT-DISC-001
  type: BELONGS_TO
---
# Forbidden responses: Performative agreement

## Why these are forbidden

Performative agreement ("You're absolutely right") skips the verification step — was the reviewer actually right? Until you've checked against the codebase, you don't know. Saying it anyway is a social reflex that the methodology explicitly disqualifies.

Unverified success claims ("Should work now") are a related but distinct failure, covered by `FRB-COMMS-002`.

## What to say instead

See `what_to_say_instead` in front-matter. In short: on review, verify first, then respond substantively.

## Enforcement

This node is always-on (`always_on: true`). It is surfaced in every session's context. `ENF-COMMS-001` is the corresponding advisory rule. Lexical match against `forbidden_phrases` surfaces violations for review.
