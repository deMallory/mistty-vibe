# mistty-gates modes

| Mode | Refuses until | Opened by |
| --- | --- | --- |
| work | Every edit but `plan.md`, `PLAN.md` and `plans/`, then every source edit (test files pass) | `mistty-gov approve plan`, then `mistty-gov approve tests`; `mistty-gov approve` opens both |
| debug | Every edit but the plan, until a root cause is recorded | `mistty-gov root-cause "<text>"` |
| investigate | Every edit but the plan | `mistty-gov approve` (the write gate) |
| review, conversation | Every edit, always | `mistty-gov mode work` |
| patch | Nothing; secrets stay refused | |
| dev (alias god) | Nothing; secrets allowed | |

In every mode but dev, reading or writing a secret (`.env`, keys, `.pem`) is refused, and so is a `git commit` with conflict markers staged.

A damaged state file counts as review until `mistty-gov` rewrites it. Subagents meet the same gate.
