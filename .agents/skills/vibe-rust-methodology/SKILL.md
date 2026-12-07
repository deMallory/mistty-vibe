---
name: vibe-rust-methodology
description: Rebuilds the harness/core Rust standards (vibe-rust-core, vibe-rust-migration) from their sources with the rust-methodology workflow, then plans Python-to-Rust moves with rust-migrate. Use to refresh the standards or plan migration moves, never to edit Rust code.
metadata:
  display-name: Vibe Rust Methodology
  short-description: Rebuild the Rust core standards and plan migration moves
  default-prompt: Use $vibe-rust-methodology to rebuild the harness/core Rust standards from their sources.
---

# Vibe Rust Methodology

Read `README.md` in this folder before launching. It holds the six rules and the model choices. The method is the deliverable; the workflows only execute it.

## Steps

1. Collect arguments as `key=value`. Required: `date` (today, from the environment, never from the script) and `repoRoot` (this checkout). With `through=apply`, also `workDir` (a scratch directory outside the repo) and optionally `moves` and `projectId`.
2. With `through=standards`, the run overwrites `vibe-rust-core`, `vibe-rust-migration`'s SKILL.md and references, and `docs/research/rust-standards-sources.md`. Work on a branch.
3. Call the Workflow tool with `{ scriptPath: "<this folder>/workflow.js", args: { ... } }`. Invoking this skill is the explicit opt-in to multi-agent orchestration: about 47 agents through `standards`, about 35 more for eight moves.
4. Report in five lines: counters (pages read, rules kept and MUST, dropped, to check), unread pages, the critic's gaps, and the first file to read (`vibe-rust-core/SKILL.md`). Do not copy the rules.
5. If the run stops, relaunch with `resumeFromRunId` and the same `scriptPath`.

## What it does not do

It commits nothing, pushes nothing, files no Linear issue and does not edit `Cargo.toml`. Filing the slices TOML goes through the Linear filer, after the plan is approved.
