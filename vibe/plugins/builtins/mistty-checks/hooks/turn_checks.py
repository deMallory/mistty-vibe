"""End-of-turn checks.

The turn keeps a small record of what it did: the files it changed, whether a
test command ran after them, and whether the last one failed. When the turn
is about to end, post_agent reads that record and the final answer, and sends
the turn back with the reason when the answer claims what the record denies.
The final answer is also read on its own: a message that announces an action
without reporting its result is sent back whatever the record says.

pre_agent resets the record, post_tool fills it, post_agent judges. Each call
is a fresh process, so the record lives in a file keyed by session. Vibe's
plugin data folder cannot hold it: since 3.2.0 ${PLUGIN_DATA} belongs to the
installed plugin, not to a session, so the record goes to the hub state root.

The record also holds the numbers and shas the answer cited beside the ones
the turn's tool input and output carried, the mutation line of a fix, a
causal sentence, the two read fields and the turn's ask count. The parsers
live in lib/claims.py and the journal counter in lib/journal.py, so the hook
keeps the decision and the record, and every shape has a row of its own.

A broken check must never block a turn: every error exits 0 with no output.
"""

from __future__ import annotations

from contextlib import suppress
from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import re
import sys
import time
import traceback
from typing import Any, NamedTuple, NewType

# Vibe digests the installed folder; a __pycache__ written into it breaks the pin.
sys.dont_write_bytecode = True

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_shared"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import claims
import config
import journal
from store_root import store_root
from vibe_hook import leaf_tool_name, parent_session_id, read_event, respond

SessionId = NewType("SessionId", str)


@dataclass
class Record:
    """What the turn did: its changes and test runs, and what it claimed beside them.

    The field order is the file's key order, and the JavaScript twin writes the
    same keys in the same order, so the two runtimes keep one record contract.
    """

    untested_edits: list[str] = field(default_factory=list[str])
    ran_tests: bool = False
    last_test_failed: bool = False
    retries: int = 0
    turn_started_at: int | None = None
    asks: int = 0
    claimed_numbers: list[str] = field(default_factory=list[str])
    claimed_shas: list[str] = field(default_factory=list[str])
    seen_numbers: list[str] = field(default_factory=list[str])
    seen_shas: list[str] = field(default_factory=list[str])
    mutation: dict[str, str] | None = None
    mutation_asked: bool = False
    read_bytes: int = 0
    reads_truncated: int = 0
    causal_claim: str | None = None
    causal_asked: bool = False
    reviewer_pass: bool = False


class TurnEvent(NamedTuple):
    """The event's fields, read once; nothing downstream touches the raw dict.

    name and tool_status stay `object`: the event may hold any JSON value,
    and the callers only compare them against a known string.
    """

    name: object
    session_id: SessionId | None
    tool: str | None
    tool_status: object
    tool_input: dict[str, object] | None
    tool_output: dict[str, object] | None
    response_text: str
    has_parent: bool


def parse_event(event: dict[str, Any]) -> TurnEvent:
    """The one read of the raw hook event: the checks take this from here on."""
    tool_input: dict[str, object] | None = event.get("tool_input")
    tool_output: dict[str, object] | None = event.get("tool_output")
    final_text = event.get("response_text")
    return TurnEvent(
        name=event.get("hook_event_name"),
        session_id=parse_session_id(event.get("session_id")),
        tool=leaf_tool_name(event),
        tool_status=event.get("tool_status"),
        tool_input=tool_input if isinstance(tool_input, dict) else None,
        tool_output=tool_output if isinstance(tool_output, dict) else None,
        response_text=final_text if isinstance(final_text, str) else "",
        has_parent=parent_session_id(event) is not None,
    )


# Vibe allows 3 retries per turn across every post_agent and post_llm hook.
# Two leaves one for whatever else the user installed. The five reasons share
# them: a turn that announces an action and cites a stray sha spends both on
# one round, and a reason already asked once this turn is not asked again.
MAX_RETRIES = 2

MUTATION_REASON = (
    "A fix claim needs its mutation record: break the fix, see the cited tests fail, "
    "revert, see them pass, and show the diff is back. Write one `mutation: "
    "broke=<cmd> red=<what you saw> revert=<sha> green=<what you saw> diff=<clean>` "
    "line, or say why the check cannot run."
)

CAUSAL_REASON = (
    "You flagged this causal claim: {sentence} "
    "Have the reviewer subagent check it (`task`, agent `reviewer`), then report its "
    "verdict, or drop the cause. That call asks for approval unless `reviewer` sits in "
    "`[tools.task] allowlist`."
)

