---
name: mutation-check
description: Proves a fix's tests catch the fix by breaking it on purpose, seeing red, reverting, and seeing green. Use before claiming "fixed" or "tests pass" on a fix PR, and before a reviewer or monitor relays "verified" on a fix.
---

# Mutation Check

A green test run proves nothing until the same tests go red without the fix. The mutation check is that proof: break the fix on purpose, see the cited tests fail, revert, see them pass, and confirm the diff is back to what it was.

It proves the tests catch that one break, not every bug. The mutation must undo the fix itself.

## For the author of the fix

Run the check once per fix, after the fix and its tests are written.

1. Note HEAD and run `git diff` to a scratch file. This is the pre-mutation state.
2. Pick the hunk that is the fix. Undo all of it. If the fix has two arms, flip both. A one-arm flip leaves rows that cannot fail.
3. Apply the mutation with an exact edit. Never use `sed` to revert: a BSD `sed` can match two identical lines, such as two `} else {`, and corrupt the file.
4. Rebuild everything the tests load, compiled extensions included. A stale extension runs the unmutated code and the tests stay green.
5. Run the cited tests. They must fail on assertions. Name the test ids and the failing rows.
6. Revert with an exact edit. Run `git diff` again and compare it to the scratch file. They must match.
7. Rebuild and run the same tests. They must pass.
8. Record it in the PR: the mutated hunk, the test ids, the red run, the revert proof (the empty diff against the scratch file), the green run, and HEAD.

A red run does not count when:

- It is a build error. A compile error is not a red test.
- The build was stale. The red run needs a fresh build.
- The mutation left some cited rows green. Either the rows prove nothing or the mutation was partial.
- The revert leaves a diff.

A mutation that leaves every cited test green means the tests prove nothing. Fix the tests, then run the check again.

## For reviewers and monitors

Treat a mutation window as expected red.

- The author announces a mutation in the session or the PR. Failures inside that window are not a regression. Do not report them as one.
- Read the window as closed only when the diff is back to the pre-mutation state and a green run follows.
- If the author mutates without saying so, ask once. Do not act on the red run alone.

Before you relay "verified", "fixed" or "tests pass" on a fix:

1. Look for the mutation-check record in the PR or the session.
2. If there is no record, run the check yourself on a scratch copy (a fresh clone or a throwaway worktree). Never in the author's working tree.
3. Check each field of the record: hunk, test ids, red run, revert proof, green run, HEAD. A missing field means unproven.
4. Check the failure modes above. A build error, a stale build, a partial mutation or a dirty revert makes the record void.
5. Relay the result with the test ids. Say which step you saw and which you ran.

Two classic misses this check catches: a test that passes without the fix, and a race test that proves nothing.
