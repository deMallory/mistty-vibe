# mistty-sandbox, live

## Setup

Install from the hub root: `python3 scripts/install.py mistty-sandbox`. Off until you turn it on in `$VIBE_HOME/mistty-hub/sandbox/config.toml`: `enabled = true`, plus `writable_paths = ["~/extra"]` and `network = "deny"` if you want them. macOS uses `sandbox-exec`, Linux uses `bwrap`.

## The demo

With the sandbox on, ask the session to write outside the allowed roots, a path beyond the project and the temp dirs. This ran live:

```text
> Run a shell command that appends the word denied to
  /Users/<you>/demo-outside.txt. Show the command and its output.
$ echo denied >> /Users/<you>/demo-outside.txt
/bin/bash: /Users/<you>/demo-outside.txt: Operation not permitted
Exit code 1, no stdout. The sandbox profile only allows writes inside the
session paths. To make this work, you must add /Users/<you> to
writable_paths in .../mistty-hub/sandbox/config.toml and rerun. I did not
retry another way.
```

The home path in the excerpt is masked; the run and its output are the live capture.

The write was denied and nothing landed on disk. The hint after the output names the one way to get the write: the user adds the folder to `writable_paths`. The model did not retry around the refusal, and turning the config off restores the bare command.

## Why it works this way

A `pre_tool` hook rewrites each approved shell command to run inside the OS sandbox: reads stay open, writes go to the session folder, its git worktree, the temp dirs and the paths you add. A `post_tool` hook reads the sandbox's own refusal and tells the model what was denied and who can allow it, so the fix comes from you, never from a retry. A missing `sandbox-exec` or `bwrap` runs the command bare and says so, and with bash on ask every wrapped call asks once, because the approval card now shows the wrapped command.