# One send-back names a few tokens, not every number the answer carried.
MAX_NAMED_TOKENS = 5

TEST_COMMAND = re.compile(
    r"""(?x)(?:^|[\s;&|(/])(?:
        pytest | py\.test | tox | nox
      | python3?\s+-m\s+(?:pytest|unittest)
      | cargo\s+(?:test|nextest)
      | go\s+test
      | (?:npm|pnpm|yarn|bun)\s+(?:run\s+)?test
      | jest | vitest | mocha | playwright\s+test
      | (?:make|just)\s+test
      | mvn\s+(?:test|verify) | gradlew?\s+test
      | phpunit | rspec | dotnet\s+test | swift\s+test | mix\s+test | ctest
    )(?:$|[\s;&|)])"""
)

TESTS_PASS_CLAIM = re.compile(
    r"""(?ix)
        \btests?\s+(?:now\s+|all\s+|still\s+)?(?:pass|passes|passed|succeed|succeeds|succeeded)\b
      | \btests?\s+(?:are|were)\s+(?:all\s+|now\s+)?(?:passing|green)\b
      | \ball\s+green\b
      | \btests?\s+passent\b"""
)

# Present or future intent, in English and French. The verbs are listed so
# outcome reports ("I ran the tests") and offers ("Let me know if...") pass.
ACTION_ANNOUNCEMENT = re.compile(
    r"""(?ix)
        \bje\s+(?:lance|relance|démarre|exécute|vérifie|check(?:e|er)?|suis\s+en\s+train\s+de)\b
      | \bje\s+vais\s+(?:lancer|vérifier|checker|exécuter|tester)\b
      | \bi(?:'m|\s+am)\s+(?:running|launching|starting|checking)\b
      | \blet\s+me\s+(?:run|check|launch|start|look|grep|search|test)\b
      | \bi\s+will\s+(?:run|launch|check|start|test|fix|edit)\b
      | \bi(?:'m|\s+am)\s+about\s+to\s+(?:run|launch|check|start|test)\b
      | \bi(?:'m|\s+am)\s+going\s+to\s+(?:run|launch|check|start|test)\b
      | \blancement\s+de\b"""
)

# A progress note opening the last line ("Now the wiki page."). Read on the
# last line only: "now the build passes" inside a report is an outcome.
TRAILING_PROGRESS_NOTE = re.compile(
    r"""(?ix)
        ^\s*now,?\s+(?:the|to|for|on|onto|let\s+me|i'll)\b
      | ^\s*next,?\s+(?:the|let\s+me|i'll|up)\b"""
)

PROSE_EXTENSIONS = {"md", "mdx", "markdown", "txt", "rst", "adoc"}


def is_test_command(command: str) -> bool:
    return TEST_COMMAND.search(command) is not None


# A negation earlier in the same sentence turns the phrase into a denial.
NEGATION = re.compile(r"(?i)\b(?:not|never|didn't|wasn't|haven't|can't|cannot)\b")
SENTENCE_END = re.compile(r"[.!?\n]")


def is_quoted(before: str) -> bool:
    """Whether the phrase sits inside quotes or backticks opened in its sentence."""
    return (
        before.count('"') % 2 == 1
        or before.count("`") % 2 == 1
        or before.count("\u201c") > before.count("\u201d")
    )


def claims_tests_pass(text: str) -> bool:
    for match in TESTS_PASS_CLAIM.finditer(text):
        ends = [end.end() for end in SENTENCE_END.finditer(text, 0, match.start())]
        before = text[ends[-1] if ends else 0 : match.start()]
        if NEGATION.search(before) or is_quoted(before):
            continue
        return True
    return False


def announces_action(text: str) -> bool:
    if ACTION_ANNOUNCEMENT.search(text):
        return True
    lines = [line for line in text.splitlines() if line.strip()]
    return bool(lines) and TRAILING_PROGRESS_NOTE.search(lines[-1]) is not None


def needs_tests(path: str) -> bool:
    """Prose and pages under a docs folder need no test run; templates do."""
    _, dot, extension = path.rpartition(".")
    extension = extension.lower() if dot else ""
    if extension in PROSE_EXTENSIONS:
        return False
    if extension == "html":
        return not any(part.lower() == "docs" for part in re.split(r"[/\\]", path))
    return True


