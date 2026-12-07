# mistty-checks

Sends a turn back when its final answer claims what the turn did not do: "tests pass" with no test run or after a failing one, a fix said to be verified with no `mutation:` record, a number or sha no tool input or output of the turn carried, a causal claim with no reviewer pass, files changed after the last test run, or an announced action with no result. The record also counts the turn's approvals from the session journal and the two read fields. At most 2 send-backs per turn, one question each; subagent turns are never sent back.

After each `write_file` or `edit`, it checks the file: Python is compiled and, when `ruff` is on your PATH, linted (a project's own `.venv` ruff is never run) for undefined names; Rust `Regex::new` literals are scanned for syntax the regex crate rejects. Findings reach the model only.

Install from the hub root: `python3 scripts/install.py mistty-checks`, then start a new session. Needs `python3` on the PATH. Tests: `python3 -m unittest discover tests` in this folder. The reviewer check calls `task` with agent `reviewer`, which asks for approval unless `reviewer` sits in `[tools.task] allowlist` in your config.

A quoted phrase, or one after a negation in its sentence ("I did not say the tests pass"), is not a claim.

Unofficial community project: not affiliated with or endorsed by Mistral AI. The Mistral name, trademarks and logos are the property of Mistral AI.
