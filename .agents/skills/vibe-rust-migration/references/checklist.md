# Per-slice PR checklist

Copy this list into the PR description. Tick an item only with evidence: a command with its result, or a `path:line`. Mark an item that does not apply `n/a` and give one reason. Paths follow `../SKILL.md`. Rule ids are defined in `.agents/skills/vibe-rust-core/SKILL.md`.

Under the no-builds boundary (`../SKILL.md`), an item that names a command that compiles or tests is a gate: the PR writes the command and its expected result, and the item is ticked when the gates run at migration close. Static items (grep, `path:line`, reading code, `ruff`, `pyright`, `cargo fmt --check`) are ticked per PR as usual. A slice executed as an S10 pilot task ticks its command gates with their real result.

## Scope
- [ ] The slice moves one decision: one Map row, or one decision table (ADR 0001).
- [ ] The PR states its Python decision lines summed over `deletes`: 80 or less (ADR 0001).
- [ ] The diff changes nothing under `vibe/cli-rust` (`AGENTS.md`, where new code goes).
- [ ] `git diff main harness/core/src/core | grep -E '^\+.*(std::(fs|net|process|thread)|SystemTime|Instant::|rand::)'` prints nothing: time and seed come from `core/step_protocol/determinism.rs:3-7` (SM-10).
- [ ] No new trait has a single implementation (extends ADR 0016 by analogy).

## Characterize
- [ ] The decision-table and seam tests come first in the PR; their run on the parent commit is a gate, ticked at migration close (QA-05).
- [ ] Every branch in `deletes` has a row, each `case _` and `except` included (QA-05).
- [ ] The PR names one Python branch to invert and the row it should fail; run and record it with the `mutation-check` skill (`.agents/skills/mutation-check/SKILL.md`); the inversion is a gate, ticked at migration close (QA-05).
- [ ] No seam test imports a name the slice deletes; each goes through the backend port (ADR 0011).

## Types
- [ ] The PR names one Rust type each for State, Input, Action and Effect (the contract table in `../SKILL.md`).
- [ ] Matches on our own enums name every variant, with no `_` arm (TY-01).
- [ ] New ids are newtypes with a private field and one constructor, never bare `String` (TY-03, TY-05, AP-05).
- [ ] A Python `None` that carried a decision is now a named variant (TY-07).
- [ ] New error codes are enum variants, not string literals (TY-06).
- [ ] New Action variants are built through a constructor that checks their invariant (TY-10).
- [ ] No second match or string set mirrors an enum (TY-09).

## State
- [ ] Moved lifecycle state is one enum, not parallel `Option` or `bool` fields (SM-01, SM-02).
- [ ] Handlers take `&mut HarnessState` and return `Outcome`, folded with `absorb` or `after` (SM-03, SM-06).
- [ ] Each `mem::replace` on `TurnState` is restored on every error path (OW-01).
- [ ] New struct fields are private or `pub(super)` (AP-01).
- [ ] Per-turn state clears on interrupt and abort, with a test, and never in `Drop` (ER-07).
- [ ] `HarnessCommand` gains no transport-only command (SM-09).
- [ ] New code names an action id one way (SM-08).

## Errors
- [ ] Non-test code adds no `unwrap`, `expect`, `unreachable!` or slice indexing (ER-05, ER-06).
- [ ] Moved domain errors are `CoreError` variants or sub-enums, propagated with `?` (ER-04).
- [ ] New length and counter conversions use `checked_*`, `saturating_*` or `try_from` (ER-08).
- [ ] No new invariant failure reaches `invalid_command` (`core/session.rs:197-199`), or ER-02 landed first (ER-02).
- [ ] No `impl Drop` gains an `unwrap`, `expect`, panic or lock; fallible cleanup is an explicit `close()` (ER-07).
- [ ] Every failure in the contract maps to a row of the error table in `python-to-rust.md` (ER-04).

## Boundary
- [ ] `python_binding.rs` gains no pymethod, pyfunction or pyclass (BD-01, QA-08, TY-02). Exception types and error mapping (ER-01, BD-02) are allowed: only new callable surface is banned.
- [ ] Each new wire type has one JSON literal, asserted in a Rust test and parsed in a Python test (BD-01).
- [ ] `protocol.py` mirrors each new wire type in this PR (`protocol.py:82` forbids extra fields).
- [ ] A new Action kind has arms in `LocalActions.execute`, `_action_kind`, `_recovery_mode` and `_failed_action_event`; the PR states its recovery mode (ADR 0011).
- [ ] Each new rejection code maps in `_apply` to the exception callers expect; app-server error codes are unchanged (ADR 0011).
- [ ] New engine calls stay inside `py.detach` (OW-05).
- [ ] `git diff main harness/core/src | grep -E '^\+.*\bunsafe\b'` prints nothing; `unsafe` stays in `code_mode/v8.rs` (BD-05).

## Persistence
- [ ] New persisted state uses a checkpoint version beside V1, added by an earlier prep slice (BD-03).
- [ ] A store saved before this PR restores and verifies in a test (a gate, ticked at migration close; BD-03).
- [ ] Journal digests still match their golden vectors (a gate, ticked at migration close; BD-04).
- [ ] A reshaped Action has a test recovering a durable request in the old shape (`vibe/_runtime.py:3952`, BD-04).

## Both backends
- [ ] `uv run pytest tests/app_server/backend_contract` with and without `--experimental-harness` is named as a gate, ticked at migration close (ADR 0011).
- [ ] A semantic hook change also lands in `vibe/core/hooks/` or `vibe/core/agent_loop_hooks.py` (ADR 0023).
- [ ] The PR flags any behavior one backend has and the other lacks (ADR 0023).
- [ ] An `ask` verdict resolves through the pre_tool hook Action, not Python memory (ADR 0023).
- [ ] No `user_prompt` or `session_start` hook runs in a child session (ADR 0023).

## Quality
- [ ] `cargo fmt --manifest-path harness/core/Cargo.toml --check` passes per PR; `cargo test --manifest-path harness/core/Cargo.toml` is named as a gate, ticked at migration close (QA-01, QA-04).
- [ ] `RUSTFLAGS='-D warnings' cargo clippy --manifest-path harness/core/Cargo.toml --all-targets --features python-binding` is named as a gate, ticked at migration close (QA-01).
- [ ] Each new lint silence is `#[expect(lint, reason = "...")]` on the smallest item (QA-02, [rustc lint levels](https://doc.rust-lang.org/rustc/lints/levels.html)).
- [ ] No module silences `unused_imports` as a whole (QA-03).
- [ ] Private decision fns have inline rstest rows; Step Protocol behavior sits in `harness/core/src/tests/` (QA-04, QA-05).
- [ ] `core.rs` gains no production re-export; Rust with no production caller stays under `#[cfg(test)]` (AP-02).

## Delete
- [ ] The `deletes` ranges, their Python decision-table test and the state they used are gone (Delete in `../SKILL.md`).
- [ ] `grep -rn`, `uv run --no-sync pyright` and `uv run --no-sync ruff check` find no reference to a deleted name (Delete in `../SKILL.md`).
- [ ] Python no longer branches on any value the core now decides (Wire in `../SKILL.md`).
- [ ] A perf slice reports before and after numbers from its benchmark slice (a gate, ticked at migration close) and claims nothing more (ADR 0001).
