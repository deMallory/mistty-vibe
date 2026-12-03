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

## Why it works this way

Only `mistty-gov` writes the per-project state file, so approval never comes from prompt text, which any plugin can rewrite. The model reads the mode from a banner but cannot open a gate: every tool call that names `mistty-gov` is refused in every mode, in root sessions and subagents alike. The refusal names the exact command you run, so the loop closes through your terminal, never the session.
