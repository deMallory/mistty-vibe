"""Read the session transcript that ``transcript_path`` points at. Stdlib only.

In 3.1.5 ``transcript_path`` is the session's storage root: the harness keeps
its durable journal under ``journal/<sequence>.jsonl``, and projection records
carry the public history (message entries with role and text blocks). Token
counts are estimated from the transcript's bytes; there is no exact count.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

# Rough chars-per-token for prose and code; the estimate only gates the
# threshold, it never feeds a real context window.
CHARS_PER_TOKEN = 4


def _journal_files(transcript_path: str) -> list[Path]:
    if not transcript_path:
        return []
    path = Path(transcript_path).expanduser()
    if path.is_file():
        return [path]
    journal = path / "journal"
    if journal.is_dir():
        return sorted(journal.glob("*.jsonl"))
    return []


def _block_parts(block: Any, role: str, found: list[tuple[str, str, str]]) -> None:
    if not isinstance(block, dict):
        return
    text = block.get("text")
    if isinstance(text, str) and text.strip():
        found.append((role, text, ""))
    calls = block.get("tool_calls")
    if not isinstance(calls, list):
        return
    for call in calls:
        function = call.get("function") if isinstance(call, dict) else None
        name = function.get("name") if isinstance(function, dict) else None
        if isinstance(name, str) and name:
            found.append((role, "", f"[calls {name}]"))


def _message_blocks(node: Any, found: list[tuple[str, str, str]]) -> None:
    """Collect (role, text, tool marker) triples from any nested message dict."""
    if isinstance(node, dict):
        if node.get("type") == "message" and isinstance(node.get("content"), list):
            role = node.get("role")
            role_text = role if isinstance(role, str) else ""
            for block in node["content"]:
                _block_parts(block, role_text, found)
        for value in node.values():
            _message_blocks(value, found)
    elif isinstance(node, list):
        for item in node:
            _message_blocks(item, found)


def transcript_messages(transcript_path: str) -> list[tuple[str, str, str]]:
    """Every (role, text, tool marker) the journal's messages hold, in order."""
    found: list[tuple[str, str, str]] = []
    for journal in _journal_files(transcript_path):
        try:
            lines = journal.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except ValueError:
                continue
            _message_blocks(record, found)
    return found


def estimate_tokens(transcript_path: str) -> int:
    """The estimated history size: transcript bytes over chars per token."""
    size = sum(
        len((text or marker).encode("utf-8"))
        for _, text, marker in transcript_messages(transcript_path)
    )
    return size // CHARS_PER_TOKEN if size else 0


def _render(messages: list[tuple[str, str, str]]) -> str:
    blocks: list[str] = []
    for role, text, marker in messages:
        if role == "system":
            continue
        parts = [part for part in (text.strip(), marker) if part]
        if parts:
            blocks.append(f"### {role or 'message'}\n" + "\n".join(parts))
    return "\n\n".join(blocks)


def turn_transcript(transcript_path: str, response_text: str) -> str:
    """The current turn's transcript: from the last user message on, plus the
    final answer (the journal records it only after the post_agent hooks ran).
    """
    messages = transcript_messages(transcript_path)
    start = 0
    for index, (role, _, _) in enumerate(messages):
        if role == "user":
            start = index
    turn = messages[start:]
    if response_text.strip():
        turn = [*turn, ("assistant", response_text, "")]
    return _render(turn)


def cut_middle(transcript: str, max_bytes: int) -> str:
    """Cut on bytes so a turn too big for the ledger model keeps its head and
    tail; "ignore" drops a character split at either edge.
    """
    marker = "\n\n[... middle of the turn cut to fit the ledger model ...]\n\n"
    data = transcript.encode("utf-8")
    kept = max(max_bytes - len(marker.encode("utf-8")), 0)
    head = kept // 2
    tail = kept - head
    return (
        data[:head].decode("utf-8", errors="ignore")
        + marker
        + data[len(data) - tail :].decode("utf-8", errors="ignore")
    )
