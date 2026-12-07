"""The step narration language templates (MTY-1250, slice 1).

One small module beside the projection holds every word the step rows show,
so every client inherits the wording (ADR 0002: the app server words the
rows, clients only render them). Every function is a pure function of the
todo payload; no model call participates, so the narration cannot invent
content.

Language rules:

- verb-first, present tense: ``Writing the denial tests in smart.rs``
- the artifact is named, always: the todo item's own phrase rides through
- one line per step; the plan is the only multi-line entry
- numbers where they exist: ``2 of 5 items settled``
- a verb the table does not know passes through untouched
"""

from __future__ import annotations

# Todo items are imperative verb-first sentences ("Write the denial tests").
# The running step line is the present progressive of the same sentence:
# gerundize the leading verb, keep the artifact phrase exactly as written.
# A verb the table does not know is left alone: the artifact is the point.
_PROGRESSIVE: dict[str, str] = {
    "add": "Adding",
    "build": "Building",
    "check": "Checking",
    "clean": "Cleaning",
    "commit": "Committing",
    "create": "Creating",
    "delete": "Deleting",
    "document": "Documenting",
    "extend": "Extending",
    "file": "Filing",
    "find": "Finding",
    "fix": "Fixing",
    "handle": "Handling",
    "implement": "Implementing",
    "investigate": "Investigating",
    "measure": "Measuring",
    "move": "Moving",
    "port": "Porting",
    "read": "Reading",
    "refactor": "Refactoring",
    "remove": "Removing",
    "rename": "Renaming",
    "review": "Reviewing",
    "run": "Running",
    "split": "Splitting",
    "test": "Testing",
    "update": "Updating",
    "verify": "Verifying",
    "write": "Writing",
}


def plan_text(contents: list[str]) -> str:
    """The plan entry: a numbered list, one line per item, in order."""
    return "\n".join(f"{index}. {content}" for index, content in enumerate(contents, 1))


def step_text(content: str) -> str:
    """The running step line: verb-first, present progressive, one line."""
    first, separator, rest = content.partition(" ")
    progressive = _PROGRESSIVE.get(first.lower())
    if progressive is None:
        return content
    return f"{progressive}{separator}{rest}"


def recap_text(completed: list[str], pending: list[str]) -> str:
    """The turn recap: what changed, what is next, numbers where they exist.

    A cancelled item changed nothing and repeats nothing here: its step row
    already settled in the transcript.
    """
    total = len(completed) + len(pending)
    lines = [f"{len(completed)} of {total} items done"]
    if completed:
        lines.append("What changed:")
        lines.extend(f"- {content}" for content in completed)
    if pending:
        lines.append("What is next:")
        lines.extend(f"- {content}" for content in pending)
    return "\n".join(lines)


def progress_text(tool_calls: int, seconds: int) -> str:
    """The periodic progress line (MTY-1250 slice 2): one line, numbers only."""
    return f"Turn running: {tool_calls} tool calls, {seconds // 60} min"
