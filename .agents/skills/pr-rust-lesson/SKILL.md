---
name: pr-rust-lesson
description: Load this skill whenever creating or editing a pull request description in this repo, before writing the PR body. Ensures every PR body carries a short Rust lesson for the user.
user-invocable: false
---

# PR Rust lesson

Every pull request body in this repo ends with a `## Rust lesson` section. The
user is not a Rust expert and uses these lessons as small tokens of Rust
knowledge delivered alongside each PR.

## Rules

- One section titled `## Rust lesson`, placed last in the PR body (after
  `## Notes`).
- One concept per PR: 3-6 sentences, optionally a tiny code block (a few lines
  at most). Beginner level, plain language, define any Rust term used.
- Prefer a concept connected to the PR's content: a pattern, type, or crate
  visible in the diff. If the PR touches `vibe/cli-rust`, use something from
  the changed Rust code. If the PR is Python-only, contrast a Python pattern in
  the diff with its Rust equivalent.
- Do not repeat a lesson already used. Check the most recent PR bodies with
  `gh pr list --limit 10 --json number` plus `gh pr view <n> --json body` and
  pick a different concept.
- Keep it correct: only state Rust behavior you are confident in; skip the
  lesson rather than guess.

## Example shape

```markdown
## Rust lesson

Python's test stub subclasses `TelemetryClient` and overrides one method. Rust
has no inheritance: the equivalent is a trait, a shared interface any type can
implement. Production and test types both `impl TelemetryClient`, and the code
under test is generic over it (`fn run<T: TelemetryClient>(client: &T)`), so
tests inject a recording fake with no subclassing anywhere.
```