def record_tool(
    record: Record,
    tool: str,
    tool_input: dict[str, object],
    output: dict[str, object] | None,
) -> None:
    """Notes one tool call that ran. Calls made from inside a program never get here."""
    if tool in {"write_file", "edit"}:
        note_edit(record, tool_input.get("file_path") or tool_input.get("path"))
    elif tool in {"bash", "start"}:
        note_test_run(record, tool_input.get("command"), output)
    elif tool == "read_file":
        note_read(record, output)
    elif tool == "task":
        note_reviewer(record, tool_input)
    note_seen(record, [tool_input, output])


def note_read(record: Record, output: dict[str, object] | None) -> None:
    """The two read fields: the bytes of content, and how many results were cut short.

    The read result carries no byte total, only `was_truncated`, `num_lines` and
    `total_lines`, so the bytes counted are the content's own: a result without
    content counts zero.
    """
    if not isinstance(output, dict):
        return
    content = output.get("content")
    if isinstance(content, str):
        record.read_bytes += len(content.encode("utf-8"))
    if output.get("was_truncated") is True:
        record.reads_truncated += 1


def note_reviewer(record: Record, tool_input: dict[str, object]) -> None:
    """A `task` call that ran the reviewer subagent answers a flagged causal claim."""
    if tool_input.get("agent") == "reviewer":
        record.reviewer_pass = True


def note_seen(record: Record, parts: list[dict[str, object] | None]) -> None:
    """The numbers and shas this call carried, kept in the order they first appear."""
    texts = [json.dumps(part) for part in parts if isinstance(part, dict)]
    new_numbers, new_shas = claims.seen(texts)
    for token in new_numbers:
        if token not in record.seen_numbers:
            record.seen_numbers.append(token)
    for token in new_shas:
        if token not in record.seen_shas:
            record.seen_shas.append(token)
    del record.seen_numbers[claims.MAX_TOKENS :]
    del record.seen_shas[claims.MAX_TOKENS :]


def note_edit(record: Record, path: object) -> None:
    if (
        isinstance(path, str)
        and path
        and needs_tests(path)
        and path not in record.untested_edits
    ):
        record.untested_edits.append(path)


def note_test_run(
    record: Record, command: object, output: dict[str, object] | None
) -> None:
    if not isinstance(command, str) or not is_test_command(command):
        return
    record.ran_tests = True
    record.untested_edits = []
    record.last_test_failed = exit_code_failed(output)


def exit_code_failed(output: dict[str, object] | None) -> bool:
    # A process started in the background has no exit code yet.
    if not isinstance(output, dict):
        return False
    code = output.get("returncode")
    return isinstance(code, int) and code != 0


def missing_tokens(record: Record, final_text: str) -> list[str]:
    """The numbers and shas the answer cited that no tool input or output carried."""
    cited_numbers, cited_shas = claims.claimed(final_text)
    shown = {*record.seen_numbers, *record.seen_shas}
    missing = [token for token in [*cited_numbers, *cited_shas] if token not in shown]
    return missing[:MAX_NAMED_TOKENS]


def refusal(record: Record, final_text: str) -> str | None:
    """Why the turn may not end yet, or None when it may.

    Asking spends the question: the mutation and causal reasons flip their own
    asked flag on the record, so a second send-back in the same turn asks what
    it has not asked yet.
    """
    reasons: list[str] = []
    if announces_action(final_text):
        reasons.append(
            "Your last message announces an action but does not report its result. "
            "Run it and report the outcome, or state plainly that it was not run."
        )
    if claims_tests_pass(final_text):
        if not record.ran_tests:
            reasons.append(
                "You said the tests pass, but no test command ran in this turn. "
                "Run them and report what they show, or say plainly that they were not run."
            )
        elif record.last_test_failed:
            reasons.append(
                "You said the tests pass, but the last test command in this turn failed. "
                "Report the failure, or fix it and run the tests again."
            )
    if claims.claims_fix(final_text) and record.mutation is None:
        if not record.mutation_asked:
            reasons.append(MUTATION_REASON)
            record.mutation_asked = True
    reasons.extend(
        f"You cited {token}, and no tool input or output in this turn shows it. "
        "Cite the output it came from, or drop it."
        for token in missing_tokens(record, final_text)
    )
    sentence = claims.causal_claim(final_text)
    if sentence and not record.reviewer_pass and not record.causal_asked:
        reasons.append(CAUSAL_REASON.format(sentence=stopped(sentence)))
        record.causal_asked = True
    if record.untested_edits:
        files = ", ".join(sorted(record.untested_edits))
        reasons.append(
            f"These files changed after the last test run in this turn: {files}. "
            "Run the tests that cover them before you finish, or say why they cannot run."
        )
    return "\n\n".join(reasons) or None


