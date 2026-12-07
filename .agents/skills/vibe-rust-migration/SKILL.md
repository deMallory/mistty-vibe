---
name: vibe-rust-migration
description: Moves Python runtime decisions into harness/core one slice per PR; use it to plan, port or review a slice.
metadata:
  display-name: Vibe Rust Migration
  short-description: Move Python runtime decisions into the Rust core
  default-prompt: Use $vibe-rust-migration to move one Python runtime decision into harness/core.
---

# Vibe Rust Migration

The unified runtime still makes decisions that belong in the Rust core. This method moves them one slice per PR, recursively, until Python keeps only I/O. Rule ids come from `.agents/skills/vibe-rust-core/SKILL.md`. `references/python-to-rust.md` maps idioms and owns the boundary. `references/checklist.md` gates each PR. `workflow.js` (rust-migrate) runs Map, Slice and Refute.

Paths: `core/` means `harness/core/src/core/`. `vibe/_*.py` and `protocol.py` sit under `harness/runtimes/python/python/mistralai_vibe_local_harness/`. Other paths start at the repo root. dm-claude skills load as `dm-claude:<name>` through the Skill tool; repo skills sit in `.agents/skills/`.

Ground truth the method stands on:
- The reducer is pure: `advance_in_place` (`core.rs:297`) gets time and seed in `DeterminismContext` (`core/step_protocol/determinism.rs:3-7`).
- Python sends one `HarnessCommand` per `apply` (`core/step_protocol.rs:141`). It gets `Accepted` or `Rejected` back (`mod.rs:73-76`).
- The pyo3 core and the Python runtime ship in one wheel (`pyproject.toml:154-158`), so live JSON never skews. Persisted forms do: checkpoints (`core/checkpoint.rs:41-49`), journal digests (`vibe/_storage.py:3213-3260`), durable action requests (`vibe/_runtime.py:3952`).

## The no-builds boundary

MTY-200 decision 5 (2026-10-11): the migration allows no builds and no test runs. No `cargo build`, `cargo test` or `cargo clippy`, no maturin, no `uv sync`, no pytest. `uv run --no-sync` only, and only for a command that builds nothing and tests nothing. The hazard the rule guards against, a full-suite run deleting the staged native harness (MTY-524), holds until the whole migration closes; MTY-208 is one workstream of its ten children, and the boundary does not end with it.

Decision 2026-10-19: the per-PR gate run is lifted globally. No PR in any workstream runs a gate or records its result; the per-batch gate lines of MTY-202 batches 1 to 3 were the last. A PR names each gate it defers and the result it expects when the gates run, and the migration tracker records the gate as deferred until the close.

The gates are the commands that compile or test: `cargo test`, `cargo clippy` (it compiles), `pytest`, and the perf measurements. Every `Done when` below and every command item in `references/checklist.md` that names one of them names a gate, not a step: the slice writes the code and the tests and commits them, and the gates run once, all together, when the migration closes. Static checks still run per slice (grep, matching rows against rows, reading code, `ruff`, `pyright`, `cargo fmt --check`) because they build nothing and test nothing.

The S10 pilot is the exception (MTY-578, settled 2026-10-12): the rule does not bind the pilot's tasks. Each task runs its own targeted tests, one at a time, never the full suite; a slice executed as a pilot task runs its targeted tests and ticks its command gates with their real result.

## The sans-IO contract

