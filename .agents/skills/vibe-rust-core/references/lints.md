# Lints for vibe-rust-core

Run: Clippy at `8a24bd16`, requested lints only. The run was **not built**: `lib test` failed to compile.
Cause: `harness/core/src/tests/skills.rs:223` includes `harness/core/tests/fixtures/checkpoints/v1/active-skill-read.json`. The fixture is missing on `main`; it is committed only on the MTY-211 branch (`914cd71a`).
So every count below is partial. Test-only code may be missing. Treat counts as a lower bound, not a baseline.

## Lints that detect a kept rule

| Lint | Rule ids | Hits (partial, run not built) | Where it applies | Source |
| --- | --- | --- | --- | --- |
| `clippy::wildcard_enum_match_arm` | TY-01, SM-04, ER-06 | 32 | `core/tools/execution/batch.rs:673`, `core/turn.rs:918` | [Clippy lints](https://rust-lang.github.io/rust-clippy/master/index.html#wildcard_enum_match_arm) |
| `clippy::expect_used` | ER-05 | 20 | `harness/core/src` | [Clippy lints](https://rust-lang.github.io/rust-clippy/master/index.html#expect_used) |
| `clippy::unwrap_used` | ER-05 | 1 | `harness/core/src` | [Clippy lints](https://rust-lang.github.io/rust-clippy/master/index.html#unwrap_used) |
| `clippy::arithmetic_side_effects` | ER-08 | 63 | `harness/core/src` | [Clippy lints](https://rust-lang.github.io/rust-clippy/master/index.html#arithmetic_side_effects) |
| `clippy::allow_attributes` | QA-02, QA-03 | 15 | `core.rs:32`, `core.rs:48`, `core/testing.rs:10`, `lib.rs:9` | [Clippy lints](https://rust-lang.github.io/rust-clippy/master/index.html#allow_attributes) |
| `clippy::allow_attributes_without_reason` | QA-02 | not measured | the 17 allows listed under QA-02 in `smells.md` | [Clippy lints](https://rust-lang.github.io/rust-clippy/master/index.html#allow_attributes_without_reason) |
| `clippy::undocumented_unsafe_blocks` | BD-05 | not measured | `core/features/programmatic_tool_calling/code_mode/v8.rs:67` | [Clippy lints](https://rust-lang.github.io/rust-clippy/master/index.html#undocumented_unsafe_blocks) |
| `unsafe_code` (rustc) | BD-05 | not measured | `v8.rs:57`, `:67` are the only `unsafe` in source | [rustc lint listing](https://doc.rust-lang.org/rustc/lints/listing/allowed-by-default.html#unsafe-code) |
| `clippy::large_enum_variant` | QA-02 (sites sit under `#[allow]`) | not reported | `core/step_protocol/action.rs:88`, `core/hooks.rs:68` | [Clippy lints](https://rust-lang.github.io/rust-clippy/master/index.html#large_enum_variant) |
| `clippy::cast_possible_truncation` | ER-08 | not reported | `harness/core/src` | [Clippy lints](https://rust-lang.github.io/rust-clippy/master/index.html#cast_possible_truncation) |
| `clippy::manual_find` | OW-03 | not reported | `harness/core/src` | [Clippy lints](https://rust-lang.github.io/rust-clippy/master/index.html#manual_find) |
| `clippy::manual_filter_map` | OW-03 | not reported | `harness/core/src` | [Clippy lints](https://rust-lang.github.io/rust-clippy/master/index.html#manual_filter_map) |

Notes:

- "Not reported" means the run did not list the lint. It does not mean zero. The run could not finish.
- `clippy::large_enum_variant` has `#[allow]` sites at `core/step_protocol/action.rs:88`, `core/hooks.rs:68`, `core/hooks.rs:104`, `core/checkpoint/v1/program.rs:100`, `core/checkpoint/v1/program.rs:194`. The allows hide hits, so a clean run says little (QA-02 asks for a reason on each).
- QA-02 rests on the [rustc lint levels](https://doc.rust-lang.org/rustc/lints/levels.html) page: it defines the `expect` level and says every lint attribute takes a `reason`. It also rests on the Clippy index entry for `allow_attributes`.
- Each Clippy lint above is sourced to its own index entry. No other page is claimed to name it.
- TY-01 as MUST applies to our own enums only. `wildcard_enum_match_arm` also fires on foreign enums, so some of the 32 hits may be allowed by the rule.

## Proposed `[lints]` table for `harness/core/Cargo.toml`

Not applied. `Cargo.toml` has no `[lints]` table today.
Rule: a lint enters the table at 0 hits on a built run, as `deny`. Under `-D warnings` (QA-01, and the clippy line in the migration checklist) a `warn` fails CI exactly like `deny`. So a lint with hits stays out of the table until its burn-down PR reaches 0.
Test code: ER-05 exempts tests. Set `allow-unwrap-in-tests = true` and `allow-expect-in-tests = true` in `harness/core/clippy.toml` before `unwrap_used` or `expect_used` goes in.
`unsafe_code` goes in `[lints.rust]` with one `#[expect(unsafe_code, reason = "...")]` on the V8 module (BD-05). pyo3 and napi macros expand to `unsafe`, so measure it before it goes in.
Source for the table form: [Clippy configuration](https://doc.rust-lang.org/clippy/configuration.html) (`[lints.clippy]`).

```toml
[lints.clippy]
```

The table is empty on purpose. The run was not built, so no lint has a trusted count. Nothing goes in until a built run exists.

## To check

- Rebuild the run once MTY-211 merges and brings the fixture, or run with `--lib --bins` to skip the test targets. Re-run Clippy with every lint above. That settles every count.
- Once built: lints at 0 go in as `deny`. `wildcard_enum_match_arm` (32 so far), `expect_used` (20), `unwrap_used` (1), `arithmetic_side_effects` (63) and `allow_attributes` (15) each get a burn-down PR first.
- Lints absent from the run output (`large_enum_variant`, `cast_possible_truncation`, `manual_find`, `manual_filter_map`): run them alone on a built crate to get a real count.
- `wildcard_enum_match_arm`: how many hits are on foreign enums, where TY-01 allows `_`. A per-hit review settles it.
- `expect_used`, `unwrap_used`: how many hits sit in `#[cfg(test)]` code and are exempt under the standard. Run once with and once without `--tests`.
- `arithmetic_side_effects`: its false-positive rate on counters and indexes such as `iterations: u32` (`core/state.rs:509`). Sample 20 hits and classify them.
- Whether `-D warnings` already runs in CI (QA-01). Read the CI config.
- The run's `lib test` warning count ("15 warnings, 14 duplicates") against the 15 `allow_attributes` hits: confirm they are the same sites.
