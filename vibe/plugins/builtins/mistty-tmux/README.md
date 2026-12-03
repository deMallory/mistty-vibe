# mistty-tmux

Unofficial community project: not affiliated with or endorsed by Mistral AI. The Mistral name, trademarks and logos are the property of Mistral AI.

Shows what the Vibe session is doing in the tmux pane border: working while a turn runs, blocked on an approval or a question, idle when the turn ends. It sets the pane options `@mistty_state` and `@mistty_resume` (`vibe --resume <id>`) through the `tmux` binary and unsets both when the session ends. Needs tmux 3.1 or newer (pane options).

Install from the hub root: `python3 scripts/install.py mistty-tmux`, then start a new session inside tmux. Needs `python3` and `tmux` on the PATH.

Show the state on the pane border in `~/.tmux.conf`:

    set -g pane-border-status top
    set -g pane-border-format ' #{?@mistty_state,#{@mistty_state},} '

Outside tmux every hook exits at once, and a subagent never writes the pane.
