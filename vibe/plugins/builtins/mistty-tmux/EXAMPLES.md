# mistty-tmux, live

## Setup

Install from the hub root: `python3 scripts/install.py mistty-tmux`, start a new Vibe session inside tmux, and show the state on the pane border in `~/.tmux.conf`:

    set -g pane-border-status top
    set -g pane-border-format ' #{?@mistty_state,#{@mistty_state},} '

Needs tmux 3.1 or newer, and `python3` plus `tmux` on the PATH.

## The demo

Send a prompt and watch the pane border. During the turn the option reads `working`, after the answer it reads `idle`:

```text
$ tmux show-options -p -v -t %22 '@mistty_state'
idle
> Count the words in style.md if it exists, else say none.
$ tmux show-options -p -v -t %22 '@mistty_state'   # mid-turn
working
  style.md has 23 words. Counted with wc -w in the project directory.
$ tmux show-options -p -v -t %22 '@mistty_state'   # after the answer
idle
```

The border renders the same value through the format above: ` working ` while the model works, ` idle ` once it answers. An approval or a question shows `blocked`, and quitting Vibe clears the border.

## Why it works this way

The hook drives the pane through two pane options, `@mistty_state` and `@mistty_resume`, set with the `tmux` binary, so your own `pane-border-format` decides what the border looks like. Only the root session moves the pane: a subagent's turns end inside its parent's turn, so it never writes the border. Outside tmux the hook exits at once, and a state that cannot be set costs nothing.
