# symbols

Look up Python and Rust symbols structurally instead of grepping for text.

The tool answers one `action` per call:

- `search` — find definitions by name. `name` is a case-insensitive substring
  unless `exact` is true; `path` limits the search to a file or directory.
- `outline` — list every symbol a file (or each file under a directory) defines.
- `definition` — find where the name used on a given `line` of a file is defined.
- `references` — every use of the symbol.
- `callers` — what calls the symbol (for classes: its constructions).
- `callees` — the calls inside the symbol's own body.

`search` and `outline` are answered from a local index built by walking the
worktree's git-tracked Python (and Rust, when the grammar is installed) files.
The navigation actions need a language server; without one the call refuses
with a clear status and reason instead of hanging or returning empty rows.

Arguments:

- `action` (required) — one of the actions above.
- `name` — the symbol name; required for every action but `outline`.
- `path` — a file or directory to search or outline; defaults to the workdir.
- `line` — 1-based line of the use site; required for `definition`, `callers`,
  `callees` and `references`.
- `workdir` (required) — absolute path of the tree the call is about.
- `exact` — `search` only: match the full name instead of a substring.
- `max_entries` — row cap, default 50.

Rows give a symbol's qualname, its file and line, and its signature. A cut
result ends with a truncation marker naming how many rows remain.
