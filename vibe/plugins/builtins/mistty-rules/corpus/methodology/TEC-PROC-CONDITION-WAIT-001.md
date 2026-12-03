---
technique_id: TEC-PROC-CONDITION-WAIT-001
node_type: Technique
severity: medium
source_attribution: writ-native
evidence: scripts/test-graph.sh wait_for_bolt polls until a query answers rather than
  sleeping a fixed interval; the schema-readiness gate in the same script polls until
  every index reports ONLINE, with a deadline that reports WHAT was not ready.
confidence: peer-reviewed
staleness_window: 365
trigger_keywords:
- flaky
- sleep
- retry
- timeout
- polling
- condition
project: writ
trigger: When a test or a script waits on asynchronous work with a fixed sleep, or
  when a test is flaky under load or in CI but passes locally.
rationale: A fixed sleep encodes a machine's current speed as a test invariant, so
  the test passes on a fast machine and fails under load, and the usual repair is
  to make the sleep longer, which makes the suite slower without making it correct.
tags:
- testing
- flaky
- async
- timing
- technique
- process
domain: process
authority: human
scope: task
statement: Wait for the condition you care about, not for a guess about how long it
  takes. Poll the actual predicate on a short interval with a hard timeout that fails
  with a named reason; a fixed sleep is correct only when the timing itself is the
  behaviour under test, and then it carries a comment saying why.
last_validated: '2026-08-13'
category: CAT-PROC-001
edges:
- target: CAT-PROC-001
  type: BELONGS_TO
- target: PBK-PROC-DIAGNOSE-FAILING-TEST-001
  type: DEMONSTRATES
- target: PBK-PROC-DIAGNOSE-HEISENBUG-001
  type: DEMONSTRATES
---
# Technique: Condition-based waiting

## Procedure

1. Name the condition the test actually depends on: a file exists, a state reached `ready`, an event
   arrived, a count reached N.
2. Poll that predicate, calling the getter INSIDE the loop so it reads fresh state.
3. Poll on a short interval (10ms in-process, ~1s across a process or a container boundary). Faster
   polling burns CPU and buys nothing.
4. Give every wait a hard timeout, and fail with the condition's name in the message. "Timed out
   after 5s waiting for: index population" is a diagnosis; a bare timeout is a mystery.
5. Never swallow the timeout with a retry. A retry converts a race into a slow race.

```python
def wait_for(predicate, description, timeout_s=5.0, interval_s=0.01):
    deadline = time.monotonic() + timeout_s
    while True:
        result = predicate()
        if result:
            return result
        if time.monotonic() >= deadline:
            raise AssertionError(f"timed out after {timeout_s}s waiting for: {description}")
        time.sleep(interval_s)
```

## When a fixed sleep IS correct

Only when the timed behaviour is the subject: a debounce interval, a throttle window, a ticker. Even
then, wait for the triggering condition FIRST, then sleep a duration derived from the known interval,
and comment the arithmetic ("200ms = 2 ticks at 100ms"). A sleep with no comment is a guess.
