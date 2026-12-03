---
technique_id: TEC-PROC-TEST-POLLUTION-001
node_type: Technique
severity: medium
source_attribution: writ-native
evidence: A bisection script implements the search against the suite's own collection
  order; a full-suite-only Neo4j EntityNotFound failure was the historical instance
  of the class, ruled out by hand because no tool existed.
confidence: peer-reviewed
staleness_window: 365
trigger_keywords:
- pollution
- passes in isolation
- bisect
- test order
- shared state
- full suite
project: writ
trigger: When a test fails in the full suite and passes in isolation, or when a file
  or directory appears during a test run and no one knows which test created it.
rationale: The instinct is to read every suspect test, which scales with the suite
  and usually finds the wrong one; bisection is logarithmic and produces a reproduction
  command as its output. Reordering the suite to make the failure go away destroys
  the evidence and leaves the shared state broken.
tags:
- testing
- pollution
- bisect
- isolation
- technique
- process
domain: process
authority: human
scope: task
statement: 'A failure that only appears in the full suite is a claim about test ORDER,
  so bisect the order: confirm the victim passes alone, confirm the full candidate
  set reproduces, then halve the candidate set until one module is left. Never repair
  it with a retry or by reordering the suite.'
last_validated: '2026-08-13'
category: CAT-PROC-001
edges:
- target: PBK-PROC-DIAGNOSE-HEISENBUG-001
  type: DEMONSTRATES
- target: CAT-PROC-001
  type: BELONGS_TO
---
# Technique: Find the test that pollutes another test

## Procedure

1. **Confirm it is order-dependent.** Run the victim alone. If it fails alone, this is not
   pollution and this technique does not apply.
2. **Confirm the candidate set reproduces it.** Everything the suite collects BEFORE the victim, in
   collection order, then the victim. If that does not reproduce it, the interaction is not in this
   ordering (parallelism, or an external resource).
3. **Halve.** Run the first half then the victim. If it reproduces, recurse into that half; if not,
   recurse into the other. When NEITHER half reproduces alone, two or more modules interact: stop
   bisecting and read both halves for the shared resource.
4. **Name the shared state.** A module-scoped fixture, a singleton, a class attribute, an
   environment variable, a file on disk, or a database. The polluter is where it is written; the
   fix is usually where it is not restored.
5. **Fix the leak, not the order.** Making the suite pass by reordering it leaves the shared state
   broken for the next reader.

The bisection script run against a victim test runs steps 1-3 and prints the
reproduction command. Its artifact-output form answers the other question in the same class:
which test created this file.
