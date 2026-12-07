# Python to Rust

One row per Python idiom the moves meet, then the boundary. Paths follow `SKILL.md`: `vibe/` and `protocol.py` sit under `harness/runtimes/python/python/mistralai_vibe_local_harness/`, `core/` is `harness/core/src/core/`. Rule ids are defined in `.agents/skills/vibe-rust-core/SKILL.md`. Python lines were opened at `8a24bd16`.

Find the Python shape in a slice's `deletes`, write the Rust shape, cite the rules in the PR.

## Idioms

### Types

| Python shape | Rust shape | Rules |
|---|---|---|
| String modes matched with `case _` as allow (`vibe/_local_actions.py:1112-1142`) | A closed enum parsed once at the edge. Every variant matched by name. The old `case _` becomes a named variant or a parse error. | TY-01, TY-06, SM-04 |
| `None` returned to mean proceed: `_gate_tool_call -> RustEvent \| None` (`vibe/_local_actions.py:1060-1062`) | `Option` for plain absence. `enum Verdict { Proceed, Block(ToolResult) }` when `None` carries a decision. | TY-07 |
| `isinstance` over a state union: `_settle_child_for_restore` (`vibe/_subagents/_controller.py:1662-1685`) | One data-carrying enum, one arm per variant, no `_`. | SM-02, TY-01 |
| `isinstance` chain over request kinds: `process_request_sha256` (`vibe/_process_actions.py:211-235`) | A method on the request enum, one arm per variant. | TY-01, TY-09 |
| Frozen slotted dataclass with `Literal` fields: `PreparedTurnEntry` (`vibe/_turn_queue.py:25-48`) | A struct with private fields and one checked constructor. Each `Literal` becomes an enum. | AP-01, TY-10, QA-06 |
| Bare `str` ids: `_new_item_id() -> str` (`vibe/_turn_queue.py:260`) | `QueueItemId(String)` with a private field and one constructor. Never a type alias. | TY-03, TY-04, TY-05, AP-05 |
| Boolean flags for one lifecycle: `stopping`, `finishing`, `write_in_progress`, `close_pending` (`vibe/_processes/_manager.py:106-119`) | One enum with a variant per legal combination, its data inside. | SM-01, SM-02 |

### State

| Python shape | Rust shape | Rules |
|---|---|---|
| Receipt dict read and written under `with self._lock`, with an identity conflict check (`vibe/_processes/_manager.py:341-379`) | A plain field of core state, reached through `&mut HarnessState`. The engine session lock already serializes `apply` (`harness/core/src/engine.rs:138-153`). The conflict is a typed error. | SM-03, OW-04, ER-04 |
| Worker thread, `queue.Queue` and `call_soon_threadsafe` (`vibe/_processes/_manager.py:139-153`, `:391-440`) | Stays in Python: it schedules I/O. The core emits Actions and receives their results as commands. | SM-10, SM-06, BD-01 |
| Reserved-turn fields nulled together: task, id, started_at (`vibe/_session.py:1311-1313`) | One `Option<Reserved>` or one enum variant. Move it out with `mem::replace` and restore it on error, as `finish_turn` does (`core/state.rs:429-439`). | SM-01, OW-01 |
| One-shot closure guarded by a `nonlocal` flag: `settle_response` (`vibe/_session.py:1319-1330`) | A state value consumed with `Option::take`. A second call finds `None` and does nothing. | OW-01, SM-02 |
| Unbounded idempotency and receipt dicts: `_idempotency`, `_steer_receipts` (`vibe/_turn_queue.py:61-66`) | A `BTreeMap` keyed by a newtype, with a typed full error once a capacity is chosen. Dedupe like `core/features/notifications.rs:42`. | TY-03, OW-04 |
| Projection fold over a transition: `SessionProjector.apply` (`vibe/_projection.py:179-215`) | A pure `apply` over the transition that returns a delta. Rebuilt entries are new values. | SM-07, SM-06 |

### Errors

