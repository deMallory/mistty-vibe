# mistty-sessions

Session search, list and read for the 3.x fork: the 2.x sessions tools back,
as a bundled plugin. A stdio MCP server offers `sessions_list`,
`sessions_search` and `sessions_read` over the Vibe 3.1.5 session store of
the current home.

- The store is `<home>/logs/session/unified/<session_id>/`: `meta.json` for
  the record, `CURRENT` to the live generation, and the generation manifest
  to the projection chunks that hold the transcript.
- The home follows the shared order: `VIBE_HOME`, else the home behind
  `PLUGIN_DATA`, else `~/.vibe`. In a session the MCP server sees only
  `PLUGIN_DATA`, and recovers the home from it; a terminal run without
  `VIBE_HOME` lands on `~/.vibe`, so export `VIBE_HOME` (the mistty3 home is
  `the mistty3 home`) when driving the store by hand.
- Read only. Nothing is written, repaired or rewritten; an unreadable session
  is skipped, never a failure.
- Stdlib only. Tests: `uv run --no-sync pytest vibe/plugins/builtins/mistty-sessions`
  from the repo root.

Unofficial community project: not affiliated with or endorsed by Mistral AI.
The Mistral name, trademarks and logos are the property of Mistral AI.
