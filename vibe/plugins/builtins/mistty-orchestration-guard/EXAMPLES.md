# Examples

## 1. Setup (MISTTy)

The standalone hub plugin installs from the hub root:

```
python3 scripts/install.py mistty-orchestration-guard
```

The cli-mistty builtin ships with Vibe and is off by default: write `{"enabled": true}` to `~/.vibe/mistty-hub/mistty-orchestration-guard/config.json` (or toggle it from /plugins manage), then start a new session so the three hooks load (pre_tool guard, post_tool, pre_agent). State lands in `~/.vibe/mistty-hub/mistty-orchestration-guard/`. Tag the orchestrator session:

```
$ python3 ~/.vibe/plugins/mistty-orchestration-guard/bin/mistty-orchestration-guard role set d41f0c2e orchestrator
d41f0c2e -> orchestrator
```

## 2. A pane-index steer is refused (K1)

The session calls `send_to_session` with `session_id: "%34"`:

```
{"decision": "deny", "reason": "K1: pane indexes rot at every resurrect, reorg and reboot, so a %NN target steers the wrong session. Address the session by its id or unique title instead. ..."}
```

One audit line lands in `audit.jsonl`:

```
{"ts":"2026-12-12T14:02:11Z","harness":"mistty","session_id":"d41f0c2e","rule_id":"K1","severity":"deny","tool_name":"send_to_session","cwd":"/work/mistty","role":"orchestrator"}
```

The same call with `session_id: "25ea0699"` prints nothing and passes. `tmux capture-pane -t %34` also passes: read-only subcommands keep a pane target. `git commit -m "fix pane %34"` passes: the matcher reads the command structure, not prose.

## 3. The third nudge to a silent worker is refused (K3)

Three `send_to_session` calls with `delivery: "queue"` to `w-7` in a row: the first two print nothing, the third prints the K3 deny. A `delivery: "start_turn"` to the same target resets the counter, so a fresh dispatch starts at zero.

## 4. An orchestrator editing source is refused (K9)

With `d41f0c2e` tagged orchestrator, `write_file` on `hub/plugins/.../steer.py` is denied; `write_file` on the run folder's `handover.md` passes. An untagged session, or one tagged worker, is never blocked by K9.

## 5. A token in tool input is refused without being echoed (SECRETS)

A `write_file` whose content embeds a fake `sk-` token is denied. Neither stdout, stderr nor the audit line contains the token value; the reason names the pattern kind only.

## 6. Reading the audit log

```
$ python3 ~/.vibe/plugins/mistty-orchestration-guard/bin/mistty-orchestration-guard audit
3 audit line(s)
K1 mistty deny=1
K3 mistty deny=1
SECRETS mistty deny=1
```

## 7. Claude Code

Point a PreToolUse hook at the wrapper in a project's `.claude/settings.json` (never installed here, snippet only):

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash|Read|Write|Edit|MultiEdit|Grep",
        "hooks": [
          {
            "type": "command",
            "command": "python3 \"$CLAUDE_PROJECT_DIR/.claude/hooks/claude_guard.py\""
          }
        ]
      }
    ]
  }
}
```

Copy `hooks/claude_guard.py` plus the plugin's `lib/`, `rules/` and `_shared/` next to it. On deny the wrapper prints the reason to stderr and exits 2; on allow it exits 0. Tool mapping: Bash to bash, Read to read_file, Write to write_file, Edit/MultiEdit/NotebookEdit to edit, Grep to grep. Claude audit lines carry `"harness": "claude"`.

## Why it works this way

Every decision is deterministic and reads only the event on stdin plus `rules/rules.json`, so the same call gets the same verdict in MISTTy and in Claude Code. State (nudge counters, roles, audit) lives outside the plugin folder so it survives reinstalls, and every audit write is one O_APPEND line, so parallel sessions never interleave. The hook fails open on malformed events and fails closed only through the host's `strict` key on pre_tool, so a crash in the guard never silently allows a malformed event nor breaks unrelated calls.