| Python shape | Rust shape | Rules |
|---|---|---|
| Exceptions caught into result events: `_execute` catches `ValidationError` and `ExpectedSubagentError` (`vibe/_subagents/_controller.py:388-430`) | A domain error enum, converted with `From` and propagated with `?`. The reducer turns it into a failure result or Observation. | ER-04, ER-03 |
| Domain exception class: `HarnessTurnQueueFullError` (`vibe/_turn_queue.py:96`) | A `CoreError` variant or sub-enum, sent as its own rejection code. | ER-04, TY-06 |
| `RuntimeError` for a broken invariant (`vibe/_subagents/_controller.py:1314-1361`, `vibe/_turn_queue.py:205-208`) | `CoreError::Invariant` with its own rejection code. Prove with `let`-`else`, never `expect` or `unreachable!`. | ER-02, ER-05, ER-06 |
| `except BaseException` around a worker call (`vibe/_processes/_manager.py:406`) | Stays in Python: it guards I/O. The core has no catch-all. A core panic is a bug (see To check). | ER-01, BD-02 |
| `except asyncio.CancelledError` that drops a per-turn counter (`vibe/_local_actions.py:882`) | An explicit interrupt or abort command clears per-turn state on every exit. Never `Drop`. | ER-07 |
| Bad regex degrades to never-matches (`vibe/_hook_matcher.py:96-99`) | Compile into a `Result`. Map `Err` to a never-matching value plus a diagnostic, and test that case. | ER-10 |

### Ownership

| Python shape | Rust shape | Rules |
|---|---|---|
| `model_copy(deep=True)` to hand out a view (`vibe/_turn_queue.py:75`) | Inside the core, a `Copy` struct of references built in one `HarnessState` method, like `ModelInputSource` (`core/session/delivery.rs:50`, built at `core/session.rs:98`). Across pyo3, the JSON encode is the copy. | OW-02, BD-01 |
| Copy-on-write snapshot kept by convention (`vibe/_projection.py:99-110`) | An owned tree. The borrow checker enforces what the docstring asks. Measure before adding `Rc` or `Cow`. | OW-04, OW-01, SM-07 |
| `next()` over `enumerate`, then `pop(index)` (`vibe/_turn_queue.py:228-240`) | `iter().position(...)` then `VecDeque::remove`, which returns an `Option`. No indexing. | OW-03 |
| `is` identity check on a record (`vibe/_turn_queue.py:205`) | Compare by id, or by a generation counter in the record. No reference identity. | TY-03, OW-04 |

### API

| Python shape | Rust shape | Rules |
|---|---|---|
| Injected id factory: `item_id_factory` (`vibe/_turn_queue.py:52-68`) | Ids derive from the command or the `DeterminismContext` (`core/step_protocol/determinism.rs:3-7`). No injected closure, no trait for one adapter (extends ADR 0016 by analogy). | SM-10, TY-05, SM-03 |
| `Protocol` duck type for a parent: `ParentRuntime` (`vibe/_subagents/_controller.py:106-125`) | No trait. Parent facts arrive as command fields. Parent work leaves as Actions. | SM-03, SM-06 |
| Hand-kept table mirroring core names: `_BUILTIN_MODEL_NAMES` (`vibe/_hook_matcher.py:52-70`) | Its comment names `core/tools/external.rs` as the authority (`:44-46`). Delete the mirror and keep no second table. | TY-09, QA-05 |

### Boundary and quality

| Python shape | Rust shape | Rules |
|---|---|---|
| `model_dump(mode="json", by_alias=True)` (`vibe/_runtime.py:3167`, `vibe/_storage.py:3175`) | `#[serde(tag = "type", rename_all = "snake_case")]` as on `Observation` (`core/step_protocol/observation.rs:148-150`). New variants use one id name. | BD-01, SM-08 |
| RFC 8785 canonical JSON with a fast path (`vibe/_storage.py:3122-3130`) | One canonicalizer over `serde_json::Value`, pinned by golden vectors from the Python encoder. | BD-04 |
| Exact `type(x) is` checks (`vibe/_storage.py:3148-3168`) | A match over `serde_json::Value` naming all six variants. | TY-01, BD-04 |
| Lazy native call round-tripping JSON: `hook_tool_catalog` (`vibe/_hook_matcher.py:131-140`) | JSON in, one core call, `String` out (`harness/core/src/python_binding.rs:130-134`). | QA-08, BD-01 |
| A test pinning a table's keys (`vibe/_hook_matcher.py:44-50`) | rstest `#[case::name]` rows in a `cfg(test)` module beside the fn. | QA-05, QA-04 |
| `noqa` with a reason (`vibe/_local_actions.py:1060`, `vibe/_projection.py:179`) | `#[expect(lint, reason = "...")]` on the smallest item, reason carried over. | QA-02 |

