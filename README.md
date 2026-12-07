<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme/hero-pit.svg">
  <img alt="MISTTy: a governed fork of Mistral Vibe, the coding agent for your terminal. 22 plugins ship in the box." src="docs/assets/readme/hero-paper.svg" width="100%">
</picture>

[![CI Status](https://github.com/deMallory/mistty-vibe/actions/workflows/ci.yml/badge.svg)](https://github.com/deMallory/mistty-vibe/actions/workflows/ci.yml)
[![Python Version](https://img.shields.io/badge/python-3.12%2B-blue)](https://www.python.org/downloads/release/python-3120/)
[![License](https://img.shields.io/github/license/deMallory/mistty-vibe)](https://github.com/deMallory/mistty-vibe/blob/main/LICENSE)

MISTTy is a fork of [Mistral Vibe](https://github.com/mistralai/mistral-vibe), the open-source coding agent for your terminal. Describe what you want, and it reads your code, edits files and runs commands, asking before it does anything risky.

On top of upstream Vibe, MISTTy bundles 22 plugins that govern, observe and remember every session. [MISTTY.md](MISTTY.md) is the divergence ledger: one row per file the fork changes, with the reason.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme/rule-pit.svg">
  <img alt="" src="docs/assets/readme/rule-paper.svg" width="100%">
</picture>

## Get started

Prerequisites on macOS or Linux: [uv](https://docs.astral.sh/uv/) and Python 3.12 or higher (uv downloads a suitable Python when needed). Building the terminal UI from source also needs [Rust](https://rustup.rs).

```bash
git clone https://github.com/deMallory/mistty-vibe.git
cd mistty-vibe
uv sync --all-extras
uv run mistty3
```

Sign in with your Mistral account or an API key, then type `/help` to see every command.

`mistty3` runs the agent with `~/.mistty3` as its home. The distribution name is still `mistral-vibe` (see [MISTTY.md](MISTTY.md)), so `vibe` and `vibe-acp` install too, and `vibe` keeps the upstream `~/.vibe` home.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme/rule-pit.svg">
  <img alt="" src="docs/assets/readme/rule-paper.svg" width="100%">
</picture>

## Plugins

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme/plugins-pit.svg">
  <img alt="The 22 MISTTy plugins in four families: govern, observe, remember, run. Each is listed in the table below." src="docs/assets/readme/plugins-paper.svg" width="100%">
</picture>

Every plugin lives in [`vibe/plugins/builtins/`](vibe/plugins/builtins) with its own README. The ones marked "setup" stay off until you give them an endpoint or turn them on; `pilot` runs only by hand.

<details>
<summary>All 22, in their own words</summary>

| Plugin | Family | What it does | Starts |
| --- | --- | --- | --- |
| [gates](vibe/plugins/builtins/mistty-gates) | govern | Modes and gates: refuse source edits until the user approves the plan, out of band. | on |
| [enforcer](vibe/plugins/builtins/mistty-enforcer) | govern | Judges turns and tool calls against judge-marked corpus rules and refuses what breaks one, naming the rule. | setup |
| [checks](vibe/plugins/builtins/mistty-checks) | govern | Sends a turn back when its final answer claims something the turn did not do, such as tests that never ran. | on |
| [rules](vibe/plugins/builtins/mistty-rules) | govern | Adds the corpus rules that match each prompt and each touched file as turn context. | on |
| [decisions](vibe/plugins/builtins/mistty-decisions) | govern | A decision log the model writes before it acts on a call no human answered; you ratify or reverse each line. | on |
| [steer](vibe/plugins/builtins/mistty-steer) | govern | A revocable per-session grant for a steer: a send without one is recorded and refused, a send with one is recorded and delivered. | on |
| [sandbox](vibe/plugins/builtins/mistty-sandbox) | govern | Run approved shell commands in an OS sandbox: sandbox-exec on macOS, bwrap on Linux. | setup |
| [watcher](vibe/plugins/builtins/mistty-watcher) | observe | Builds a session card per turn, raises one notice per episode for uncommitted work, an unanswered ask, an open wait or a silent ledger, and records every notice. | on |
| [ledger](vibe/plugins/builtins/mistty-ledger) | observe | Carries context across turns: post_agent writes a ledger entry for the turn, pre_agent adds the matching entries as context. | setup |
| [reader](vibe/plugins/builtins/mistty-reader) | observe | Reads the session card at each turn end with one opt-in hosted model call, and records a schema-checked risk list, a digest and an optional draft steer in its own call log. | setup |
| [advisor](vibe/plugins/builtins/mistty-advisor) | observe | Scores tool outputs and user prompts on the side with a local scorer server; never blocks a turn, never denies. | setup |
| [entity](vibe/plugins/builtins/mistty-entity) | observe | Runs the Scribe job at turn end: typed facts from the session on a grammar-bound model, returning span ids, recorded per turn and never injected. | setup |
| [herdr](vibe/plugins/builtins/mistty-herdr) | observe | Reports the session's agent state to its herdr pane: working, blocked, idle. | on |
| [tmux](vibe/plugins/builtins/mistty-tmux) | observe | Shows the session state (working, blocked, idle) in the tmux pane border. | on |
| [memory](vibe/plugins/builtins/mistty-memory) | remember | Keeps the user's rules and facts per repo and adds the ones that match each message as context. | on |
| [sessions](vibe/plugins/builtins/mistty-sessions) | remember | Searches, lists and reads the Vibe sessions of the current home. | on |
| [symbols](vibe/plugins/builtins/mistty-symbols) | remember | Search Python and Rust symbols by name and answer code-navigation questions through a language server. | on |
| [style](vibe/plugins/builtins/mistty-style) | remember | A plain, direct writing voice: short replies that lead with the result. | on |
| [skills](vibe/plugins/builtins/mistty-skills) | remember | Eight working skills: design docs, ADRs, tests, mutation checks, Python style, CI pinning, worker orchestration, PR Rust lessons. | on |
| [agents](vibe/plugins/builtins/mistty-agents) | remember | Three role subagents: a read-only reviewer, an implementation worker and a read-only planner. | on |
| [workflows](vibe/plugins/builtins/mistty-workflows) | run | Runs Starlark workflow scripts as supervised child sessions. | on |
| [pilot](vibe/plugins/builtins/mistty-pilot) | run | Freezes a steering pilot pool behind a sha256 stamp and writes one outcome record per task, refusing an id outside the pool. | by hand |

</details>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme/rule-pit.svg">
  <img alt="" src="docs/assets/readme/rule-paper.svg" width="100%">
</picture>

## Hacking on MISTTy

```bash
uv run pytest                              # full test suite, parallel via pytest-xdist
uv run ruff check --fix . && uv run ruff format .
uv run pyright                             # strict type check
uv run pre-commit run --all-files          # full lint pass
```

Read [AGENTS.md](AGENTS.md) for module conventions and the ADR index, and [MISTTY.md](MISTTY.md) before editing an upstream file: every divergence gets a row there. [CONTRIBUTING.md](CONTRIBUTING.md) describes the upstream development setup this fork inherits.

## Documentation

- [Repository docs](docs/README.md): programmatic mode, managed shell tools, proxy setup, ACP setup
- [Divergence ledger](MISTTY.md)
- [Changelog](CHANGELOG.md)
- Upstream documentation: [docs.mistral.ai/vibe](https://docs.mistral.ai/vibe/code/overview)

## Feedback

Bug reports, feature requests and pull requests are welcome on [this fork's issue tracker](https://github.com/deMallory/mistty-vibe/issues). Upstream Mistral Vibe does not accept pull requests; see [CONTRIBUTING.md](CONTRIBUTING.md).

## Data collection and usage

Use of MISTTy is subject to Mistral's [Privacy Policy](https://legal.mistral.ai/terms/privacy-policy). Set `enable_telemetry = false` in `~/.mistty3/config.toml` to turn off telemetry and crash reporting.

## Credits

| Contributor | Role | Link |
| --- | --- | --- |
| Mistral AI | Upstream project (Mistral Vibe) | [mistralai/mistral-vibe](https://github.com/mistralai/mistral-vibe) |
| deMallory | MISTTy fork maintainer | [github.com/deMallory](https://github.com/deMallory) |

## License

Copyright 2025 Mistral AI. MISTTy fork additions copyright 2026 deMallory and the MISTTy contributors; [MISTTY.md](MISTTY.md) lists every file the fork changes, as section 4 of the license asks. Licensed under the [Apache License, Version 2.0](LICENSE).
