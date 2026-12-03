---
technique_id: TEC-PROC-HYPOTHESIS-001
node_type: Technique
severity: medium
source_attribution: writ-native
evidence: peer-reviewed
confidence: peer-reviewed
staleness_window: 365
trigger_keywords:
- hypothesis
- falsifiable
- root cause
- observable evidence
- what changed
- narrow it down
- ruled out
- confirm the cause
project: writ
trigger: 'During systematic debugging Phase 3, when evidence is gathered and a testable
  hypothesis about root cause must be formed: what changed, what has been ruled out,
  and what observation would confirm the cause.'
rationale: Untested hypotheses produce scattershot fixes. The IF-THEN structure forces
  the hypothesis to be falsifiable, which catches wrong hypotheses before a wrong
  fix is written.
tags:
- debugging
- falsifiable
- hypothesis
- process
- technique
domain: process
authority: human
scope: task
statement: Form hypothesis as a statement of the form 'IF cause X, THEN we would observe
  evidence Y.' Write a failing test that isolates Y. Test the hypothesis before implementing
  fix.
last_validated: '2026-04-21'
category: CAT-PROC-001
floor_modes:
- debug
edges:
- target: PBK-PROC-TDD-001
  type: DEMONSTRATES
- target: CAT-PROC-001
  type: BELONGS_TO
- target: PBK-PROC-DEBUG-001
  type: DEMONSTRATES
---
# Technique: Hypothesis testing in debugging

## Structure

`IF <cause>, THEN <observable evidence>`

Example: IF the race condition is in the totals collector, THEN running two concurrent cart updates should produce a split-discount total. The failing test encodes exactly that.

Each falsified hypothesis is how you narrow it down: a cause you have ruled out is progress, not a wasted cycle.

## Integration with TDD

The failing test that isolates the hypothesis is the same test that will verify the fix. One artifact, two uses: hypothesis test + regression test.
