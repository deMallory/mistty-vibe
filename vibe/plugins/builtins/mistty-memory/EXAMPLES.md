# mistty-memory, live

## Setup

Install from the hub root: `python3 scripts/install.py mistty-memory`, then start a new Vibe session in your project. Needs `python3` on the PATH. The store lives under `$VIBE_HOME/mistty-hub/memory/`, one folder per repo.

## The demo

Tell the session a rule, then ask about it in a new message. This ran live in a session of the demo project:

```text
> Remember that this project indents with tabs.
Stored: this project indents with tabs, record rule/repo/indent-with-tabs.
> What indentation does this project use?
Tabs, per your rule from the last session. The tab rule comes from your
instruction, not the code.
```

The model stored the record through the memory skill, and the recall hook fed it back as context on the next message. The CLI shows the same record from your own terminal, and `forget` closes it:

```text
$ mistty-memory.py --cwd <project> list
ac3a7e680bbf8b42  current    x1   rule/repo/indent-with-tabs
    This project indents with tabs; use tab characters for indentation, not spaces.
$ mistty-memory.py --cwd <project> forget rule/repo/indent-with-tabs
forgotten: rule/repo/indent-with-tabs ac3a7e680bbf8b42
```

## Why it works this way

Records live per repo in an append-only JSONL log, and before each main-session turn the recall hook ranks them against your message with BM25 and hands the best few to the model, once per session. Capture goes through the memory skill, which runs the same CLI, so you can audit, list and forget every record yourself. A near-duplicate bumps a count instead of adding a record, and a forgotten record never comes back.
