# mistty-herdr, live

## Setup

Install from the hub root: `python3 scripts/install.py mistty-herdr`, then start a new Vibe session. Needs `python3` on the PATH; the hook reports only inside a herdr pane.

## The demo

Start a session with `HERDR_ENV=1` in the environment, inside tmux, with no herdr pane attached, then ask it anything:

```text
$ HERDR_ENV=1 vibe
> What does notes.py print? One line.
⏵ Read 1 file, thought
  3 — add(3) appends 3 to the default list and sums it.
```

The turn runs, the answer arrives, `/exit` quits cleanly. That is the fail-open path, demonstrated live: without `HERDR_BIN_PATH` and `HERDR_PANE_ID` the hook exits before it calls herdr, and a report never disturbs a turn.

Inside a real herdr pane those variables are set, and the same hook drives the pane through the report contract, as the shared fixtures pin it:

```text
herdr pane report-agent pane-1 --source mistty --agent vibe --state working --seq 7 --agent-session-id s1 -- vibe --resume s1
herdr pane report-agent pane-1 --source mistty --agent vibe --state blocked  --seq 8 --message "Allow the write?"
herdr pane release-agent   pane-1 --source mistty --agent vibe --seq 9
```

`working` on turn start, `blocked` on an approval or a question, `idle` when the turn ends, `release-agent` when you quit.

## Why it works this way

The herdr pane owns the display, so the hook only speaks when it knows both the binary and the pane, and every failure exits 0 with empty stdout: a missing or slow herdr costs nothing. The pane's last report lives in one small state file per pane under `~/.vibe/mistty-hub/herdr/`, because each hook call is a fresh process and `PLUGIN_DATA` is per session. The fixtures run the hook against a stub herdr and compare the calls, so the report flow above is tested, not just described.