Every slice fills this template. The shape follows [sans-IO at Firezone](https://www.firezone.dev/blog/sans-io): inputs and time go in, work to do comes out (SM-10).

| Part | What it holds | Where in the core |
|---|---|---|
| State | What the decision remembers between commands. One owned enum per lifecycle. | `HarnessState`, or a feature state like `core/features/notifications.rs:28`. SM-01, SM-02, OW-04, AP-01 |
| Input | What Python observed: a command, an Action result keyed by `action_id`, the `DeterminismContext`. | `core/step_protocol.rs:141`, checked by `core/router.rs:22`. TY-03, SM-09 |
| Action | The I/O the core asks for. Python runs it and returns the raw result as a command. | `Action` (`core/step_protocol/action.rs:91`), sent in `next` (`mod.rs:56-69`). TY-10, SM-08 |
| Effect | What Python records or shows without deciding: observations and the turn status. | `Observation` (`core/step_protocol/observation.rs:150`), `Turn` (`mod.rs:314`). SM-06, SM-07 |

Each contract also states three lines. **Python keeps**: the I/O only, each one named as an Action. **Errors**: each failure mapped to a row of the error table in `references/python-to-rust.md`. **Restore**: whether the state survives a restore, and in which checkpoint version (BD-03). Python reaches a decision only through the step protocol: a command in, Actions and Observations out, in apply order. A direct synchronous call into the core, from a thread or under a shared lock, needs a reason the protocol cannot meet, written in the contract and listed in To check. The code calls the action list `effects` (`observation.rs:105`); new code says Action (SM-08). A sketch of the shape, not the MTY-202 design:
```rust
/// One pending call's gate (SM-01): a variant per phase, its data inside.
pub(super) enum GateSlot {
    Open,
    AwaitingHuman { approval: ActionId },
}

/// Pure verdict over facts Python gathered (TY-07). No I/O, no clock.
pub(super) fn decide(mode: ApprovalMode, bypass_approval: bool) -> GateVerdict {
    match mode {
        ApprovalMode::Deny => GateVerdict::Deny,
        ApprovalMode::Ask if bypass_approval => GateVerdict::Run,
        ApprovalMode::Ask => GateVerdict::AskHuman,
        ApprovalMode::Classify => GateVerdict::Classify,
        ApprovalMode::Allow => GateVerdict::Run,
    }
}
```

How `_drive` feeds results back (`vibe/_runtime.py:1535`):
1. `_start_transition_actions` (`:1597`) starts one task per pending action not yet in flight. Each records durable intent before it runs (`:1784`).
2. `_drive` awaits the first finished task. It drops a result whose id is no longer pending (`:1564-1569`).
3. It applies the result as the next command (`:1576`). `_apply` stamps `input_id`, time and seed (`:3155-3162`).
4. It cancels tasks whose ids left the pending set (`:1587-1592`). The core decides cancellation; Python only cancels.

So a decision that needs I/O midway is two commands: emit an Action, then decide again on its result. Python memory between two actions is lost on resume (ADR 0023, Agent Guidance on `ask`). Example: the pre_tool hook approval sat in a Python set between the hook Action and the gate. MTY-237 moved it into the call's gate state: the hook result reports `user_approved`, and the gate Action carries it.

## Map
What: for the move's Python files, list each decision with name, `path:line-range`, inputs, outputs, effects and Python lines. Add callers, today's tests, the Rust that exists, what stays in Python, and to-check entries. Note `git rev-parse --short HEAD`. A decision is a branch that chooses: allow, order, merge, cancel, retry, transition. A line that only performs I/O stays. Python state a decision reads or writes (sets, dicts, flags) moves with it: list it on the row.
Skill: `dm-claude:scout-pattern` on the Python files; `vibe-python-style` to read pydantic `extra` and unions right.
Done when: every `if`, `match` and `except` in the ranges is a row or a `stays` entry. Every range was opened at the noted commit. Each Rust lead is confirmed or marked absent.

## Characterize
What: pin today's Python behavior before any Rust exists.
- A decision table: one row per branch, `case _` included, named by behavior. The rows drive the Python function now and become `#[case::name]` rows in Port (QA-05).
- A seam test through a surface that survives Delete: the runtime or session API in `tests/app_server/`, or `tests/app_server/backend_contract/` when a user sees the result.
Skill: `dm-claude:refactor-loop`, its characterization phase only.
Done when: the tests are written against the unchanged parent commit. Their run, and the one-branch inversion that fails a row, are gates: they run at migration close, and the PR says so. No seam test imports a name Delete removes.

## Contract
What: fill the template for the decision. Run the deletion test: delete the Python decision on paper; what Python still needs is the Action list. Reuse an existing command or Action variant before adding one.
Skill: `dm-claude:improve-codebase-architecture`. One adapter is a hypothetical seam, so add no trait (extends ADR 0016 by analogy).
Done when: State, Input, Action and Effect name Rust types, one line each. Python keeps only I/O. Each failure has an error row. Restore is answered.

## Slice
What: cut the move until every slice meets the split criterion. Prep slices come first: lifting a `cfg(test)` gate, a checkpoint version, newtypes. A `measureFirst` move starts with a benchmark slice, and every later slice depends on it. A result under the threshold agreed there cancels the rest.
Split criterion. A slice is tooBig when any of these holds:
1. It moves more than one decision. One decision is one Map row, or adjacent rows one decision table covers.
2. Its Python decision lines exceed 80, summed over its `deletes` ranges.
3. It adds more than 2 wire variants in total: command, Action, Observation or rejection code. A variant of an enum nested in their payload, such as an input, verdict or reason enum, counts too.
4. Its characterization needs more than 12 table rows or more than 3 Step Protocol scenarios.
5. It moves a decision and adds a checkpoint version. A new version is its own prep slice.
6. It cannot merge alone with both backends green.

Size: S is at most 30 Python lines and no new variant. M is at most 60 lines, or one or two variants. L is at most 80 lines, or adds persisted state.

A slice wires what it ports: Port, Wire, Compare and Delete land in one PR. Rust with no production caller stays under `#[cfg(test)]`, as `permissions` does (`core/features.rs:6-7`). The slice that first calls it lifts the gate.
Skill: `dm-claude:to-issues`; rust-migrate writes the Linear TOML.
Done when: each slice fills key, title, decision, contract, characterize, steps, deletes, rules, size, pythonLines, dependsOn and tooBig. Titles are imperative, 60 characters at most. Rules name at most 5 ids. tooBig is false. dependsOn has no cycle and respects the Linear blockers.

## Refute
What: a skeptic tries to break each slice before code exists. upheld is false only when the slice is wrong:
- a decision in the mapped files that no slice moves;
- Rust that performs I/O, reads a clock or calls out (SM-10), or adds `unsafe` (BD-05); Python that still branches on a decided value;
- a slice that cannot merge alone, leaves a backend broken, or has a missing or circular dependency;
- a test that pins less than it claims, or a `path:line` that does not exist;
- new persisted state without a checkpoint plan, or a reshaped Action or Observation without an old-journal plan;
- a semantic hook change on one backend only (ADR 0023);
- a broken split criterion.
Done when: each slice is upheld, or repaired once and flagged for human review. rust-migrate runs no second refute.

## Port
What: Rust test first, then code.
1. The decision table as rstest rows with the characterization names. Red (observed at migration close).
2. A pure decision fn in the move's module returning a typed verdict (TY-07).
3. Reducer wiring through `core/router.rs:17` into `core/turn.rs:93`, or a feature fn returning `Outcome` (`observation.rs:25`, SM-06).
4. A scenario in `harness/core/src/tests/acceptance_scenarios/` that sends and reads JSON (QA-04).
5. Persisted state: a checkpoint field and a restore test in `core/checkpoint/tests/` (BD-03).
Skill: `dm-claude:tdd`; rule ids from `vibe-rust-core`.
Done when: the rstest rows are written and `cargo test --manifest-path harness/core/Cargo.toml` is named as the slice's gate, to run at migration close. Rust rows match the characterization rows one for one.

## Wire
What: make Python run the Rust decision.
1. Mirror each new wire type in `protocol.py`. It forbids extra fields (`protocol.py:82`), so both sides change in one PR.
2. Replace the Python decision with the command or Action round trip. Delete the Python state it read.
3. A new Action kind gets an arm in `LocalActions.execute` (`vibe/_local_actions.py:569`), `_action_kind`, `_recovery_mode` and `_failed_action_event` (`vibe/_runtime.py:3887`, `:3906`, `:3931`). The PR states the recovery mode.
4. Map each new rejection code to the exception callers expect, in `_apply` before `vibe/_runtime.py:3179`. App-server error codes stay unchanged (ADR 0011).
Skill: `dm-claude:scout-pattern` on the Filesystem action, the smallest end to end: `action.rs:130`, `mod.rs:188-195`, `protocol.py:866`, `vibe/_local_actions.py:630-642`.
Done when: the seam tests are written on the Rust decision; their run is a gate, at migration close. The Python decision function has no caller.

## Compare
What: prove parity before Delete, in the same PR.
- Rust rows and characterization rows agree name for name and value for value.
- `uv run pytest tests/app_server/backend_contract` with and without `--experimental-harness` is a gate (`tests/conftest.py:65`); it runs at migration close.
- Each new wire type has one JSON literal, asserted by a Rust test and parsed by a Python test.
- If persisted state or a wire shape changed, a store saved before the PR restores and verifies (a gate, run at migration close; BD-03, BD-04).
- A perf slice reports before and after numbers from its benchmark slice (a gate, run at migration close) and claims nothing more.
Skill: `references/checklist.md`; `dm-claude:engineering-standard`, implementation half only.
Done when: the PR lists each gate it defers and the result expected when the gates run at migration close.

## Delete
What: remove the slice's `deletes` ranges, the Python decision-table test and the Python state the decision used.
Skill: `dm-claude:refactor-loop`, its edit-test loop.
Done when: grep finds no caller of the deleted names. `uv run --no-sync ruff check`, `uv run --no-sync ruff format` and `uv run --no-sync pyright` are clean. The seam tests are a gate; they run at migration close.

## Both backends
While MTY-185 is open, the legacy `AgentLoop` backend lives beside the unified one. The invocation picks one Host (ADR 0011). The Rust core serves only the unified backend.
- A pure relocation changes the unified side only. Legacy keeps its code under `vibe/core/`.
- A semantic change lands on both backends in one PR. A hook change lands twice (ADR 0023): unified in the core plus `_hook_config.py`, `_foreign_hooks.py`, `_local_actions.py`; legacy in `vibe/core/hooks/` and `vibe/core/agent_loop_hooks.py`.
- A hook relocation puts its seam tests in `tests/app_server/backend_contract/`, so both backends stay pinned.
- The backend contract suite run twice is the parity gate. No slice adds logic to `vibe/cli-rust` (`AGENTS.md`, where new code goes).

## Run rust-migrate
On a move:
```
Workflow({ scriptPath: "<repo>/.agents/skills/vibe-rust-migration/workflow.js", args: {
  date: "YYYY-MM-DD", repoRoot: "<repo>", workDir: "<scratch dir>", maxDepth: 1,
  moves: [{ id: "MTY-202", title: "Decide tool permissions in the Rust core",
    python: ["vibe/_local_actions.py:1060-1142"], rust: ["harness/core/src/core/features/permissions/"],
    keep: "showing the approval prompt and calling the smart-approve classifier" }] } })
```

It writes `docs/research/rust-migration-plan.md` and `<workDir>/slices.toml`. A slice still tooBig after `maxDepth` cuts is logged (`workflow.js:100-102`).

On one slice, pass the slice as the move: its key as `id` (`MTY-202/B`), its `deletes` as `python`, its contract and characterization as `hints`. That is the recursion. It ends when every slice is tooBig false and upheld. File the TOML only after the plan is approved (`workflow.js:254`).
