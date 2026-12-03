---
name: write-adr
description: Create or update Architecture Decision Records under docs/adr. Use when a design discussion creates a new architectural constraint, when an undocumented convention causes confusion or review feedback, or when architecture guidance in docs/adr or the agent instructions file must change.
---

# Write ADR

Derived from Mistral Vibe's `write-vibe-adr` skill, Apache 2.0; changed for this hub.

ADRs here are concise, agent-facing architecture rules in `docs/adr/`. Writing one takes two steps: write the document, then register it where agents look for it, usually an Architecture Decisions table in `AGENTS.md` or its equivalent.

## When To Create An ADR

- A design discussion creates a new architecture rule, constraint, or direction.
- An existing convention is undocumented and caused a bug, review comment, or repeated confusion.
- A pattern applies across an area or boundary of the codebase, not just one file.
- Future work should follow a direction that may differ from the current architecture.

Do not create ADRs for one-off implementation choices, formatting rules, or behavior already enforced by linting.

## Steps

### 1. Confirm the scope

Use one ADR when the decision is cohesive. Split ADRs when separate agents would need to read them for unrelated change areas.

List the existing ADRs and read the titles. Update an existing ADR instead of writing one that overlaps it.

### 2. Determine the next number

```bash
ls docs/adr/
```

Use the next sequential number, zero-padded to 4 digits: `0009-my-decision.md`.

### 3. Write the ADR

Use this format:

```markdown
# 0009 Decision Title

## Decision

What we decided. Include concrete rules and current-vs-aspirational direction when relevant.

## Rationale

Why this decision exists. Name the tradeoff and any non-obvious consequences.
Mention a rejected alternative only when it helps explain the decision.

## Agent Guidance

- Concrete instructions an agent should follow while changing code.
- Keep guidance task-oriented and easy to scan.

## Flag To User When

- Situations where an agent must stop and ask because current code or user request conflicts with the ADR direction.
```

Keep ADRs concise: 20 to 50 lines, matching the existing ones. Do not add a status field.

### 4. Register it

Add or update a row in the Architecture Decisions table of the agent instructions file:

```markdown
| <task trigger> | [0009 Decision Title](docs/adr/0009-my-decision.md) |
```

The trigger text must describe what the agent is changing, not vague architecture language.

Good triggers:

- "Adding a new delivery surface, protocol bridge, or UI-owned behavior"
- "Changing tool args/results, permissions, output limits, or adapters"
- "Changing session transcript shape, metadata, resume, rewind, or migrations"

Bad triggers:

- "Working on architecture"
- "When relevant"
- "Making decisions"

If the repo has no such table yet, create one. An unregistered ADR is one agents will not reliably find.

## Common Mistakes

| Mistake | Fix |
| --- | --- |
| Writing the ADR but not registering it | Always do both. |
| Using vague trigger text | Name concrete code-change scenarios. |
| Duplicating another ADR | Reference or update the existing ADR instead. |
| Writing a human essay | Keep it short, directive, and agent-facing. |
| Copying an implementation plan into the ADR | Keep only the durable rule and its consequences. |
| Adding status fields | ADRs here mix current and aspirational decisions without a status. |
