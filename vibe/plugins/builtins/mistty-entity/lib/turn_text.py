"""The text one turn is read from. Stdlib only.

post_agent carries the finished turn's ``response_text``; ``transcript_path``
names the session's storage root when the harness sends it, and the durable
journal sits under its journal folder. The turn is the journal tail followed by
the reply, kept to the last LIMIT_CHARS from a line boundary: the end of a turn
is what a fact can still point at.
"""

from __future__ import annotations

from pathlib import Path

JOURNAL_CHARS = 4000
LIMIT_CHARS = 6000


def journal_files(transcript_path: str) -> list[Path]:
    """The journal files a transcript path names, oldest first."""
    if not transcript_path:
        return []
    path = Path(transcript_path).expanduser()
    if path.is_file():
        return [path]
    journal = path / "journal"
    if not journal.is_dir():
        return []
    return sorted(journal.glob("*.jsonl"))


def journal_tail(transcript_path: str, limit: int = JOURNAL_CHARS) -> str:
    """The last `limit` bytes of the newest journal file, cut at a line start."""
    files = journal_files(transcript_path)
    if not files or limit < 1:
        return ""
    path = files[-1]
    try:
        size = path.stat().st_size
        with path.open("rb") as handle:
            if size > limit:
                handle.seek(size - limit)
            data = handle.read()
    except OSError:
        return ""
    text = data.decode("utf-8", "replace")
    if size > limit:
        newline = text.find("\n")
        text = text[newline + 1 :] if newline != -1 else ""
    return text


def _cut_front(text: str, limit: int) -> str:
    """The last `limit` characters, starting at a line boundary when cut."""
    if len(text) <= limit:
        return text
    kept = text[-limit:]
    newline = kept.find("\n")
    return kept[newline + 1 :] if newline != -1 else kept


def turn_text(event: dict[str, object], limit: int = LIMIT_CHARS) -> str:
    """The turn's text: the journal tail, then the reply, bounded from the end."""
    reply = event.get("response_text")
    transcript = event.get("transcript_path")
    tail = journal_tail(transcript) if isinstance(transcript, str) else ""
    parts = [
        part.strip("\n") for part in (tail, reply if isinstance(reply, str) else "")
    ]
    joined = "\n\n".join(part for part in parts if part.strip())
    return _cut_front(joined, limit)
