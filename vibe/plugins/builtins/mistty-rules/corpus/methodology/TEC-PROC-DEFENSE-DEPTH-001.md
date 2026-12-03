---
technique_id: TEC-PROC-DEFENSE-DEPTH-001
node_type: Technique
severity: medium
source_attribution: writ-native
evidence: 'A graph-safety guard refuses a whole-graph wipe against an instance
  nobody marked disposable: an environment guard added after the failure it prevents,
  at a layer below the caller that caused it.'
confidence: peer-reviewed
staleness_window: 365
trigger_keywords:
- validation
- entry point
- invariant
- guard
- root cause
project: writ
trigger: During systematic debugging Phase 4 (implement), when the confirmed root
  cause is an invalid value that travelled through several components before it caused
  the failure.
rationale: A single validation point is bypassed by a different code path, by a refactor,
  or by a mock that never runs it. Each layer catches a class the others miss, which
  is why the count is four and not one.
tags:
- debugging
- validation
- invariant
- technique
- process
domain: process
authority: human
scope: task
statement: 'Validate at every layer the bad value passes through, not only where it
  exploded: entry point, business logic, environment guard, and debug instrumentation.
  One check fixes the bug; the layers make it structurally impossible.'
last_validated: '2026-08-13'
category: CAT-PROC-001
edges:
- target: CAT-PROC-001
  type: BELONGS_TO
- target: PBK-PROC-DEBUG-001
  type: DEMONSTRATES
---
# Technique: Defense in depth after the root cause is confirmed

Apply AFTER the root cause is confirmed, never as a substitute for finding it. Wrapping a symptom in
four layers of validation is symptom-patching with more code.

## Procedure

1. **Trace the data flow.** Where does the bad value originate, and every place it is used.
2. **Map the checkpoints.** List each boundary it crosses; that list is the layer plan.
3. **Add the four layers.**
   - *Entry point*: reject the obviously invalid input at the API boundary, with a message naming
     the parameter and the value.
   - *Business logic*: assert the value makes sense for THIS operation, which the entry point cannot
     know.
   - *Environment guard*: refuse the dangerous operation in the context where it is dangerous (a
     destructive call outside a temp directory during tests, a write against a non-disposable
     instance).
   - *Debug instrumentation*: log the value and the caller at the point of use, so the next
     occurrence arrives with its own forensics.
4. **Test each layer by bypassing the one above it.** A layer nobody proved catches anything is
   decoration.
