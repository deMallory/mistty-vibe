---
name: write-tests
description: Write or refactor tests with proper decoupling. Use when adding behavior coverage, testing ports and adapters, replacing brittle mocks, creating fakes, or adding characterization tests before a refactor.
---

# Write Tests

Derived from Mistral Vibe's `write-vibe-tests` skill, Apache 2.0; changed for this hub.

Use this skill to make code testable, not just well-shaped. Tests protect observable behavior while letting internals move.

## Core Principle

Test behavior through stable boundaries. Do not couple tests to private methods, internal call choreography, or temporary structure.

If a refactor changes no observable behavior but breaks many tests, the tests are coupled to implementation details.

## Test Boundaries

| Code area | Preferred test boundary |
| --- | --- |
| Use cases and services | Public function or class API, emitted events, return values, persisted state |
| Tools and commands | The public invoke entry point, typed args and results, permission behavior, user-facing errors |
| LLM or backend orchestration | Loop events and fake backend outputs |
| Config | Model validation, layer merge outputs, migration results |
| Persistence | Saved file or record shape, load and resume behavior, migrations |
| UI | Snapshots, posted messages, rendered user-visible state |
| Protocol bridges | Protocol-facing messages, not core internals |

## Prefer Fakes Over Mocks

Prefer in-memory implementations and fake adapters that implement real contracts.

- Put reusable test doubles in one shared folder (such as `tests/stubs/`) and name them `Fake*`.
- Make fakes small and behavior-oriented.
- Mock only at hard process, network, time, or third-party boundaries when a fake would be more complex than the behavior under test.
- Avoid assertions like "method X was called with Y" unless the call itself is the observable contract.

## Legacy Or Refactor Workflow

When code is hard to test:

1. Find the smallest seam: function boundary, constructor dependency, protocol or port, wrapper, composition root, feature flag, or module boundary.
2. Add characterization tests through the nearest public entry point.
3. Capture current observable behavior, even if awkward.
4. Refactor behind the seam in small steps.
5. Replace broad characterization checks with clearer behavior tests as the design improves.

Prefer "make it testable" refactors first: isolate I/O, extract pure functions, introduce ports and adapters where useful, or move construction out of business logic.

## Test Shape

- Use descriptive test names. In pytest, skip test docstrings: pytest shows them instead of node ids.
- Arrange, act, and assert clearly, but optimize for readability over ceremony.
- Keep tests deterministic, fast, and explicit about failure.
- Isolate home, config and working directory with fixtures, never the real ones.
- Mock outbound HTTP at the transport (such as `respx` for httpx).
- Run the narrowest relevant test first, then broaden when shared contracts are touched.
- A change to shell or platform-specific code needs a check on each platform it claims to support. When a platform's CI is unavailable, the PR notes list the manual commands run there and their results.

## Avoid

- Testing private methods as the primary coverage for behavior.
- Asserting intermediate internal state when user-visible output, emitted events, files, or return values can be asserted.
- Building mocks that mirror the implementation.
- Adding abstractions only to satisfy a test.
- Writing tests that require a specific internal file split or call order when the domain behavior is unchanged.

## Verification

After a change, run the formatter and linter on the changed paths, then the targeted tests:

```bash
uv run pytest <test-path-or-node-id>
```

Run the type checker when signatures, models, protocols, or shared contracts changed.
