# Patterns and idioms for the Rust core

Scope: `harness/core` and `harness/core/src/python_binding.rs`. Python under `harness/runtimes/python/python/mistralai_vibe_local_harness/vibe/` is migration source only (MTY-202 to MTY-209). Paths below are relative to `harness/core/src` unless they start with `vibe/`.

## Choosing a state encoding

Three options exist. [Rust book ch18-03](https://doc.rust-lang.org/book/ch18-03-oo-design-patterns.html) shows trait objects and types-as-states. [refactoring.guru state](https://refactoring.guru/design-patterns/state/rust/example) uses one type per state behind a trait.

| Encoding | Fits the step protocol? | Why |
| --- | --- | --- |
| Enum with match transitions | Yes | `TurnState` at `core/state.rs:494` is `Clone, PartialEq` and holds per-state data. |
| Trait-object state | No | `Box<dyn State>` blocks `Clone`, `PartialEq` and checkpoint serde (SM-02). |
| Typestate (consume `self`, return next type) | Only inside one function | The state is a runtime value resumed from checkpoints and driven by external input. |

Use the enum. Match every variant by name (TY-01). Move owned data out with `mem::take` (OW-01). Typestate is fine for a short-lived builder inside one step, never for `HarnessState`.

## TY-01 Exhaustive match on owned enums (MUST)
Use when a new variant must be handled. Wildcards stay for strings, numbers and foreign types.
```rust
let call = match &execution.state {
    ToolExecutionState::DirectAwaitingPreHook { call, .. }
    | ToolExecutionState::DirectAwaitingPostHook { call, .. } => call,
    ToolExecutionState::Queued { .. } => return Err(CoreError::invariant("not a hook state")),
    // ...every other variant named, no `_`
};
```
Applies: `core/tools/execution/batch.rs:673` (`_ => unreachable!()` over `ToolExecutionState`), `core/turn/lifecycle_hooks.rs:341` (`_ => unreachable!` over a `(HookPoint, HookResult)` pair), `core/turn.rs:918` (`_ => Vec::new()` over `Message`, our enum at `core/wire/message.rs:103`: a new variant would drop its content with no compile error). The `Queued` variant above is illustrative; list the real non-hook states.
Sources: [Effective Rust, use types](https://effective-rust.com/use-types.html), [corrode, defensive programming](https://corrode.dev/blog/defensive-programming/)

## TY-03 Distinct id newtypes (SHOULD)
Use for `action_id`, `call_id`, `turn_id`, `compaction_id`. A turn id passed as an action id compiles today.
```rust
#[derive(Clone, Debug, Eq, Hash, PartialEq)]
pub(crate) struct TurnId(String);
pub(crate) struct ActionId(String);
fn finish(turn: &TurnId, action: &ActionId) -> Outcome { /* ... */ }
```
Applies: `compaction_attempt` at `action_id.rs:16`, `hook(subject_action_id: &str)` at `action_id.rs:24`. `Action::hook` takes `effect_id: String` at `core/step_protocol/action.rs:169`.
Sources: [patterns, newtype](https://rust-unofficial.github.io/patterns/patterns/behavioural/newtype.html), [API guidelines, type safety](https://rust-lang.github.io/api-guidelines/type-safety.html), [Effective Rust, newtype](https://effective-rust.com/newtype.html)

## TY-05 Newtype shape (SHOULD)
Private inner field, cheap derives, one constructor. `SessionHandle` is the model.
```rust
#[derive(Clone, Copy, Debug, Eq, Hash, PartialEq)]
pub(crate) struct QueueItemId(u64);
impl QueueItemId {
    pub(crate) fn new(raw: u64) -> Self { Self(raw) }
}
```
Applies: `engine.rs:36`, `SessionHandle(u64)`. Newtypes lose inner trait impls, so derive what you need.
Sources: [Effective Rust, newtype](https://effective-rust.com/newtype.html), [API guidelines, type safety](https://rust-lang.github.io/api-guidelines/type-safety.html)

## TY-07 Option or decision enum for Python None (SHOULD)
Plain absence is `Option`. A `None` that carries a decision becomes a named variant.
```rust
pub(crate) enum Verdict {
    Proceed,
    Block(ToolResult),
}
```
Applies: `_gate_tool_call -> RustEvent | None` (`vibe/_local_actions.py:1060-1062`) returns a failed tool event to block and `None` to run (docstring at `:1065`). That `None` is a decision: port it as `Verdict::Proceed` (MTY-202).
Sources: [Effective Rust, use types](https://effective-rust.com/use-types.html), [API guidelines, type safety](https://rust-lang.github.io/api-guidelines/type-safety.html)

## TY-10 Checked constructors for Action variants (SHOULD)
Keep literals private to the module. Return `Result` when an invariant exists.
```rust
pub(crate) fn hook(effect_id: String, turn_id: &str, ids: Vec<String>, call: HookCall)
    -> Result<Self, CoreError> {
    if ids.is_empty() {
        return Err(CoreError::invariant("cannot emit a hook action without matching bindings"));
    }
    Ok(Self::Hook { effect_id, turn_id: turn_id.to_string(), hook_binding_ids: ids, call })
}
```
Applies: `core/step_protocol/action.rs:169`. MTY-203 queue enqueue (`vibe/_turn_queue.py:80-118`) needs the same for idempotency keys.
Sources: [API guidelines, dependability](https://rust-lang.github.io/api-guidelines/dependability.html), [patterns, constructor](https://rust-unofficial.github.io/patterns/idioms/ctor.html)

## SM-02 Data-carrying enum for turn lifecycle (SHOULD)
Each state keeps its own data. No `Box<dyn State>`, no nullable fields beside a phase.
```rust
pub(crate) enum QueuedTurn {
    Empty,
    Pending { turn_id: String, messages: Vec<StoredMessage> },
}
```
Applies: `core/state.rs:494` (`TurnState` replaced a phase enum plus Options), `core/state.rs:603` (`QueuedTurn`).
Conflict: the Book prefers trait objects for complex machines. Our states must be `Clone`, `PartialEq` and checkpointed with serde, which trait objects block.
Sources: [Effective Rust, use types](https://effective-rust.com/use-types.html), [Firezone, sans-IO](https://www.firezone.dev/blog/sans-io), [Rust book ch18-03](https://doc.rust-lang.org/book/ch18-03-oo-design-patterns.html)

## SM-03 Pass &mut HarnessState as a parameter (SHOULD)
One owner of state. No `Arc<Mutex>`; tests need no wiring.
```rust
pub(crate) fn dispatch(state: &mut HarnessState, event: TurnEvent,
    determinism: DeterminismContext) -> Outcome { /* ... */ }
```
Applies: `core/turn.rs:93`, `core.rs:297` (the reducer owns the borrow).
Sources: [refactoring.guru, command](https://refactoring.guru/design-patterns/command/rust/example), [Firezone, sans-IO](https://www.firezone.dev/blog/sans-io)

## SM-10 No clock, randomness or I/O in the core (MUST)
Every input arrives in a command. Time and seed come from `DeterminismContext`. Work to do leaves as an Action.
```rust
fn expired(deadline_unix_ms: u64, determinism: DeterminismContext) -> bool {
    determinism.time_unix_ms >= deadline_unix_ms // never SystemTime::now()
}
```
Applies: `DeterminismContext` at `core/step_protocol/determinism.rs:3-7`, passed to `advance_in_place` (`core.rs:297`). Existing exceptions: the V8 watchdog thread with its 2 s timeout (`core/features/programmatic_tool_calling/code_mode/v8.rs:19`, `:84`) and `Instant::now` in the `benchmark` feature (`core/features/tool_discovery/benchmark.rs:140`). Ported moves add none. Python worker threads and timers stay in Python (`vibe/_processes/_manager.py:139-153`).
Detect: the grep in `vibe-rust-migration/references/checklist.md`, Scope.
Sources: [Firezone, sans-IO](https://www.firezone.dev/blog/sans-io): "every function that needs to know the current time receives an `Instant` parameter instead of calling `Instant::now` itself".

## SM-06 Return Outcome, fold with absorb or after (SHOULD)
Emission order stays visible. Each function tests without `HarnessState`.
```rust
fn finish_turn(state: &mut HarnessState) -> Outcome {
    let done = complete_output(state);
    done.after(start_queued(state))
}
```
Applies: `absorb` and `after` at `core/step_protocol/observation.rs:75-90`.
Sources: [patterns, fold](https://rust-unofficial.github.io/patterns/patterns/creational/fold.html)

## SM-07 Projector fold as a pure apply returning a delta (SHOULD)
Rebuilt entries are new values, not shared mutation. Provisional advances and rebase stay testable.
```rust
fn apply(entries: &[Entry], transition: &Transition) -> Delta {
    Delta::from_entries(entries.iter().map(|entry| entry.advanced(transition)))
}
```
Applies: existing fold style at `core/step_protocol/observation.rs:75`. Python target `vibe/_projection.py:179-215` and `519-566` (MTY-206).
Sources: [patterns, fold](https://rust-unofficial.github.io/patterns/patterns/creational/fold.html)

## ER-01 Distinct PyErr per CoreError kind (SHOULD)
Python must tell a caller error from an invariant bug.
```rust
create_exception!(vibe_harness, CallerError, PyException);
create_exception!(vibe_harness, InvariantError, PyException);
impl From<CoreError> for PyErr {
    fn from(error: CoreError) -> Self { /* match every variant, no `_` */ }
}
```
Applies: every `.map_err(PyValueError::new_err)` at `python_binding.rs:34`, `:61`, `:77`, `:87`, `:97`, `:106`, `:132-133`; closed session at `:113`. `CoreError` is local to the crate, so the orphan rule allows `impl From<CoreError> for PyErr`; pyo3's exception guide uses the same shape.
Conflict: vibe-rust-style says convert at the pyo3 edge. This only ties exception kind to the `CoreError` variant.
Sources: [pyo3, exceptions](https://pyo3.rs/main/exception.html), [patterns, FFI errors](https://rust-unofficial.github.io/patterns/idioms/ffi/errors.html), [Effective Rust, errors](https://effective-rust.com/errors.html)

## ER-03 impl std::error::Error for CoreError (SHOULD)
Keep the hand-written `Display`. Add `source()` only when a variant wraps a cause.
```rust
impl fmt::Display for CoreError { /* existing */ }
impl std::error::Error for CoreError {}
```
Applies: `core/error.rs:94` has `Display` and no `Error` impl.
Conflict: none. vibe-rust-style also says hand-written `Display`, no `thiserror` for one enum.
Sources: [Effective Rust, errors](https://effective-rust.com/errors.html), [API guidelines, checklist](https://rust-lang.github.io/api-guidelines/checklist.html)

## ER-04 Moved domain errors become CoreError variants (SHOULD)
QueueFull, IdempotencyConflict and subagent outcomes get variants or `From` sub-enums. Use `?`.
```rust
pub(crate) enum CoreError { /* existing variants */ Queue(QueueError) }
impl From<QueueError> for CoreError {
    fn from(error: QueueError) -> Self { Self::Queue(error) } // keep the variant, never a string
}
fn enqueue(state: &mut HarnessState, item: Item) -> Result<(), CoreError> { Ok(queue(state).push(item)?) }
```
Applies: MTY-203 full-queue raise at `vibe/_turn_queue.py:95-96`. `vibe/_subagents/_controller.py:388` opens `_execute` with a try; its except-clauses were not read.
Conflict: no `thiserror` for one enum. Write the `From` impls by hand.
Sources: [Effective Rust, errors](https://effective-rust.com/errors.html)

## ER-10 Compile hook matchers into a Result (SHOULD)
Python matches nothing on an invalid pattern. Keep that, record a diagnostic, test it.
```rust
fn compile(pattern: &str) -> Result<Matcher, MatcherError> { /* ... */ }
let matcher = compile(pattern).unwrap_or_else(|error| {
    diagnostics.push(error.into());
    Matcher::Never
});
```
Applies: the Rust hook matcher does not exist yet. Port site is `core/hooks.rs` or `core/turn/lifecycle_hooks.rs`, not line 341 (an unrelated arm).
Conflict: none with the audit rule against silent defaults; this one logs and tests.
Sources: [API guidelines, dependability](https://rust-lang.github.io/api-guidelines/dependability.html), [API guidelines, checklist](https://rust-lang.github.io/api-guidelines/checklist.html)

## OW-01 mem::take and mem::replace over clone (SHOULD)
Move owned fields out of `&mut` state. Restore on the error path.
```rust
let turn_id = match std::mem::replace(&mut self.turn, TurnState::Idle) {
    TurnState::Active(active) => active.turn_id,
    restored => {
        self.turn = restored; // the error path puts the state back
        return Err(CoreError::invariant("cannot finish a session without an active turn"));
    }
};
```
Applies: `finish_turn` at `core/state.rs:429-439` is the model. Not every clone is a smell: a turn id that feeds `last_finished_turn_id`, `Terminal` and the return value has three owners, so two clones are legitimate.
Sources: [patterns, mem::replace](https://rust-unofficial.github.io/patterns/idioms/mem-replace.html)

## OW-02 Copy struct of references for read-only views (SHOULD)
Build each view in one `HarnessState` method. Zero-copy reads, no field drift.
```rust
#[derive(Clone, Copy)]
pub(super) struct ModelInputSource<'a> {
    context: &'a ModelContext,
    compaction: Option<&'a PendingCompaction>,
}
```
Applies: struct at `core/session/delivery.rs:50`, built at `core/session.rs:98` and `:126`. A third build site means the view wants a `HarnessState` method.
Sources: [Effective Rust, borrows](https://effective-rust.com/borrows.html), [Rust book ch18-03](https://doc.rust-lang.org/book/ch18-03-oo-design-patterns.html)

## OW-03 Iterator adapters, explicit loop for long bodies (SHOULD)
Use `find`, `filter_map`, `collect::<Result<Vec<_>, _>>()`. Keep a loop for multi-step error handling.
```rust
let pending_action_ids: Vec<String> = state.pending_actions().into_iter()
    .map(|action| action.action_id().to_string())
    .collect();
```
Applies: `core/session.rs:120-125`. Port target `vibe/_turn_queue.py:228-240` (remove with `next(generator, None)` then pop).
Sources: [Effective Rust, iterators](https://effective-rust.com/iterators.html)

## OW-04 Tree-shaped owned state (SHOULD)
Refer to other entries by id or index. No lifetime-bearing references, `Rc` or `RefCell`.
```rust
pub(crate) struct ChildLink { child_id: ProcessId }
fn settle(state: &mut HarnessState, link: &ChildLink) -> Outcome { /* look up by id */ }
```
Applies: already true in `harness/core/src`; the rule guards the port of `vibe/_subagents/_controller.py:1622` (`_settle_children_for_restore`). Check: grep `Rc<|RefCell|Weak<`, expect 0.
Sources: [Effective Rust, borrows](https://effective-rust.com/borrows.html)

## OW-05 py.detach around long engine calls (SHOULD)
Other Python threads run while Rust works. Never hold Python tokens across the call.
```rust
let output = py.detach(move || engine.apply(handle, input))
    .map_err(PyValueError::new_err)?;
```
Applies: `apply`, `inspect`, `checkpoint`, `close`, `create`, `restore` all detach in `python_binding.rs`. Only `hook_tool_catalog` (`:130-134`) does not; it is short and pure.
Sources: [pyo3, performance](https://pyo3.rs/main/performance.html)

## AP-02 Narrow facade in core.rs (SHOULD)
Re-export only what `HarnessSession` callers need. White-box names go in the `cfg(test)` block.
```rust
pub(crate) use session::HarnessSession;
#[cfg(test)]
pub(crate) use features::large_output::Policy as LargeOutputPolicy;
```
Applies: production re-exports at `core.rs:31-40` (nine names plus one benchmark-gated). Test block starts at `:47`. Ported moves add no production re-exports.
Sources: [API guidelines, future proofing](https://rust-lang.github.io/api-guidelines/future-proofing.html)

## AP-05 Newtypes for ported process ids, digests and keys (SHOULD)
Private field, one constructor. No bare `String`.
```rust
pub(crate) struct RequestDigest(String);
impl RequestDigest {
    pub(crate) fn from_sha256_hex(hex: &str) -> Result<Self, CoreError> { /* validate */ }
}
```
Applies: Python `process_request_sha256` in `vibe/_process_actions.py` (about `:209`, isinstance chain from `:211`). The only newtype in core is `SkillReadResult(String)` at `core/skills/tools.rs:32`.
Conflict: vibe-rust-style says no abstraction without a second consumer. A newtype is a type, and the ids already cross the wire in two places.
Sources: [Effective Rust, newtype](https://effective-rust.com/newtype.html), [corrode, defensive programming](https://corrode.dev/blog/defensive-programming/), [API guidelines, type safety](https://rust-lang.github.io/api-guidelines/type-safety.html)

## BD-01 JSON in, String out across pyo3 (MUST)
Never expose a core type, lifetime or enum. Behavior stays on the opaque `HarnessSession`.
```rust
fn apply(&self, py: Python<'_>, input_json: &str) -> PyResult<String> {
    let handle = self.required_handle()?;
    /* decode_json, py.detach(engine call), encode_json */
}
```
Applies: `python_binding.rs:68` (`apply`). `create` at `:21` returns `PyResult<Self>`, the opaque handle. `hook_tool_catalog` is at `:130-134`.
Sources: [patterns, object-based FFI API](https://rust-unofficial.github.io/patterns/patterns/ffi/export.html), [patterns, FFI errors](https://rust-unofficial.github.io/patterns/idioms/ffi/errors.html)

## BD-02 Stable error kind beside the message (SHOULD)
Python branches on a code, not message text.
```rust
create_exception!(vibe_harness, SessionClosedError, PyException);
fn required_handle(&self) -> PyResult<SessionHandle> {
    self.handle.ok_or_else(|| SessionClosedError::new_err("Harness Session is closed"))
}
```
Applies: `python_binding.rs:34` (create maps all failures to `PyValueError`; same at 61, 77, 87, 97, 106), `:113` (closed session indistinguishable from bad JSON).
Conflict: ADR 0011 asks for a stable `ProtocolErrorCode` at the port. This rule carries it over the pyo3 edge.
Sources: [patterns, FFI errors](https://rust-unofficial.github.io/patterns/idioms/ffi/errors.html), [pyo3, exceptions](https://pyo3.rs/main/exception.html)

## BD-03 Versioned checkpoint DTOs (SHOULD)
Add V2 beside V1. Decode through the version probe. Never edit V1 fields.
```rust
#[derive(Clone, Debug, Deserialize, Serialize, PartialEq)]
pub(super) struct CheckpointV2 { /* new shape */ }
fn decode(version: u8, raw: &str) -> Result<Checkpoint, CoreError> { /* V1 or V2 by name */ }
```
Applies: `core/checkpoint/v1.rs:33` (`CheckpointV1`, derive at `:31`).
Conflict: vibe-rust-style bans `deny_unknown_fields` on read-side wire types. `CheckpointV1` uses it (`v1/mod.rs:32`). See to-check.
Sources: [refactoring.guru, memento](https://refactoring.guru/design-patterns/memento/rust/example)

## BD-04 Canonical JSON and digests once, over serde_json::Value (SHOULD)
Pin with golden vectors made by the Python encoder.
```rust
pub(crate) fn digest(value: &serde_json::Value) -> String { /* canonical bytes, sha256 */ }
```
Applies: `process_request_sha256` in `vibe/_process_actions.py` uses plain `json.dumps`, not `canonical_json` (near `:210`; range 197-235 also holds `process_id`). The Rust side must reproduce that exact encoding.
Sources: [API guidelines, dependability](https://rust-lang.github.io/api-guidelines/dependability.html)

## BD-05 Contain unsafe in the V8 module (MUST)
`unsafe` lives only where an FFI callback needs it. The module exposes a safe API; each block names its invariant.
```rust
// SAFETY: `data` is the pointer registered by `HeapLimitCallbackGuard::new`.
// The guard unregisters the callback in `Drop`, so the monitor outlives every call.
let monitor = unsafe { &*data.cast::<HeapLimitMonitor>() };
```
Applies: the only `unsafe` in `harness/core/src` is `core/features/programmatic_tool_calling/code_mode/v8.rs:57` (`unsafe extern "C" fn`) and `:67`, with its SAFETY comment at `:62-66`. State machine, wire, checkpoint and bindings stay safe.
Detect: `grep -rn '\bunsafe\b' harness/core/src` (two code hits today); `clippy::undocumented_unsafe_blocks`.
Sources: [patterns, contain unsafety in small modules](https://rust-unofficial.github.io/patterns/patterns/structural/unsafe-mods.html): "Create the smallest possible module that can uphold the needed invariants to build a minimal safe interface."

## QA-04 Inline unit tests for private decisions (SHOULD)
Private branching fns get `#[cfg(test)] mod tests` in the same file. Step Protocol behavior goes in `src/tests`.
```rust
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn denied_verdict_blocks() { /* ... */ }
}
```
Applies: `core/session.rs:203`, `core/tools/execution/batch.rs:708`. MTY-202 verdict dispatch and MTY-206 merge fold follow this shape.
Conflict: vibe-rust-style says tests use the public surface. The core keeps inline tests for private pure fns today.
Sources: [Rust book ch11-03](https://doc.rust-lang.org/book/ch11-03-test-organization.html)

## QA-05 Decision tables as named cases (SHOULD)
One body, many `#[case::name]` rows. Insta only for large rendered output.
```rust
#[rstest]
#[case::allow(Verdict::Allow, true)]
#[case::deny(Verdict::Deny, false)]
fn verdict_runs_tool(#[case] verdict: Verdict, #[case] runs: bool) { /* ... */ }
```
Applies: Python verdict match at `vibe/_local_actions.py:1112-1142`. `rstest` is a dev-dependency (`harness/core/Cargo.toml:44`).
Sources: [Rust book ch11-03](https://doc.rust-lang.org/book/ch11-03-test-organization.html)

## QA-06 Validate each field before construction (SHOULD)
Keep `initial_state_with_history` validating field by field. New validators return `CoreError`, not `String`.
```rust
capabilities::validate(&config)
    .map_err(|detail| CoreError::invalid_configuration("capabilities", detail))?;
```
Applies: `core.rs:109`. The skills and capabilities validators return `String` and are mapped by closures. Test each failing field.
Sources: [refactoring.guru, builder](https://refactoring.guru/design-patterns/builder/rust/example)

## QA-08 Thin python_binding.rs (SHOULD)
Decode JSON, one core call, encode JSON. Test decisions in the core, not the pyo3 layer.
```rust
let input = decode_json(input_json, "input")?;
let result = engine.apply(handle, input)?;
encode_json(&result)
```
Applies: `python_binding.rs:68`. No branching logic belongs there; core tests need no interpreter.
Sources: [Rust book ch11-03](https://doc.rust-lang.org/book/ch11-03-test-organization.html), [Firezone, sans-IO](https://www.firezone.dev/blog/sans-io)

## To-check
- BD-03: does `deny_unknown_fields` on `CheckpointV1` (`core/checkpoint/v1.rs:32`) break forward reads? Settle with a test that decodes a V1 blob with an extra field.
- ER-04: which exceptions does `vibe/_subagents/_controller.py` catch after line 388? Read the except-clauses.
