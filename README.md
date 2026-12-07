# MISTTy

[![CI Status](https://github.com/deMallory/mistty-vibe/actions/workflows/ci.yml/badge.svg)](https://github.com/deMallory/mistty-vibe/actions/workflows/ci.yml)
[![Python Version](https://img.shields.io/badge/python-3.12%2B-blue)](https://www.python.org/downloads/release/python-3120/)
[![License](https://img.shields.io/github/license/deMallory/mistty-vibe)](https://github.com/deMallory/mistty-vibe/blob/main/LICENSE)

```
█   █ █████ █████ █████ █████ █   █
██ ██   █   █     █     █      █ █
█ █ █   █   █████ █     █       █
█   █   █       █ █     █       █
█   █ █████ █████ █████ █████   █
```

MISTTy is a fork of [Mistral Vibe](https://github.com/mistralai/mistral-vibe), the open-source coding agent for your terminal. Describe what you want, and it reads your code, edits files and runs commands, asking before it does anything risky.

On top of upstream Vibe, MISTTy ships a plugin stack that governs and observes every session: edit gates with a governor and its off switch, a session watcher, a per-turn context ledger, a rules corpus with an enforcer, Starlark workflows, an OS sandbox for shell commands, and cross-session peers. [MISTTY.md](MISTTY.md) is the divergence ledger: one row per file the fork changes, with the reason.

## Get started

Prerequisites on macOS or Linux: [uv](https://docs.astral.sh/uv/) and Python 3.12 or higher (uv downloads a suitable Python when needed). Building the terminal UI from source also needs [Rust](https://rustup.rs).

```bash
git clone https://github.com/deMallory/mistty-vibe.git
cd mistty-vibe
uv sync --all-extras
uv run mistty3
```

The distribution name is still `mistral-vibe` (see [MISTTY.md](MISTTY.md)), so the console scripts land as `vibe`, `vibe-acp` and the fork's `mistty3`. `mistty3` runs the agent with `~/.mistty3` as its home; `vibe` keeps the upstream `~/.vibe` home.

Once installed, run the agent in your project and sign in with your Mistral account or an API key. Type `/help` to see every command.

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

Copyright 2025 Mistral AI. MISTTy fork additions copyright the MISTTy contributors. Licensed under the [Apache License, Version 2.0](LICENSE).