Sketch of three rows (TY-05, ER-04, OW-03). Names are illustrative.
```rust
/// A queued turn's id (TY-05). Deserialization runs the same check.
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord, Hash, Serialize, Deserialize)]
#[serde(try_from = "String", into = "String")]
pub(crate) struct QueueItemId(String);

impl TryFrom<String> for QueueItemId {
    type Error = CoreError;
    fn try_from(raw: String) -> Result<Self, CoreError> {
        if raw.is_empty() {
            return Err(CoreError::InvalidCommand { detail: "empty queue item id".to_string() });
        }
        Ok(Self(raw))
    }
}

impl From<QueueItemId> for String {
    fn from(id: QueueItemId) -> Self {
        id.0
    }
}

/// Bounded receipts (ER-04): a retry replays, a flood gets `Full`.
pub(super) fn record(&mut self, key: IdempotencyKey, receipt: Receipt) -> Result<Recorded, QueueError> {
    if let Some(existing) = self.receipts.get(&key) {
        return if existing.digest == receipt.digest {
            Ok(Recorded::Replay(existing.clone()))
        } else {
            Err(QueueError::IdempotencyConflict { key })
        };
    }
    if self.receipts.len() >= self.capacity {
        return Err(QueueError::Full { capacity: self.capacity });
    }
    self.receipts.insert(key, receipt);
    Ok(Recorded::New)
}

/// Removes one queued turn by id (OW-03). `items` is a `VecDeque`: no index, no panic.
pub(super) fn remove(&mut self, id: &QueueItemId) -> Option<QueuedTurn> {
    let position = self.items.iter().position(|item| item.id == *id)?;
    self.items.remove(position)
}
```

## The boundary

### What crosses pyo3

One `#[pyclass(name = "HarnessSession")]` holds `Arc<HarnessEngine>` and `Option<SessionHandle>` (`harness/core/src/python_binding.rs:12-16`). Every value crosses as a JSON `&str` in and a `String` out. Python stubs sit in `_native.pyi`.

| Call | Python sends | Rust returns | Lines in `python_binding.rs` |
|---|---|---|---|
| `HarnessSession.create` | config JSON, initial history JSON | an opaque session | `:20-39` |
| `HarnessSession.restore` | config JSON, checkpoint JSON, `resume_input_id: u64` (default 0) | an opaque session | `:41-66` |
| `apply` | one `HarnessInput` (`core/step_protocol.rs:37-43`) | `Accepted` with a `SessionTransition`, or `Rejected` (`mod.rs:45-52`, `:73-76`) | `:68-78` |
| `inspect` | nothing | `Inspection` (`mod.rs:117`) | `:80-88` |
| `checkpoint` | nothing | the versioned checkpoint (`core/checkpoint.rs:41-49`) | `:90-98` |
| `close` | nothing | `None`. A second close does nothing. `Drop` closes too and ignores the result. | `:100-107`, `:117-122` |
| `hook_tool_catalog` | config JSON | hook tool keys | `:130-134` |

On the Python side, `_apply` sends the canonical JSON of `RustHarnessInput` (`protocol.py:1663`) and parses the result into `RustAcceptedApplyResult` (`protocol.py:1720`). See `vibe/_runtime.py:3164-3170`.

Rules for a slice at the boundary:
- Add no pymethod, pyfunction or pyclass. A new decision rides `apply` as a new command or Action variant (BD-01, QA-08, TY-02). Exception types and the `CoreError` to `PyErr` mapping (ER-01, BD-02) are allowed: only new callable surface is banned.
- A new wire type is internally tagged with `type`, in snake_case. Its `protocol.py` mirror lands in the same PR: `protocol.py:82` forbids extra fields (BD-01).
- Every engine call stays inside `py.detach`, as the calls at `python_binding.rs:25-105` do (OW-05). `hook_tool_catalog` (`:130-134`) runs without it.
- No Rust type, lifetime or enum crosses (TY-02, BD-01).
- Persisted forms skew across releases. Checkpoints follow BD-03. Journal digests follow BD-04. Durable action requests are rebuilt with a sha256 check (`vibe/_runtime.py:3952`). A reshaped Action needs an old-journal test.

