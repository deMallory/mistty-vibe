---
antipattern_id: ANT-PROC-TDD-007
node_type: AntiPattern
severity: high
source_attribution: writ-native
evidence: peer-reviewed
confidence: peer-reviewed
staleness_window: 365
trigger_keywords:
- absence claim
- search roots
- green scan
project: writ
counter_nodes:
- PBK-PROC-TDD-001
trigger: When a test asserts that something exists NOWHERE -- no caller does X, zero
  occurrences of Y remain -- and selects the files it searches itself (a glob, a directory
  list, a line-by-line match).
rationale: An absence claim passes by finding nothing, so a search that cannot reach
  the code is indistinguishable from a codebase that does not contain it. Every other
  assertion fails when it is pointed at the wrong thing; this one goes green. Proving
  the pattern has teeth against a planted string proves nothing about the roots.
tags:
- anti-pattern
- absence-claim
- coverage
- process
- scope
- tdd
domain: process
authority: human
named_in: writ-methodology:testing-anti-patterns
scope: task
statement: 'Absence claim narrower than its universe: the search covers less ground
  than the claim, so the test reports zero because it never opened the file the offender
  lives in. The tell is a green scan reporting zero while the defect is live. Declare
  the universe the claim covers, and fail the test when the declared search roots
  do not cover it.'
last_validated: '2026-08-08'
category: CAT-DISC-001
edges:
- target: CAT-DISC-001
  type: BELONGS_TO
- target: PBK-PROC-TDD-001
  type: COUNTERS
---
# Anti-pattern: The scan that cannot observe what it claims to prove

## The smell

A test named "nothing does X any more" that searches a directory list, a glob, or one line at
a time. Nobody ever asked where a file of that kind can legitimately live, so the roots are
whichever ones the author happened to have open.

## What it looked like

Three shipped in this repo on one day, 2026-08-08:

- A scan globbed hook scripts under a hooks/ directory and read clean while the
  session-id fallback sat in a shared shell library under bin/lib/ -- the one file
  21 hooks source. It read 37 copies of the fix and never opened the original.
- A scan required `python3 -c` and `json` on the same line, so multi-line embedded blocks
  were invisible: zero reported, five live.
- A third asserted the fallback MUST be produced, encoding the defect as the requirement.

The first two shipped with anti-vacuity tests that planted a matching string. Both proved the
regex had teeth. Neither proved the search reached the code.

## The counter

Declare two things and check both before searching: the universe (every directory a file of
that kind may live in) and the roots this scan opens. Fail when the roots do not cover the
universe, and fail when a file of that kind turns up outside the universe. Read whole files,
never lines. Then prove the guard rejects the original narrow scope, not just that the
pattern matches a plant.
