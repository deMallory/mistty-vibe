"""The ledger engine, ported from the 2.x vibe/core/context_ledger. Stdlib only.

One small model writes one ledger entry per completed turn; above the token
threshold a selector picks the entries the next request depends on and they
are injected as turn context under a char budget. Below the threshold nothing
runs. The selection is pinned to the ledger's real entries, and a failed model
call degrades to a keyword-overlap ranking, never to nothing.
"""

from __future__ import annotations

from collections.abc import Callable
import json
import os
import re
from typing import Any

from transcript import cut_middle

CompleteFn = Callable[[str], str]

WRITER_PROMPT = """\
Summarize the completed agent turn below as a ledger entry for later recall.
Reply with only a JSON object:
{"summary": "one or two sentences on what was decided or done",
 "file_paths": ["paths this turn touched"],
 "tool_names": ["tools this turn used"]}
"""
WRITER_HEADER = f"{WRITER_PROMPT}\n## Turn Transcript\n"

SELECTOR_PROMPT_TEMPLATE = """\
The ledger below summarizes the earlier turns of this session. Select the
entries relevant to the request. Reply with only a JSON object:
{{"turn_indices": [turn numbers], "file_paths": ["paths the request depends on"]}}

## Request
{request}

## Ledger
{ledger}
"""

# Room for the chat template and the JSON reply.
REPLY_RESERVE_TOKENS = 1024

_JSON_SPAN = re.compile(r"\{.*\}", re.DOTALL)
_TOKEN = re.compile(r"[a-z0-9]+")
_FALLBACK_MAX_ENTRIES = 3
# A ledger this small answers whole, with no selector call: every entry fits
# the injection budget's reach, so the call buys nothing.
_SELECT_ALL_MAX_ENTRIES = 3


def effective_threshold(
    *, threshold_tokens: int, context_window_fraction: float, model_context_window: int
) -> int:
    """The history size at which ledger recall engages: the configured token
    threshold clamped to a fraction of the model's context window.
    """
    window_budget = int(model_context_window * context_window_fraction)
    return min(threshold_tokens, window_budget)


def repo_relative(path: str, working_directory: str | None) -> str:
    """A path under the session's working directory, repo-relative. A path
    outside it (or no working directory) keeps its absolute form.
    """
    if not working_directory:
        return path
    root = working_directory.rstrip(os.sep)
    prefix = root + os.sep
    if path.startswith(prefix):
        return path[len(prefix) :]
    return path


def write_turn_entry(
    *,
    complete: CompleteFn,
    turn_index: int,
    turn_id: str,
    transcript: str,
    working_directory: str | None,
    tokens: int,
    max_transcript_bytes: int,
) -> dict[str, Any] | None:
    """Write one ledger entry for a completed turn. Any failure yields None
    and never breaks the turn.
    """
    if not transcript:
        return None
    sent = transcript
    size = len(transcript.encode("utf-8"))
    if size > max_transcript_bytes:
        sent = cut_middle(transcript, max_transcript_bytes)
    try:
        content = complete(f"{WRITER_HEADER}{sent}")
    except Exception:
        return None
    output = _parse_json_object(content, ("summary",))
    if output is None:
        return None
    summary = output.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        return None
    file_paths = output.get("file_paths")
    tool_names = output.get("tool_names")
    return {
        "index": turn_index,
        "turn_id": turn_id,
        "summary": summary.strip(),
        # A path the model names that never appeared in the turn is dropped,
        # not trusted.
        "file_paths": [
            repo_relative(path, working_directory)
            for path in file_paths
            if isinstance(path, str) and path in transcript
        ]
        if isinstance(file_paths, list)
        else [],
        "tool_names": [name for name in tool_names if isinstance(name, str)]
        if isinstance(tool_names, list)
        else [],
        "tokens": tokens,
    }


def select_entries(
    *, complete: CompleteFn, request_text: str, entries: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """The entries the next request depends on, pinned to the ledger's real
    universe. A failed or malformed selector call degrades to a ranked
    keyword-overlap fallback, never to an unbounded dump.
    """
    if not entries:
        return []
    if len(entries) <= _SELECT_ALL_MAX_ENTRIES:
        return list(entries)
    scored = _scored_entries(request_text, entries)
    if not scored[0][0]:
        # No word shared with any entry: the ledger has nothing to re-anchor.
        return []
    ledger_lines = "\n".join(_entry_line(entry) for entry in entries)
    prompt = SELECTOR_PROMPT_TEMPLATE.format(request=request_text, ledger=ledger_lines)
    try:
        content = complete(prompt)
    except Exception:
        content = ""
    output = _parse_json_object(content, ("turn_indices",))
    known = {entry.get("index") for entry in entries}
    if output is not None:
        indices = output.get("turn_indices")
        if isinstance(indices, list) and set(indices) <= known:
            chosen = [entry for entry in entries if entry.get("index") in set(indices)]
            return sorted(chosen, key=lambda entry: entry.get("index", 0))
    overlapping = [entry for score, entry in scored if score > 0]
    if not overlapping:
        overlapping = [entry for _, entry in scored[:_FALLBACK_MAX_ENTRIES]]
    return overlapping[:_FALLBACK_MAX_ENTRIES]


def render_injection(chosen: list[dict[str, Any]], budget_chars: int) -> str | None:
    """The selected entries as a recap block under the budget: entries are
    added until the budget is spent, a block that would exceed it is
    hard-truncated, so the result is always at most ``budget_chars``.
    """
    if budget_chars <= 0 or not chosen:
        return None
    lines: list[str] = []
    used = 0
    for entry in chosen:
        line = _entry_line(entry)
        cost = len(line) + (1 if lines else 0)
        if used + cost > budget_chars:
            break
        lines.append(line)
        used += cost
    if not lines:
        return _entry_line(chosen[0])[:budget_chars]
    return "\n".join(lines)[:budget_chars]


def _entry_line(entry: dict[str, Any]) -> str:
    line = f"- turn {entry.get('index', '?')}: {entry.get('summary', '')}"
    file_paths = entry.get("file_paths")
    if isinstance(file_paths, list) and file_paths:
        line += f" (files: {', '.join(str(path) for path in file_paths)})"
    return line


def _scored_entries(
    request_text: str, entries: list[dict[str, Any]]
) -> list[tuple[int, dict[str, Any]]]:
    """(overlap score, entry) pairs, highest score first, ties broken by
    recency.
    """
    request_tokens = set(_TOKEN.findall(request_text.lower()))
    scored = [
        (
            len(
                request_tokens
                & set(
                    _TOKEN.findall(
                        " ".join(
                            [str(entry.get("summary", "")), *entry.get("file_paths", [])]
                        ).lower()
                    )
                )
            ),
            entry,
        )
        for entry in entries
    ]
    scored.sort(key=lambda pair: (pair[0], pair[1].get("index", 0)), reverse=True)
    return scored


def _parse_json_object(content: str, required: tuple[str, ...]) -> dict[str, Any] | None:
    for candidate in (content, _JSON_SPAN.search(content)):
        if candidate is None:
            continue
        text = candidate if isinstance(candidate, str) else candidate.group(0)
        try:
            parsed = json.loads(text)
        except ValueError:
            continue
        if isinstance(parsed, dict) and all(key in parsed for key in required):
            return parsed
    return None
