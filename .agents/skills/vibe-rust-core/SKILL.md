---
name: vibe-rust-core
description: Rust standards for the harness/core sans-IO core and its pyo3 binding; use when writing, reviewing or porting Rust there, including the MTY-202 to MTY-209 moves.
metadata:
  display-name: Vibe Rust Core
  short-description: Rust standards for harness/core
  default-prompt: Use $vibe-rust-core to follow the harness/core Rust standards when writing, reviewing or porting Rust.
---

# Vibe Rust Core

## Scope

- Applies to `harness/core` (state machine, step protocol, features) and `harness/core/src/python_binding.rs`.
- The Python runtime under `harness/runtimes/python/python/mistralai_vibe_local_harness/vibe/` is migration source only.
- `vibe/cli-rust` is out of scope. It follows `vibe-rust-style`.
- A rule is here only if a source backs it and our code has a place for it.
- Retired ids, never reused: OW-06, AP-03, AP-04, ER-09, SM-05, QA-07.

## Cite a rule in a review

- Cite by id: "TY-01: `core/turn.rs:918` matches `Message` with `_`."
- Give the id, the `path:line`, and the fix. One finding per comment.
- MUST rules block a merge. SHOULD rules are comments unless the diff adds new code that breaks one.
- Lints that detect a rule, and today's counts: `references/lints.md`.

## MUST rules

### Types

- **TY-01** Match our own enums without a `_` arm when a new variant must be handled. Keep `_` for strings, numbers and foreign types. Sites: `references/patterns.md`, TY-01. ([use-types](https://effective-rust.com/use-types.html), [defensive programming](https://corrode.dev/blog/defensive-programming/), [patterns](https://doc.rust-lang.org/reference/patterns.html))
- **TY-02** No lifetime or type parameter on a `#[pyclass]` type. Pass owned data or a handle like `SessionHandle`. Applies to `harness/core/src/python_binding.rs:12`. ([PyO3 classes](https://pyo3.rs/main/class.html))

### State

- **SM-01** Port Python turn state kept in several nullable fields as one enum, never as parallel `Option` fields beside `TurnState` (`harness/core/src/core/state.rs:494`). Python case to review at the move: `_runtime.py:249` and `_runtime.py:250` (`_post_recovery_capabilities`, `_post_recovery_settings`), set together at 362 and 364, cleared apart at 1071 and 1169. ([use-types](https://effective-rust.com/use-types.html))
- **SM-10** No clock, randomness or I/O under `harness/core/src/core`. Time and seed arrive in `DeterminismContext` (`core/step_protocol/determinism.rs:3-7`); work to do leaves as an Action. Existing exceptions: the V8 watchdog thread (`core/features/programmatic_tool_calling/code_mode/v8.rs:84`) and the `benchmark` feature. New code adds none. ([sans-IO at Firezone](https://www.firezone.dev/blog/sans-io): "every function that needs to know the current time receives an `Instant` parameter instead of calling `Instant::now` itself")

### Errors

- **ER-07** `Drop` never fails: no `unwrap`, `expect`, panic or lock inside `impl Drop`. A fallible `close()` does the work; `Drop` calls it and ignores the result, as `python_binding.rs:117-123` does. Guards `python_binding.rs` and `node_binding.rs:134`. ([API guidelines, dependability](https://rust-lang.github.io/api-guidelines/dependability.html), C-DTOR-FAIL)

### Boundary

- **BD-01** Cross pyo3 with JSON `&str` in and `String` out. Expose no core type, lifetime or enum to Python. Behavior stays on the opaque `HarnessSession` (`harness/core/src/python_binding.rs:12`, `:131`). ([FFI export](https://rust-unofficial.github.io/patterns/patterns/ffi/export.html), [FFI errors](https://rust-unofficial.github.io/patterns/idioms/ffi/errors.html))
- **BD-05** `unsafe` stays in `code_mode/v8.rs`, today at `:57` and `:67`. Each block carries a `// SAFETY:` comment naming the invariant, as `:62-66` does. Ported code adds no `unsafe`. ([patterns, contain unsafety in small modules](https://rust-unofficial.github.io/patterns/patterns/structural/unsafe-mods.html))

### Layout

- **LY-01** A module with children is a named file beside its folder: `foo.rs` plus `foo/`, never `foo/mod.rs`. No `#[path]` attribute. Holds crate-wide under `harness/core/src` since MTY-865; the test root is `src/tests.rs` with `src/tests/`. ([Rust reference, module source filenames](https://doc.rust-lang.org/reference/items/modules.html#module-source-filenames))

## SHOULD rules

SHOULD rules live in `references/patterns.md` (what to do) and `references/smells.md` (what to flag).

- types: TY-03 to TY-11. See `references/patterns.md`, `references/smells.md`.
- state: SM-02 to SM-04, SM-06 to SM-09. See `references/patterns.md`, `references/smells.md`.
- errors: ER-01 to ER-06, ER-08, ER-10. See `references/smells.md`, `references/patterns.md`.
- ownership: OW-01 to OW-05. See `references/patterns.md`, `references/smells.md`.
- api: AP-01, AP-02, AP-05. See `references/patterns.md`.
- boundary: BD-02 to BD-04. See `references/patterns.md`.

MUST rules SM-10 and BD-05 have their examples in `references/patterns.md`, ER-07 in `references/smells.md`.
- quality: QA-01 to QA-06, QA-08. See `references/patterns.md`, `references/smells.md`.
