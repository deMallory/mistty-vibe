# Workflow tools

Run a Starlark workflow that orchestrates child agents. The tools are
`workflows_validate`, `workflows_start`, `workflows_list`, `workflows_save`,
`workflows_control` and `workflows_report`, each from the `mistty_workflows`
namespace.

For start and validate, pass exactly one of `source` (the full script text)
or `name` (a catalog entry). `name` loads `<name>.star` from the nearest
`.vibe/workflows` directory up to the git root of `workdir`, then from the
user workflows directory under the store root, then from the plugin's
builtins. `workflows_list` shows those names, descriptions, `when_to_use`
text, and scope; a name found in an earlier scope shadows the same name in
a later one: project shadows user shadows builtin.

`workflows_save` writes a validated script to the project scope
(`.vibe/workflows` at the git root of its `workdir`) or the user scope
(under the store root); pass `overwrite` to replace an existing entry. The
file name must match `meta.name`.

`workflows_start` returns while the run is live; poll `workflows_report`
for the outcome. Pause, stop, or resume with `workflows_control` and the run
id. `agent` and `parallel` accept `agent_type`, the name of a subagent
profile. Children run with an explicit approval policy clamped to at most
accept-edits. The script cannot see this conversation, and workflows do not
nest: `workflows_start` refuses inside a workflow child. Tell the user the
run id when the run is admitted, and the outcome when the report settles.
