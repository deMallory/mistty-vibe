# mistty-sandbox

Runs each bash and process.start command inside an OS sandbox: `sandbox-exec` on macOS, `bwrap` on Linux. Reads stay open. Writes go to the session folder, its git worktree, temp dirs and the paths you add. A missing binary runs the command unsandboxed and says so.

Install: `python3 scripts/install.py mistty-sandbox`. Stdlib only. Tests, from the hub root: `python3 -m unittest discover -s plugins/python/mistty-sandbox/tests`

Off until you turn it on, in `~/.vibe/mistty-hub/sandbox/config.toml`: `enabled = true`, plus `writable_paths = ["~/extra"]` and `network = "deny"` if you want them.

A wrapped command no longer matches your allowlist, so with bash on `ask` every shell call asks.

Unofficial community project: not affiliated with or endorsed by Mistral AI. The Mistral name, trademarks and logos are the property of Mistral AI.
