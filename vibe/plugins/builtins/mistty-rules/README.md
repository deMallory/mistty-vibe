# mistty-rules

The 2.x rule corpus, ported as a bundled plugin. The corpus ships inside
`corpus/` and hooks read it from the plugin root; it is too big for a
knowledge page.

## What it does

- `pre_agent` (main sessions): the rules that match the user's message by
  BM25 go back as `additional_context`, plus the always-on block once per
  session.
- `post_tool` (`read_file`, `write_file`, `edit`): the rules that match the
  touched file's path go back as `additional_context`, once per path per
  session.
- Rules are context for the model, never a tool denial; a broken hook exits
  0 with no output.

## Licence

The corpus is the writ-native subset of the 2.x `vibe/core/governance/corpus`
export from the user's own Apache-2.0 repo. Third-party nodes were excluded
at port time; nothing shipped references them. The 25 `CAT-*` routing nodes
are `project: writ` metadata and ship.

## Layout

- `lib/corpus.py` parses the corpus (rules.md markers, YAML frontmatter).
- `lib/retrieval.py` ranks rules: BM25, reciprocal-rank fusion with severity
  and confidence, a graph proximity term, a 0.30 relevance floor. No vector
  channel.
- `lib/injection.py` holds the file-tool paths and the per-session state
  (once-per-session always-on, once-per-path dedupe), file-backed under
  `<home>/mistty-hub/rules/sessions/`.
- `lib/judge.py` validates the judge marks the corpus carries.
- Tests: `python3 -m unittest discover tests` or pytest.
