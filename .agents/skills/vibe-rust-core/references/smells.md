# Smells, anti-patterns, lints and style for harness/core

Scope: the sans-IO core in `harness/core` and its pyo3 binding. Paths are under `harness/core/src`.
Site counts are not asserted here. A lint run settles them (see To-check and `lints.md`).

---

## TY-02 No parameters on pyclass types (MUST)
Smell: a `#[pyclass]` type with a lifetime or generic parameter.
Detect: `grep -A1 '#\[pyclass' python_binding.rs` and look for `<` on the struct line.
Fix: pass owned data or a handle.
```rust
// before
#[pyclass] struct View<'a> { state: &'a HarnessState }
// after
#[pyclass] struct View { handle: SessionHandle }
```
Today: absent. The only pyclass is `python_binding.rs:12` (`PyHarnessSession`) and it holds `Arc<HarnessEngine>` at `:14`. This rule is a guard.
Sources: [PyO3 class guide](https://pyo3.rs/main/class.html) says pyclass types have no lifetime parameters and no generic parameters.

## TY-04 No type alias for id kinds (SHOULD)
Smell: `type FooId = String` used to tell ids apart.
Detect: `grep -rnE '^(pub(\(crate\))? )?type [A-Za-z]+Id =' .`
Fix: a tuple struct with derives.
```rust
// before
type ActionId = String;
// after
#[derive(Clone, Debug, PartialEq, Eq, Hash)]
pub(crate) struct ActionId(String);
```
Today: no alias exists. `core/action_id.rs:5` (`completion`) and its sibling helpers return `String`. Do not fix with an alias.
Sources: [Effective Rust, newtype](https://effective-rust.com/newtype.html) calls aliases "effectively just documentation". [Rust patterns, newtype](https://rust-unofficial.github.io/patterns/patterns/behavioural/newtype.html).

## TY-06 Closed set held as String (SHOULD)
Smell: `ProtocolError.code` is a `String` built from literals.
Detect: `grep -rn 'code: "' .` (14 hits at HEAD).
Fix: an enum with a catch-all variant, so a new runtime code never fails a parse.
```rust
// before
ProtocolError { code: "tool_failed".to_string(), .. }
// after
#[derive(Deserialize, Serialize)]
enum ErrorCode { ToolFailed, #[serde(other)] Unknown }
ProtocolError { code: ErrorCode::ToolFailed, .. }
```
Today: field at `core/wire/tool.rs:21`. Literals at `core/router.rs:207`, `core/turn.rs:1240`, `core/tools/result.rs:24`, `core/features/large_output.rs:644`, `:662`, `:685`, `core/features/compaction/execution.rs:234`.
Conflict: `vibe-rust-style` wants unknown wire items in an `Unknown` variant. This rule follows it. Changing the wire type may need an ADR.
Sources: [Effective Rust, use the type system](https://effective-rust.com/use-types.html). [corrode, pitfalls of safe Rust](https://corrode.dev/blog/pitfalls-of-safe-rust/).

## TY-08 Validate, then re-match with unreachable (SHOULD)
Smell: one step checks, the next step matches again and panics on the other arm.
Detect: `grep -rn 'unreachable!' .` then read the lines above each hit for "validated" or "matched".
Fix: return the typed value from the check.
```rust
// before
validate(point)?;
match point { A => .., B => .., _ => unreachable!("validated") }
// after
match validated(point)? { Valid::A(a) => .., Valid::B(b) => .. }
```
Today: `core/turn/lifecycle_hooks.rs:341` (`_ => unreachable!("hook point was validated above")`). `core/step_protocol/action.rs:158` and `:164` use `expect("matched ...")` after a prior match.
Sources: [corrode, pitfalls](https://corrode.dev/blog/pitfalls-of-safe-rust/). [Effective Rust, use types](https://effective-rust.com/use-types.html) says make invalid states inexpressible.

## TY-09 A second match mirrors an enum (SHOULD)
Smell: a string set or second match kept in step with an enum by hand.
Detect: review cue: `HashSet<&'static str>` beside a `match` on the same enum.
Fix: one `kind()` method on the enum, used for duplicates.
```rust
// before
let kind = match &c { Settings { .. } => "settings", .. };
// after
let kind = c.kind(); // returns ChangeKind, Hash + Eq
```
Today: `core/step_protocol.rs:344-350` builds kind strings over `HarnessConfigurationChange` (defined `:131`). It also returns `Result<_, String>` instead of `CoreError`.
Sources: [corrode, defensive programming](https://corrode.dev/blog/defensive-programming/) on enumerating variants so the compiler flags changes. [Effective Rust, use types](https://effective-rust.com/use-types.html).

## TY-11 PartialEq that ignores data (SHOULD)
Smell: `fn eq(&self, _other: &Self) -> bool { true }` with no destructuring.
Detect: `grep -rn 'fn eq(&self, _other' .`
Fix: destructure both sides so a new field forces a decision.
```rust
// before
fn eq(&self, _other: &Self) -> bool { true }
// after
fn eq(&self, other: &Self) -> bool {
    let Self { revision: _ } = self;
    let Self { revision: _ } = other;
    true
}
```
Today: `core/state.rs:68`, `ToolCatalogLedger`. The semantic is documented at `:66-67`; the body does not destructure.
Sources: [corrode, defensive programming](https://corrode.dev/blog/defensive-programming/): destructuring in trait impls means a new field stops the build.

## SM-01 Parallel nullable fields for one state (MUST)
Smell: several `Option` fields that are set and cleared together.
Detect: review cue: three or more `Option` fields reset in one block, or comments saying which are valid together.
Fix: one enum, one variant per state.
```rust
// before
reserved_task: Option<Task>, reserved_id: Option<Id>, started_at: Option<Instant>
// after
enum Turn { Idle, Reserved { task: Task, id: Id }, Running { id: Id, started_at: Instant } }
```
Today: the Python source resets `_reserved_turn_task`, `_reserved_turn_id` and `_reserved_turn_started_at` together at `harness/runtimes/python/python/mistralai_vibe_local_harness/vibe/_session.py:1311-1313`. Port target: `TurnState` at `core/state.rs:494` (MTY-205). Do not add parallel options beside it.
Sources: [Effective Rust, use types](https://effective-rust.com/use-types.html): "make invalid states inexpressible".

## SM-04 Dispatch arm order and wildcards (SHOULD)
Smell: a guard arm moved after its fallback, or a bare `_` on a state or event enum.
Detect: `cargo clippy -- -W clippy::wildcard_enum_match_arm`; review cue: guard arm below its fallback.
Fix: keep each event as guard arm, then explicit `invalid_state` arm, listing variants.
```rust
// before
TurnEvent::Ctx { .. } => Err(invalid_state(s)),
TurnEvent::Ctx { c } if idle(s) => ok(c),   // unreachable
// after
TurnEvent::Ctx { c } if idle(s) => ok(c),
TurnEvent::Ctx { .. } => Err(invalid_state(s)),
```
Today: `core/turn.rs:113` is `TurnEvent::UserMessage { .. } => Err(invalid_state(state))`, and the guard arm for `ContextMessage` follows at `:115`.
Conflict: the [Rust book](https://doc.rust-lang.org/book/ch18-03-oo-design-patterns.html) says repeated enum matches get repetitive. Here guards keep legality in one reviewable place, so we keep the enum.
Sources: [corrode, defensive programming](https://corrode.dev/blog/defensive-programming/) on wildcard matches.

## SM-08 Two names for one id (SHOULD)
Smell: `effect_id` in code, `action_id` on the wire.
Detect: `grep -n 'rename = "action_id"' core/step_protocol/action.rs`
Fix: name new variants `action_id`, or document the alias at the first use.
```rust
// before
#[serde(rename = "action_id")] effect_id: String,
// after
action_id: String,
```
Today: `core/step_protocol/action.rs:94-95`, `:106`, `:115`. `Transition.effects` is built from actions at `core.rs:313`.
Sources: [Effective Rust, use types](https://effective-rust.com/use-types.html) on encoding the domain in names and types.

## SM-09 Transport-only commands in the reducer (SHOULD)
Smell: a `HarnessCommand` variant whose reducer arm is `unreachable` or an invariant error.
Detect: `grep -n 'must be handled by HarnessSession' core/router.rs`
Fix: handle it in `HarnessSession` and keep it out of the reducer enum.
```rust
// before
Cmd::Resync { .. } => Err(CoreError::invariant("must be handled by HarnessSession")),
// after
// Resync is a session method; the reducer enum has no such variant.
```
Today: `core/router.rs:54`. Also handled in `core/session.rs:93` and in `core/step_protocol.rs:159`, `:216`, `:234`.
Sources: [Effective Rust, use types](https://effective-rust.com/use-types.html).

## ER-02 Core bug folded into a client error (SHOULD)
Smell: `CoreError::Invariant` rendered as `invalid_command`.
Detect: review cue: one match arm grouping `Invariant` with `InvalidCommand`.
Fix: a separate rejection code for Core bugs.
```rust
// before
InvalidCommand { detail } | Invariant { detail } => invalid_command(detail),
// after
InvalidCommand { detail } => invalid_command(detail),
Invariant { detail } => core_bug(detail),
```
Today: `core/session.rs:197-199`. `core/session.rs:116` re-wraps `turn_view` failures as `invalid_command(error.detail())`, losing the variant. The doc at `core/error.rs:17` says `Invariant` is a Core bug, not a client error.
Conflict: this changes the wire. The text at `core/error.rs:20-21` documents today's rendering. Needs an ADR.
Sources: [Effective Rust, errors](https://effective-rust.com/errors.html): keep error distinctions in the type system. [API guidelines, dependability](https://rust-lang.github.io/api-guidelines/dependability.html).

## ER-05 expect after a proving check (SHOULD)
Smell: a check, then `expect` or `unwrap` on the value it proved.
Detect: `cargo clippy -- -W clippy::expect_used -W clippy::unwrap_used`; `grep -rn 'expect("' .`
Fix: let-else, if-let or a slice pattern.
```rust
// before
if v.len() != 1 { return Err(e); }
Ok(v.pop().expect("checked"))
// after
let [only] = v.as_slice() else { return Err(e) };
Ok(only.clone())
```
Today: `core/turn.rs:455` (`actions.pop().expect(...)` after the length check at `:446`). `core/tools/result.rs:37` (`structured_content.expect("guarded structured content")` inside a guard on `is_some()`).
Conflict: `vibe-rust-style` allows `expect` right after the same function proves the invariant. These sites comply; this rule is stricter where a let-else exists.
Sources: [corrode, pitfalls](https://corrode.dev/blog/pitfalls-of-safe-rust/): handle `Option` with pattern matching.

## ER-06 Wildcard arm ending in unreachable (SHOULD)
Smell: `_ => unreachable!()` on our own enum.
Detect: `grep -rn '_ => unreachable\|_ => panic' .` (2 hits); `cargo clippy -- -W clippy::wildcard_enum_match_arm`.
Fix: list the variants, or let-else with `debug_assert!` and a typed `Invariant` return.
```rust
// before
let call = match &s { A { call, .. } | B { call, .. } => call, _ => unreachable!() };
// after
let (A { call, .. } | B { call, .. }) = &s else {
    return Err(CoreError::invariant("expected a direct state"));
};
```
Today: `core/tools/execution/batch.rs:673`. Bare `unreachable!()` also at `batch.rs:359`, `:451-453` (variants listed), `:488`, `:576`, `:616`, `:830`, `:835`.
Conflict: `vibe-rust-style` degrades with `debug_assert!(false)`. This rule is the same plus a typed return the caller sees.
Sources: [corrode, defensive programming](https://corrode.dev/blog/defensive-programming/): list variants so new ones are flagged by the compiler.

## ER-07 Drop stays infallible (MUST)
Smell: `unwrap`, `expect` or a lock inside `impl Drop`.
Detect: `grep -rn 'impl Drop' -A8 .`
Fix: a fallible `close()` method; `Drop` calls it and ignores the result.
```rust
// before
fn drop(&mut self) { self.engine.close(h).unwrap(); }
// after
fn drop(&mut self) { let _ = self.engine.close(h); }
```
Today: absent. `python_binding.rs:117-123` already ignores the result. A second `Drop` is at `node_binding.rs:134`. This rule guards both.
Sources: [API guidelines, dependability](https://rust-lang.github.io/api-guidelines/dependability.html): a failing destructor aborts while panicking; use a separate `close`. [Rust patterns, finally via destructors](https://rust-unofficial.github.io/patterns/idioms/dtor-finally.html): destructors cannot be relied on for essential finalization. Use an explicit `Abort` command for per-turn cleanup.

## ER-08 Unchecked length and counter conversions (SHOULD)
Smell: `try_from(...).expect(...)`, or `as` casts and plain `+` on counters.
Detect: `cargo clippy -- -W clippy::cast_possible_truncation -W clippy::arithmetic_side_effects`
Fix: return a typed error.
```rust
// before
let n = u64::try_from(v.len()).expect("fits");
// after
let n = u64::try_from(v.len()).map_err(|_| CoreError::invariant("length exceeds u64"))?;
```
Today: `core/action_id.rs:44` (`append_part`, `expect("action identity part length fits in u64")`). `append_part` returns `()`, so the fix changes its signature.
To-check: whether the MTY-203 and MTY-209 counters overflow in practice. Settle by reading the Python counters when those moves start.
Sources: [corrode, pitfalls](https://corrode.dev/blog/pitfalls-of-safe-rust/): use checked arithmetic instead of silent wrap.

## AP-01 Keep state fields private (SHOULD)
Smell: `pub` fields on state or transition structs.
Detect: `grep -nE '^\s+pub [a-z_]+:' core/state.rs core/step_protocol.rs`
Fix: private or `pub(super)` fields, methods that hold the invariant.
```rust
// before
pub last_finished_turn_id: Option<String>,
// after
last_finished_turn_id: Option<String>, // read via fn last_finished_turn_id(&self)
```
Today: `core/state.rs:55` (`pub last_finished_turn_id`) and `:56` (`pub notifications`). `pub(crate)` at `:57` (`tool_catalog`). Do not widen further.
Sources: [API guidelines, future proofing](https://rust-lang.github.io/api-guidelines/future-proofing.html) (C-STRUCT-PRIVATE): public fields pin the representation and block validation.

## QA-01 Never deny(warnings) in the crate (SHOULD)
Smell: `#![deny(warnings)]` at the crate root.
Detect: `grep -rn 'deny(warnings)' .`
Fix: keep the gate in CI flags; deny named lints in code if needed.
```rust
// before
#![deny(warnings)]
// after
#![deny(unconditional_recursion)]   // CI: RUSTFLAGS="-D warnings"
```
Today: absent. `lib.rs:1-9` has only `recursion_limit` and a `cfg_attr` `allow(dead_code)`.
Sources: [Rust patterns, deny(warnings)](https://rust-unofficial.github.io/patterns/anti_patterns/deny-warnings.html): new compiler lints break the build. [Clippy usage](https://doc.rust-lang.org/clippy/usage.html) shows `-D warnings` and the `[build] warnings = "deny"` option.

## QA-02 Every allow carries a reason (SHOULD)
Smell: `#[allow(...)]` with no comment, on a wide item.
Detect: `grep -rn '#\[allow(' .`; `cargo clippy -- -W clippy::allow_attributes -W clippy::allow_attributes_without_reason`
Fix: `#[expect(lint, reason = "...")]` on the smallest item. The `expect` level warns once the lint stops firing.
```rust
// before
#[allow(clippy::large_enum_variant)]
// after
#[expect(clippy::large_enum_variant, reason = "boxing adds an allocation per action")]
```
Today, 13 lint allows at HEAD (17 with the `unused_imports` and `dead_code` allows of QA-03 and `lib.rs:9`): `large_enum_variant` at `core/tools/execution.rs:15`, `core/checkpoint/v1/tool.rs:66`, `core/checkpoint/v1/program.rs:100`, `:194`, `core/checkpoint/v1/turn.rs:415`, `core/step_protocol/action.rs:88`, `core/hooks.rs:68`, `:104`, `core/features/programmatic_tool_calling/state.rs:23`, `:99`. `enum_variant_names` at `core/state.rs:528`, `core/checkpoint/v1/turn.rs:221`. `too_many_arguments` at `core/features/tool_discovery/format.rs:185`.
To-check: whether boxing each large variant is worth it. Settle by measuring enum sizes with `std::mem::size_of`.
Sources: [Clippy usage](https://doc.rust-lang.org/clippy/usage.html). [Effective Rust, Clippy](https://effective-rust.com/clippy.html): fix or explicitly disable each warning. [Clippy configuration](https://doc.rust-lang.org/clippy/configuration.html). [rustc, lint levels](https://doc.rust-lang.org/rustc/lints/levels.html): the `expect` level and the `reason` parameter.

## QA-03 No module-wide unused_imports (SHOULD)
Smell: `allow(unused_imports)` over a module or a block of re-exports.
Detect: `grep -rn 'allow(unused_imports)' .`
Fix: import what each test file uses, or gate the re-export with `cfg(test)`.
```rust
// before
#![allow(unused_imports)]
// after
// import only what the file uses; keep the allow on one re-export line
```
Today: `core/testing.rs:10` (module-wide), `core.rs:32` (one `decode_checkpoint` line) and `core.rs:48` (a test-only `use testing::{..}` block). The prelude style in `testing.rs` is deliberate; the module-wide allow is the departure.
Sources: [Clippy usage](https://doc.rust-lang.org/clippy/usage.html). [Effective Rust, Clippy](https://effective-rust.com/clippy.html): keep the code warning-free so new warnings show.

---

## Dropped
- OW-06, AP-03, AP-04, ER-09, SM-05, QA-07 were dropped while writing: their cited pages did not state the rule. Example: `track_caller` is not in the Rust book test chapter. The ids are retired.

## To-check
- Is a queue or receipt store unbounded after the move? Read `_manager.py:341-379` and the Python queue `max_items`. Settle by finding a capacity or a missing one.
- Do production `.clone()` calls cost anything on a hot path? Settle with a benchmark in `benchmark.rs`, not by count.
- Do `wildcard_enum_match_arm` and `expect_used` fire only on real sites? Settle by running clippy once and reading hits.
