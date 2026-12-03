# mistty-skills, live

## Setup

Install from the hub root: `python3 scripts/install.py mistty-skills`, then start a new Vibe session. The eight skills appear as `mistty-skills:<name>` and load on demand.

## The demo

With a stray Python file in the project, type:

```text
Review this file's Python style: notes.py
```

The session log shows the model loading the skill before it answers:

```text
{"arguments": {"name": "mistty-skills:python-style"}, "name": "skill.read"}
```

The loaded skill opens with the conventions the review then applies: prefer `match`/`case` over long chains, be a never-nester, modern type hints only. The answer:

```text
• Bug, line 3: b=[] is a mutable default, built once at definition. The
  list survives between calls. My test: add(3) returns 3, then add(4)
  returns 7. Fix: def add(a: int, b: list[int] | None = None) -> int:
  and set b = [] inside when None.
• Line 1: import os is unused. Delete it.
• Line 3: no type hints. Add parameter and return types.
• Line 8: top-level print runs on import. Drop it or guard with if
  __name__ == "__main__":.
```

Every item maps to a rule in the skill: the mutable default, the unused import, the missing hints, the main guard.

## Why it works this way

The plugin is skills alone: no hooks, no MCP server, nothing to fail at session start. Vibe names each skill `mistty-skills:<name>`, and the model loads the one whose description matches the task, so the review follows the skill's rules instead of the model's habits. Where the repo's own rules differ, the repo wins.
