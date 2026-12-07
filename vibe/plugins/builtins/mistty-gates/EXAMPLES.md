# mistty-gates, live

## Setup

Install from the hub root: `python3 scripts/install.py mistty-gates`, then alias it once: `alias mistty-gov='python3 $VIBE_HOME/plugins/mistty-gates/bin/mistty-gov.py'`. In the folder you start Vibe in, run `mistty-gov mode work` from your own terminal, never from the session. No mode set means the gate is off.

## The demo

Ask the session to edit a file. Work mode refuses the edit until you approve the plan out of band, and the refusal names exactly what you run. This ran live; the refusal line comes from the session log:

```text
> Add a line to notes.txt: the gates demo was here.
Refused: work mode allows no edit until the user approves the plan. Write the
plan to plan.md, then the user runs `mistty-gov approve`. The user runs it in
their own terminal: ask them, then retry. Never run it yourself.
Not done: the gates plugin blocks every edit until the plan is approved.
```

The model then writes plan.md, a file work mode allows, and hands you the command. After `mistty-gov approve` in your terminal, the same edit goes through:

```text
$ mistty-gov approve
Mode: work
Gate plan: open
Gate tests: open
Refuses: nothing
> The gate is open now. Retry the notes.txt edit.
Done. notes.txt now has two lines; the second is the gates demo was here.
```

## The shared class demo

Same setup, plan and tests gates open, so the mode allows every write. A call that reaches past the session's own worktree still asks. The refusal below is the exact reply of the fixture `fixtures/gate/work-bash-git-stash-asks.json`, run through the real hook:

```text
> git stash -u
Refused: a change to the shared stash stack is shared with other sessions, so no
session's own answer lifts it. Only the user lifts it: `mistty-gov yes stash` in
their own terminal releases one call within 120 seconds. Never run it yourself.
```

`mistty-gov yes stash` in your terminal releases the next call of that class and nothing else. The verb prints:

```text
$ mistty-gov yes stash
One stash call is released within 120 seconds, then the gate asks again.
```

The next `git stash -u` reaches the hook with no refusal, and the one after it is refused again with the wording above. That sequence is the test row `test_a_lease_releases_one_call_and_then_asks_again`; a lease for another class releases nothing, and neither does one older than 120 seconds.

A read of the stack shares nothing, so it is not refused. The fixture `fixtures/gate/work-bash-git-stash-list-allowed.json` runs `git stash list` through the same hook and expects no reply; `git stash show -p` answers the same, and the test row `test_a_read_of_the_stash_does_not_ask` pins both. The next command that asks is a worktree removal, the fixture `fixtures/gate/work-bash-git-worktree-remove-asks.json`, which names what one yes releases:

```text
> git worktree remove ../wt
Refused: a change to a worktree another session may be running in is shared with
other sessions, so no session's own answer lifts it. Only the user lifts it:
`mistty-gov yes worktree` in their own terminal releases one call within 120
seconds. Never run it yourself.
```

## Why it works this way

Only `mistty-gov` writes the per-project state file, so approval never comes from prompt text, which any plugin can rewrite. The model reads the mode from a banner but cannot open a gate: every tool call that names `mistty-gov` is refused in every mode, in root sessions and subagents alike. The refusal names the exact command you run, so the loop closes through your terminal, never the session.
