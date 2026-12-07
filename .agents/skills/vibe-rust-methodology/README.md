# Rust methodology: the method and the workflows

The Python runtime still makes most decisions that belong in the Rust core (MTY-200). This method writes the standard that Rust must meet, then moves each decision in slices small enough for one PR. The question asked of every rule: where in our core does it apply, and which source says so.

Two workflows run it without its author:

- `workflow.js` (`rust-methodology`) sources Rust idioms, patterns and smells, then writes the `vibe-rust-core` and `vibe-rust-migration` skills. With `through=apply` it also runs the second workflow.
- `../vibe-rust-migration/workflow.js` (`rust-migrate`) applies the migration method to moves. A slice that is still too big goes back in as a move: that is the recursion.

## Run

In Claude Code, from the checkout the skills belong to:

```
Workflow({ scriptPath: "<repo>/.agents/skills/vibe-rust-methodology/workflow.js",
           args: { date: "2026-10-06", repoRoot: "<repo>" } })
```

Then review the two skills. Plan moves by resuming the same run with `resumeFromRunId`, `through: "apply"`, `workDir` and `moves`. The standards replay from cache because no Source to Review prompt reads those three arguments.

| Argument | Role |
|---|---|
| `date` | required, `YYYY-MM-DD`. A workflow has no clock. |
| `repoRoot` | required, the checkout the skills are written into. |
| `through` | `standards` (default) stops after Review. `apply` runs `rust-migrate` next. |
| `workDir` | required with `apply`: a scratch directory outside the repo for the Linear TOML. |
| `moves` | with `apply`: ids from `MOVES` in the script (`MTY-202` to `MTY-209`), or move objects. Default: all eight. |
| `projectId` | Linear project id written at the top of the TOML. |
| `maxDepth` | how many times `rust-migrate` cuts an oversized slice again. Default 1. |
| `styleRef`, `dmSkills` | where `vibe-rust-style` and the dm-claude skills live, if not the defaults. |

Count about 47 agents through `standards` and about 35 more for eight moves.

## The six rules

They are injected in every prompt that judges. A run that breaks them is thrown away.

1. **Scope.** `harness/core` and its pyo3 binding. The Python runtime only as migration source. `vibe/cli-rust` has `vibe-rust-style`.
2. **Inclusion test.** A rule cites a source read in this run and names where it applies: a `path:line` in the core, or a Python decision a move will port. Nowhere to apply means no rule.
3. **Evidence.** A fact about code is a `path:line` opened in this run, at the commit noted.
4. **To check.** A speed-up, a frequency or a false-positive rate is never asserted. It becomes a `TC-xx` entry with what would settle it.
5. **Sources.** The Rust reference, book, style guide and API guidelines, Clippy, rustc and Cargo docs, pyo3, rust-unofficial/patterns, refactoring.guru and fadeevab, corrode, acalustra, Effective Rust, firezone. Nothing else.
6. **Style.** English, short sentences, no emoji, no em dash.

## What `rust-methodology` does

```
Source    Haiku readers fetch each page through a WebFetch extraction prompt, 7 pages per agent
Ground    in parallel: the core engine, the features and binding, the Python decisions, our ADRs and skills
Distill   one architect per theme (types, state, errors, ownership, api, boundary, quality)
Verify    two skeptics per theme: one opens every cited line, one re-reads the source of each MUST rule
Author    clippy counts the proposed lints, then five writers: SKILL.md + lints, patterns, smells, sources, method
Review    a critic finds at most 8 gaps, a fixer applies the ones that hold
Apply     with through=apply: rust-migrate (Map, Slice, Refute, Plan, Critique)
```

Themes move independently through Distill and Verify. A rule wrong on the code disappears. A MUST rule its source does not state becomes a `TC-xx` entry.

## Models and effort

Each agent runs on the cheapest model that does its job. Read-only stages use the `Explore` and `Plan` agent types, which skip the CLAUDE.md files.

| Stage | Agents | Model | Effort | Why |
|---|---|---|---|---|
| Source | about 14 | Haiku | default | the extraction runs inside WebFetch, the agent only compiles |
| Ground | 4 | Sonnet | medium, low for the docs | locating facts, no design |
| Distill | 7 | Sonnet | medium | merge and judge fit against given facts |
| Verify | up to 14 | Sonnet for code, Haiku for sources | medium | refute a short list |
| Lints, sources page, TOML | 3 | Haiku | default | mechanical |
| Writers, critic, fixer | 5 | Sonnet | medium | prose from a verified catalog |
| Method | 1 | Opus | xhigh | the one design call: the recursive method |
| Slice (`rust-migrate`) | 1 per move and cut | Sonnet | high | applies the method, does not invent it |

Prompts carry compact JSON and only the facts of their theme. Fetched pages never enter an agent's context, only their extraction.

## Output

```
.agents/skills/vibe-rust-core/        SKILL.md, references/patterns.md, smells.md, lints.md
.agents/skills/vibe-rust-migration/   SKILL.md, references/python-to-rust.md, checklist.md, workflow.js
docs/research/rust-standards-sources.md   pages read, dropped rules, TC-xx
docs/research/rust-migration-plan.md      with through=apply
<workDir>/slices.toml                     with through=apply, for the Linear filer
```

The result JSON gives the counters, rule ids per theme, unread pages and the critic's gaps.

## What a human still does

Read the skills before `apply`: the method is the deliverable, the workflow only executes it. Approve the plan before any slice is filed. Apply the `[lints]` table from `lints.md` in its own PR. Close the `TC-xx` entries.

## Rerun partially

The result holds a `runId`. After a crash or a prompt edit, relaunch with `resumeFromRunId` and the same `scriptPath`. Agents whose prompt did not change return from cache.
