# mistty-style, live

## Setup

Install from the hub root: `python3 scripts/install.py mistty-style`, then start a new Vibe session in the folder you want the voice in. Nothing else to configure.

## The demo

Ask for a piece of writing and read the reply. This ran live in a session of the demo project:

```text
> Write a two-paragraph announcement of this demo project.
Announcement below, drawn from the README, the file tree, and one test run.
Announcement
This project exists to demo the mistty-hub plugins live. The README calls it
small, and it is: one commit on main, three files. The plugins are the show.
Each one runs against this checkout while you watch.
Today the repo holds README.md, notes.txt, and stray.py. The files exist so
the plugins have something to touch. Treat them as scratch. Bring requests:
which plugin to show first, which file to change.
```

The reply leads with the result, keeps sentences short, and ends on what the person decides. No filler, no praise openers.

## Why it works this way

A `pre_agent` hook adds a short reminder of the voice rules to every user message, for the model only. Vibe runs the hook once per message, so the reminder rides each turn instead of sitting in a system prompt a long session drifts away from. The full rules ship as the `voice` knowledge page, and a subagent never gets the reminder: it writes for its parent, not for the person.
