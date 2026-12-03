---
name: pr-rust-lesson
description: Load this skill whenever creating or editing a pull request description in a repo that wants Rust lessons, before writing the PR body. Ensures every PR body carries a short Rust lesson pitched at the reader's level.
user-invocable: false
---

# PR Rust lesson

Every pull request body ends with a `## Rust lesson` section: one small piece of Rust knowledge delivered alongside each PR.

## Learner level

The lesson is pitched at `RUST_LEVEL`, one of `beginner`, `intermediate` or `advanced`. Read it from the repo's agent instructions (`AGENTS.md` or its equivalent). When it is not set, use `beginner`. Never guess or state a person's level in the PR; only the lesson's depth changes.

| Level | Lesson depth |
| --- | --- |
| beginner | Plain language, define every Rust term used |
| intermediate | Assume ownership, borrowing and traits; explain the less common idiom |
| advanced | A trade-off, a compiler behavior, or a crate design choice |

## Rules

- One section titled `## Rust lesson`, placed last in the PR body.
- One concept per PR: 3-6 sentences, optionally a tiny code block (a few lines at most).
- Prefer a concept connected to the PR's content: a pattern, type, or crate visible in the diff. If the PR touches Rust, use something from the changed Rust code. If the PR touches no Rust, contrast a pattern in the diff with its Rust equivalent.
- Do not repeat a lesson already used. Check the most recent PR bodies with `gh pr list --limit 10 --json number` plus `gh pr view <n> --json body` and pick a different concept.
- Keep it correct: only state Rust behavior you are confident in; skip the lesson rather than guess.

## Example shape (beginner)

```markdown
## Rust lesson

Python's test stub subclasses `TelemetryClient` and overrides one method. Rust
has no inheritance: the equivalent is a trait, a shared interface any type can
implement. Production and test types both `impl TelemetryClient`, and the code
under test is generic over it (`fn run<T: TelemetryClient>(client: &T)`), so
tests inject a recording fake with no subclassing anywhere.
```
