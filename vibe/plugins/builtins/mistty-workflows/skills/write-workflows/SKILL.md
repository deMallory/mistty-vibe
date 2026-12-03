---
name: write-workflows
description: Write Starlark workflow scripts for the mistty-workflows plugin. Use when the user asks to create, save, edit, or debug a workflow script, or wants a multi-child research or batch job orchestrated as child sessions.
---

# Writing workflow scripts

A workflow is a Starlark script the `mistty-workflows` plugin runs. Each
`agent()` or `parallel()` call starts a child session that cannot see this
conversation; the script is the only thing the child is told. Children run
with an explicit approval policy clamped to at most accept-edits, and
workflows never nest.

## The meta block

Every script starts with one:

```python
meta = {
    "name": "deep-research",
    "description": "One line, for the catalog listing.",
    "when_to_use": "When to offer this workflow.",
    "phases": [{"title": "Plan"}, {"title": "Report"}],
}
```

`name` is lowercase hyphenated words, at most 64 characters, and must match
the file name when saved. `description` and `when_to_use` are what
`workflows_list` shows.

## Bindings

```python
result = agent("Do the work.", label="worker", agent_type="mistty-agents:worker",
              retry=1, output_schema={"type": "object", "required": ["score"]})
results = parallel([{"prompt": "One.", "label": "one"},
                    {"prompt": "Two.", "label": "two"}])
phase("Research")      # marks progress in the report
pause("user", "why")   # parks the run; a human resumes it
telemetry("event.name", {"prop": 1})  # journaled only, never sent
complete({"answer": result["output"]["score"]})  # ends the run
```

An agent's answer is a dict: `result["output"]`, `result["success"]`. With
`output_schema`, a mismatching answer is restated once, then the child
fails. `parallel` returns a list in slot order. `apply_worktree` is gone:
calling it fails the script with an error naming the removed binding.

## Scopes and saving

Scripts live in three scopes: project (`.vibe/workflows` at the git root),
user (under the plugin's store root), builtin (inside the plugin). A name in
an earlier scope shadows the same name in a later one. Save with
`workflows_save` (`source`, `scope`, `workdir`, `overwrite`), then run by
`name` through `workflows_start`.

## Rules of thumb

Give every child a bounded, self-contained prompt with the question and the
expected output shape. Cross-check claims in a later phase, never in the
same child. Budget admits with `agent_budget`; a spent budget settles
`budget_limited` and resumes with a higher budget without rerunning
finished children. Read `workflows_report` for token and cost totals.
