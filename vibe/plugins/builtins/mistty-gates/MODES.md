# mistty-gates modes

| Mode | Refuses until | Opened by |
| --- | --- | --- |
| work | Every edit but `plan.md`, `PLAN.md` and `plans/`, then every source edit (test files pass) | `mistty-gov approve plan`, then `mistty-gov approve tests`; `mistty-gov approve` opens both |
| debug | Every edit but the plan, until a root cause is recorded | `mistty-gov root-cause "<text>"` |
| investigate | Every edit but the plan | `mistty-gov approve` (the write gate) |
| review, conversation | Every edit, always | `mistty-gov mode work` |
| patch | The shared classes below; secrets stay refused | `mistty-gov yes <class>` for one call |
| dev (alias god) | Nothing; secrets allowed | |

In every mode but dev, reading or writing a secret (`.env`, keys, `.pem`) is refused, and so is a `git commit` with conflict markers staged.

## Shared classes

A shell call that reaches past the session's own worktree is refused whatever the mode says, because another session may hold the branch, the worktree or the stash stack. The mode is the session's own answer; this one it cannot give. The user releases one call with `mistty-gov yes <class>` from their own terminal: one class, one call, 120 seconds.

| Class | What it reaches |
| --- | --- |
| push | A push that forces, deletes or targets a protected branch |
| amend | `git commit --amend` |
| merge | `gh pr merge`, `glab mr merge` |
| stash | Any `git stash` subcommand except `list` and `show` |
| worktree | `git worktree remove`, `rm`, `prune`, `move` |
| checkout | `git checkout` with `--` or a path, and `git restore` |
| reset | `git reset --hard`, `git clean -f` |

Dev mode refuses none of them: the user set that mode, and a session can neither set a mode nor write the lease. A second `yes` replaces the first, so a lease never covers two classes; the call that consumes it renames it, so a second call asks again.

A damaged state file counts as review until `mistty-gov` rewrites it. Subagents meet the same gate.