Sources: [pyo3 exceptions](https://pyo3.rs/v0.29.0/exception.html), [pyo3 error handling](https://pyo3.rs/v0.29.0/function/error-handling.html), [sans-IO at Firezone](https://www.firezone.dev/blog/sans-io).

### Who owns each error

A core refusal crosses as `Rejected` JSON, not as an exception. An exception means the boundary or the engine failed.

| Failure | Raised at | Crosses as | Owner and handling | Rules |
|---|---|---|---|---|
| Stale, out-of-order or conflicting input | `core/session/delivery.rs:108-131`, `core/session.rs:323` | `Rejected` | Session layer, before the reducer. Python raises `RuntimeError("Core rejected durable input")` (`vibe/_runtime.py:3179-3180`): a runtime bug. | SM-09 |
| Command in the wrong state | `CoreError::InvalidState`, e.g. `core/turn.rs:113` | `Rejected` with `invalid_state` (`core/session.rs:186-189`) | Core. Python turns `user_message` in `idle` into `HarnessStaleTurnError` (`vibe/_runtime.py:3171-3178`); others fail as above. | SM-04 |
| Result for an action no longer pending | `core/router.rs:22` | `Rejected` with `invalid_correlation` | Core. `_drive` drops late results first (`vibe/_runtime.py:1564-1569`), so this flags a runtime bug. | TY-03 |
| Bad command or configuration | `CoreError::InvalidCommand`, `InvalidConfiguration` (`core/error.rs:35-41`) | `Rejected` with the literal `invalid_command` (`core/step_protocol.rs:105-114`) | Caller. | TY-06 |
| Core bug | `CoreError::Invariant` (`core/error.rs:42-44`) | Folded into `invalid_command` today (`core/session.rs:197-199`) | Core. Give it its own code before a slice relies on it. | ER-02 |
| Ported domain refusal: queue full, idempotency conflict, subagent outcome | a new `CoreError` variant or sub-enum | a new rejection code | Core decides. `_apply` maps the code to the exception callers expect, so `SessionBackendError` codes stay (ADR 0011). | ER-04, TY-06 |
| Malformed JSON | `decode_json` (`python_binding.rs:136-138`) | `PyValueError("invalid {label} JSON: ...")` | Python mirror bug. Give it a stable kind. | BD-02 |
| Engine failure: poisoned registry or lock, unknown handle | `harness/core/src/engine.rs:102`, `:146`, `:153`, `:168` | `PyValueError` with message text | Engine. One exception class per kind. | ER-01, BD-02 |
| Closed session | `python_binding.rs:111-114` | `PyValueError("Harness Session is closed")` | Python lifecycle bug. | BD-02 |
| An Action's I/O fails | Python, while running the Action | a `*Failed` command, e.g. `effect_recovery_failed` (`vibe/_runtime.py:3931-3950`) | Core decides what the failure means for the turn. Python never branches on it. | ER-04 |
| Rust panic | anywhere in the core | `pyo3_runtime.PanicException`, a `BaseException` subclass, so `except Exception` misses it ([pyo3 API](https://docs.rs/pyo3/latest/pyo3/panic/struct.PanicException.html)) | Core bug. A panic under the session lock poisons it, and later calls fail at `engine.rs:153`. | ER-05, ER-06 |

## To check

- Clone cost per apply. Believed: `HarnessSession::apply` clones the session as a candidate (`core/session.rs:61-72`), so cost grows with moved state. Settle: run `benchmark-engine` (`harness/core/Cargo.toml:18-21`, feature `benchmark`) before and after a slice that adds state.
- `Rc` or `Cow` for the projection (MTY-206). Believed: an owned rebuild is fast enough. Settle: measure with the same bin before choosing (OW-04).
- Rust input strictness. Believed: `HarnessInput` (`core/step_protocol.rs:37-43`) has no `deny_unknown_fields`, so extra fields pass, while `protocol.py:82` forbids them. Settle: a Rust test that decodes an input with an extra field.
- `serde(try_from)` on a field already in a checkpoint. Believed: an old checkpoint with an empty id stops restoring. Settle: a restore test of a saved store (BD-03).
- Clippy over all features. Believed: `--all-features` may not build (node and extension features). Settle: run it once; until then lint with `--features python-binding`.
