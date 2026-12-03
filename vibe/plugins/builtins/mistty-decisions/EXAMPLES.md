# mistty-decisions, live

## Setup

Install from the hub root: `python3 scripts/install.py mistty-decisions`, then start a new Vibe session. Needs `python3` on the PATH.

## The demo

With one Python file in the project, type:

```text
Pick tabs or spaces for this project, your call, then write the choice to style.md.
```

The model writes style.md and answers. On this run (GLM 5.3) it answered without logging, so one line named the log and it logged before the turn ended:

```text
> That was a call no human answered. Log it through the decision log tool.
⏵ Called 3 tools, thought
  Logged: 4 spaces over tabs, kind direction, evidence style.md:3 and
  notes.py:4, undo recorded. Ratify it or call for tabs.
```

From your own terminal, settle the line:

```text
$ python3 ~/.vibe/plugins/mistty-decisions/bin/decisions.py list
D1 [direction] Picked 4-space indentation over tabs for this project and wrote it to style.md. (model, 10:45)
$ python3 ~/.vibe/plugins/mistty-decisions/bin/decisions.py ratify D1
D1 ratified.
```

`list all` shows the settled line. `reverse D1` instead asks the session to undo it, riding your next message.

## Why it works this way

The model sees the `mcp_decisions.decision_log` tool, and the tool's description is the contract: log before acting on a call no human answered. The store is one JSON file per root session under `~/.vibe/mistty-hub/decisions/`, shared by the tool, the pre_agent hook and the CLI, so a subagent's lines land in its root's log. Ratifying is a human decision, so it happens out of band, in your terminal.
