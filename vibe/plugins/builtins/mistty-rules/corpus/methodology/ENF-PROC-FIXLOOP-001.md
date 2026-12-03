---
rule_id: ENF-PROC-FIXLOOP-001
node_type: Rule
evidence: 'PBK-PROC-SDD-001:52-54 already routes a BLOCKED dead end to a more capable
  model and records nothing about it; model_preference is recorded in the rule frontmatter
  and carried into the dispatched role.'
project: writ
mandatory: false
scope: task
always_on: false
statement: 'A fix loop is bounded: five rounds per task, one fix dispatch plus one
  scoped re-review each. Rounds 1-3 resume the same implementer with the findings
  verbatim; rounds 4-5 dispatch a FRESH implementer on a more capable model. At the
  cap the controller adjudicates every open finding into one of three recorded dispositions
  and never re-dispatches again.'
last_validated: '2026-08-13'
rationalization_counters: '[{"thought": "One more round will close it.", "counter":
  "That is what round five said. The cap is the decision point, not a suggestion."},
  {"thought": "The reviewer is wrong, so the loop can end now.", "counter": "Adjudicating
  before the cap is pre-judging. Park it at the cap, with the ruling written down,
  where the final review can see both sides."}, {"thought": "I will just fix it myself
  in the controller.", "counter": "A controller fix skips review entirely and burns
  the context that coordinates the rest of the plan."}]'
severity: high
applicability_scope: []
source_attribution: writ-native
confidence: peer-reviewed
staleness_window: 365
enforcement: 'Controller discipline in PBK-PROC-SDD-001. No mechanical gate: the round
  counter lives in the controller''s own ledger, and no hook can see it.'
trigger_keywords:
- fix loop
- re-review
- review findings
- escalate
- adjudicate
trigger: When a dispatched review returns findings and the controller is about to
  send them back to an implementer, or when a fix loop has already run rounds without
  a clean review.
pass_example: Round 3 leaves two findings open. Round 4 dispatches a fresh implementer
  on opus with the report-file path and the framing 'a prior implementer attempted
  this task 3 times; you own it now'. Round 5's re-review leaves one finding open;
  the controller records it as real-but-not-load-bearing and stops.
rationale: 'An unbounded loop spends the whole budget converging on the smallest finding,
  and it hides the case it should surface: three resumes usually mean the implementer
  cannot see its own problem, which is a capability and context problem, not a diligence
  problem. A cap with recorded dispositions turns a stall into a decision someone
  can review.'
tags:
- enforcement
- process
- sdd
- review
- dispatch
- fix-loop
red_flag_thoughts:
- Just one more round
- This finding is not real anyway
- Faster if I fix it here
violation: Round six. Or ending the loop early by ruling a finding contestable, which
  is adjudication with a different name, or re-dispatching the same model on the same
  task with the same context.
authority: human
domain: process
category: CAT-PROC-001
edges:
- target: ANT-PROC-DEBUG-001
  type: RELATED_TO
- target: PBK-PROC-SDD-001
  type: GATES
- target: CAT-PROC-001
  type: BELONGS_TO
- target: ENF-PROC-SDD-001
  type: RELATED_TO
---
# Rule: The fix loop is bounded at five rounds

One round = one fix dispatch + one scoped re-review.

- **Rounds 1-3.** Resume the original implementer with the open review findings verbatim; its context
  is intact. If the harness cannot resume a live subagent, dispatch a fresh one carrying the brief
  path, the report-file path and the findings. The report file is the persistent memory either way.
- **Rounds 4-5.** Escalate: a fresh implementer on a more capable model, with the framing that a
  prior implementer attempted this task N times and it now owns it. A loop that survives three
  resumes usually means the implementer cannot see its own problem; fresh eyes and a capability bump
  are one move, not two.
- **Every round.** The implementer re-runs the tests covering the amended code and appends its fix
  report to the same file. Confirm the report names the covering tests, the command and the output
  BEFORE dispatching the re-review. The re-review is scoped to the fix diff.
- **At the cap, adjudicate.** Every open finding gets exactly one recorded disposition: parked as
  contestable (with the ruling that says why the code stands), parked as real but nothing downstream
  builds on it, or real and load-bearing, in which case rule on the smallest change that unblocks the
  dependent work and carry it into the next task. A silent discard is forbidden.

Adjudicate ONLY at the cap. Adjudicating early to end a loop is pre-judging with a different name.

## Not the 3-fix rule

`ANT-PROC-DEBUG-001` and `PBK-PROC-DEBUG-001` cap FIX ATTEMPTS ON ONE BUG at three, and that rule is
about a wrong bug model. This one caps REVIEW ROUNDS at five, and each round may address several
findings. Both apply: the 3-fix rule fires inside a round, this cap fires across rounds.
