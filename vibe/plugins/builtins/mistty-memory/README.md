# mistty-memory

Keeps the user's rules and facts per repo, under `~/.vibe/mistty-hub/memory/`. Before each main-session turn, the records that match the message go to the model as context, ranked by BM25 on their words. A record is sent once per session.

The model stores a record through the `memory` skill, which runs `python3 bin/mistty-memory.py add|list|forget`. You can run it too; `import <index.md>` turns each `- ` line of a markdown index into a record, as a dry run until `--apply`. A near-duplicate bumps a count instead of a new record; a close one with a flipped negation or number is kept as contested. A forgotten record never comes back.

Install from the hub root: `python3 scripts/install.py mistty-memory`, then start a new session. Needs `python3` on the PATH. Tests: `python3 -m unittest discover tests` in this folder.

What this plugin kept and lost from the 2.x memory module: [PORT.md](PORT.md).

Unofficial community project: not affiliated with or endorsed by Mistral AI. The Mistral name, trademarks and logos are the property of Mistral AI.