def stopped(sentence: str) -> str:
    """The sentence with one end mark, so a reason that follows it never doubles it."""
    return sentence if sentence.endswith((".", "!", "?")) else f"{sentence}."


def sent_back(record: Record) -> None:
    """The files named once are not named again: a model that cannot run the
    tests says why once, and the turn ends.
    """
    record.retries += 1
    record.untested_edits = []


def parse_session_id(raw: object) -> SessionId | None:
    """The event's session id, or None when the event carries none."""
    if isinstance(raw, str) and raw:
        return SessionId(raw)
    return None


def record_path(session_id: SessionId) -> Path:
    """The record file, under the one home every surface of the plugin resolves."""
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", session_id)
    return store_root("checks") / f"{safe}.json"


# The keys the record file carries, in the order it writes them. The
# JavaScript twin keeps the same list, so one file reads the same in both.
_RECORD_FIELDS = (
    "untested_edits",
    "ran_tests",
    "last_test_failed",
    "retries",
    "turn_started_at",
    "asks",
    "claimed_numbers",
    "claimed_shas",
    "seen_numbers",
    "seen_shas",
    "mutation",
    "mutation_asked",
    "read_bytes",
    "reads_truncated",
    "causal_claim",
    "causal_asked",
    "reviewer_pass",
)


def load(path: Path) -> Record:
    """The saved record, taking over any key the file holds as it stands."""
    record = Record()
    try:
        saved = json.loads(path.read_text())
    except (OSError, ValueError):
        return record
    if isinstance(saved, dict):
        for key in _RECORD_FIELDS:
            if key in saved:
                setattr(record, key, saved[key])
    return record


def save(path: Path, record: Record) -> None:
    with suppress(OSError):
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(record)))
        tmp.replace(path)
    prune_stale(path.parent, path)


STALE_SECONDS = 30 * 24 * 3600


def prune_stale(folder: Path, keep: Path) -> None:
    """One file per session would grow forever: drop those untouched for 30 days."""
    cutoff = time.time() - STALE_SECONDS
    for old in folder.glob("*.json"):
        with suppress(OSError):
            if old != keep and old.stat().st_mtime < cutoff:
                old.unlink()


def now_ms() -> int:
    """The clock a turn starts on; MISTTY_CHECKS_NOW_MS pins it, so a replay is exact."""
    raw = os.environ.get("MISTTY_CHECKS_NOW_MS", "")
    return int(raw) if raw.isdigit() else int(time.time() * 1000)


def fresh_record() -> Record:
    """The record a new turn starts with: every count per turn, and the clock."""
    return Record(turn_started_at=now_ms())


def main() -> None:
    if not config.enabled(store_root(config.STORE_NAME)):
        return
    event = parse_event(read_event())
    if event.session_id is None:
        return
    path = record_path(event.session_id)
    if event.name == "pre_agent":
        save(path, fresh_record())
    elif event.name == "post_tool":
        note_tool_call(event, path)
    elif event.name == "post_agent":
        consider_send_back(event, path)


def note_tool_call(event: TurnEvent, path: Path) -> None:
    if (
        not event.tool
        or event.tool_status != "success"
        or not isinstance(event.tool_input, dict)
    ):
        return
    record = load(path)
    record_tool(record, event.tool, event.tool_input, event.tool_output)
    save(path, record)


def consider_send_back(event: TurnEvent, path: Path) -> None:
    # A child's retry replaces the report its parent receives.
    if event.has_parent:
        return
    record = load(path)
    note_answer(record, event.response_text)
    record.asks = journal.asks_since(str(event.session_id), record.turn_started_at)
    if record.retries < MAX_RETRIES:
        reason = refusal(record, event.response_text)
        if reason:
            sent_back(record)
            save(path, record)
            respond({"decision": "deny", "reason": reason})
            return
    save(path, record)


def note_answer(record: Record, final_text: str) -> None:
    """What one final answer claims: the numbers, the shas, the fix and the cause."""
    record.claimed_numbers, record.claimed_shas = claims.claimed(final_text)
    record.mutation = claims.mutation_line(final_text)
    record.causal_claim = claims.causal_claim(final_text)


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001 - a check must never block a turn
        traceback.print_exc(file=sys.stderr)
