"""The memory store, its dedup ladder and its recall ranking. Stdlib only.

A port of the 2.x memory module to a Vibe 3.1.4 plugin. A record
is one fact, keyed `type/scope/subject`. The store is an append-only JSONL
log: a change appends a new snapshot of the record, and reads fold the log to
the latest snapshot per `content_hash`. Nothing deletes a line.

Repo-scoped records live under `<VIBE_HOME>/mistty-hub/memory/<repo-hash>/`, the
hash taken on the main checkout so every worktree of one repo shares them.
Global records live under `<VIBE_HOME>/mistty-hub/memory/global/`.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
import hashlib
import json
import math
from operator import attrgetter, itemgetter
import os
from pathlib import Path
import re
from typing import Any, NamedTuple

TYPES = ("rule", "preference", "correction", "decision", "project_fact", "reference")
SCOPES = ("repo", "global")


class Status(StrEnum):
    """A record's life state in the fold."""

    CURRENT = "current"
    SUPERSEDED = "superseded"
    CONTESTED = "contested"


class Verdict(StrEnum):
    """What the ladder decided about a candidate."""

    NEW = "new"
    RESIGHTING = "resighting"
    CLOSED = "closed"


CURRENT, SUPERSEDED, CONTESTED = Status.CURRENT, Status.SUPERSEDED, Status.CONTESTED
NEW, RESIGHTING, CLOSED = Verdict.NEW, Verdict.RESIGHTING, Verdict.CLOSED

RECORDS_FILE = "records.jsonl"
GLOBAL_DIR = "global"
SESSIONS_DIR = "sessions"

RESIGHTING_JACCARD = 0.9
CONTESTED_JACCARD = 0.7
# Below this many distinct words the Jaccard of two statements says little.
MIN_WORDS = 4

RECALL_CAP = 8
RECALL_CHAR_BUDGET = 6_000
RECALL_HEADER = "Records from Mistty memory that match this message, best match first:"
BM25_K1 = 1.2
BM25_B = 0.75

_HASH_CHARS = 16
_SUBJECT = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_WORD = re.compile(r"[^\W_]+")
_GITDIR = "gitdir:"

# A word only one side has that flips the meaning. The lone "t" is what
# normalize leaves of "don't".
_NEGATIONS = frozenset({"not", "never", "no", "none", "nor", "without", "cannot", "t", "always"})
_NUMBER_WORDS = frozenset(
    "zero one two three four five six seven eight nine ten eleven twelve "
    "thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty "
    "thirty forty fifty sixty seventy eighty ninety hundred thousand".split()
)
# Recall ranks on content words only: "the" in a prompt matches every record.
_STOPWORDS = frozenset(
    "a an and are as at be but by can do does for from has have how i if in "
    "into is it its me my of on or our so that the their them then there these "
    "this to us was we what when where which who why will with you your".split()
)


class RecordError(ValueError):
    """A record the store refuses to build: bad type, scope or subject."""


def record_int(record: dict[str, Any], key: str, default: int) -> int:
    """A stored counter, read once: a bad stored value is raised, never quietly folded."""
    try:
        return int(record[key])
    except KeyError:
        return default
    except (TypeError, ValueError) as error:
        raise RecordError(f"{key} stored on {record.get('key', '?')} is not a counter: {record[key]!r}") from error


def today() -> str:
    return datetime.now(tz=UTC).date().isoformat()


def normalize(statement: str) -> str:
    return " ".join(_WORD.findall(statement.lower()))


def _sha16(text: str) -> str:
    """The one digest of the store: sha256, sixteen hex chars, pinned by the tests."""
    return hashlib.sha256(text.encode()).hexdigest()[:_HASH_CHARS]


def fingerprint(statement: str) -> str:
    return _sha16(normalize(statement))


def content_hash(key: str, statement: str) -> str:
    normalized = " ".join(statement.lower().split())
    return _sha16(f"{key}\n{normalized}")


def words(statement: str) -> frozenset[str]:
    return frozenset(normalize(statement).split())


def jaccard(left: frozenset[str], right: frozenset[str]) -> float:
    if not left or not right:
        return 0.0
    return len(left & right) / len(left | right)


def flips(left: str, right: str) -> bool:
    """A negation one side lacks, or a number on each side the other lacks."""
    left_words, right_words = words(left), words(right)
    if any(w in _NEGATIONS for w in left_words ^ right_words):
        return True
    return any(map(_is_number, left_words - right_words)) and any(
        map(_is_number, right_words - left_words)
    )


def _is_number(word: str) -> bool:
    return word in _NUMBER_WORDS or any(c.isdigit() for c in word)


def make_record(
    *,
    type_: str,
    scope: str,
    subject: str,
    statement: str,
    why: str = "",
    how_to_apply: str = "",
    origin: str = "cli",
    at: str | None = None,
) -> dict[str, Any]:
    if type_ not in TYPES:
        raise RecordError(f"type must be one of {', '.join(TYPES)}")
    if scope not in SCOPES:
        raise RecordError(f"scope must be one of {', '.join(SCOPES)}")
    if not _SUBJECT.match(subject):
        raise RecordError(f"subject is not a kebab-case slug: {subject!r}")
    if not statement.strip():
        raise RecordError("statement is empty")
    key = f"{type_}/{scope}/{subject}"
    day = at or today()
    return {
        "key": key,
        "type": type_,
        "scope": scope,
        "subject": subject,
        "statement": statement.strip(),
        "why": why.strip(),
        "how_to_apply": how_to_apply.strip(),
        "status": CURRENT,
        "valid_from": day,
        "valid_to": None,
        "superseded_by": None,
        "contested_with": None,
        "content_hash": content_hash(key, statement.strip()),
        "source": {"origin": origin},
        "seen_count": 1,
        "last_seen": day,
    }


def vibe_home() -> Path:
    return Path(os.environ.get("VIBE_HOME") or Path.home() / ".vibe").expanduser()


def memory_root() -> Path:
    return vibe_home() / "mistty-hub" / "memory"


def repo_root(cwd: Path) -> Path:
    """The nearest directory holding `.git`, else `cwd` itself."""
    resolved = cwd.expanduser().resolve()
    for directory in (resolved, *resolved.parents):
        if (directory / ".git").exists():
            return directory
    return resolved


def main_checkout(root: Path) -> Path:
    """The checkout a linked worktree was added from, else the path itself."""
    dot_git = root / ".git"
    if not dot_git.is_file():
        return root
    pointer = dot_git.read_text(encoding="utf-8").strip()
    if not pointer.startswith(_GITDIR):
        return root
    gitdir = Path(pointer[len(_GITDIR) :].strip())
    if not gitdir.is_absolute():
        gitdir = root / gitdir
    gitdir = gitdir.resolve()
    if gitdir.parent.name != "worktrees" or gitdir.parent.parent.name != ".git":
        return root
    return gitdir.parent.parent.parent


def repo_hash(cwd: Path) -> str:
    resolved = str(main_checkout(repo_root(cwd)))
    return hashlib.sha256(resolved.encode()).hexdigest()[:_HASH_CHARS]


class Store:
    """One append-only log, folded to the latest snapshot per record."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.path = directory / RECORDS_FILE

    @classmethod
    def for_scope(cls, scope: str, cwd: Path) -> Store:
        name = GLOBAL_DIR if scope == "global" else repo_hash(cwd)
        return cls(memory_root() / name)

    def put(self, record: dict[str, Any]) -> None:
        self.directory.mkdir(parents=True, mode=0o700, exist_ok=True)
        fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with open(fd, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    def records(self) -> list[dict[str, Any]]:
        try:
            # Not splitlines: it also breaks on U+2028, which JSON keeps raw.
            lines = self.path.read_text(encoding="utf-8").split("\n")
        except OSError:
            return []
        latest: dict[str, dict[str, Any]] = {}
        for line in lines:
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if isinstance(record, dict) and isinstance(record.get("content_hash"), str):
                latest[record["content_hash"]] = record
        return list(latest.values())

    def live(self) -> list[dict[str, Any]]:
        return [r for r in self.records() if r.get("status") != SUPERSEDED]

    def current(self) -> list[dict[str, Any]]:
        return [r for r in self.records() if r.get("status") == CURRENT]

    def admit(self, candidate: dict[str, Any], *, at: str | None = None) -> tuple[str, dict[str, Any] | None]:
        """Run the ladder on `candidate`, write what it decided, return the verdict and match."""
        records = self.records()
        for record in records:
            if _closed_for_good(record) and (
                record["key"] == candidate["key"]
                or record["content_hash"] == candidate["content_hash"]
            ):
                return CLOSED, record
        verdict, match = decide(candidate, [r for r in records if r.get("status") != SUPERSEDED])
        if verdict == NEW:
            self.put(candidate)
        elif verdict == RESIGHTING and match is not None:
            match["seen_count"] = record_int(match, "seen_count", 1) + 1
            match["last_seen"] = max(at or candidate["last_seen"], match.get("last_seen", ""))
            self.put(match)
        elif match is not None:
            self.put({**candidate, "status": CONTESTED, "contested_with": match["content_hash"]})
        return verdict, match

    def forget(self, ref: str, *, at: str | None = None) -> list[dict[str, Any]]:
        """Close every live record whose key or content hash is `ref`, with no successor."""
        closed = []
        for record in self.live():
            if ref in (record["key"], record["content_hash"]):
                shut = {**record, "status": SUPERSEDED, "valid_to": at or today(), "superseded_by": None}
                self.put(shut)
                closed.append(shut)
        return closed


def _closed_for_good(record: dict[str, Any]) -> bool:
    return record.get("status") == SUPERSEDED and not record.get("superseded_by")


def _twin(candidate: dict[str, Any], ordered: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Tiers 1 and 2: a live record with the same key, or the same fingerprint."""
    for record in ordered:
        if record["key"] == candidate["key"]:
            return record
    stamp = fingerprint(candidate["statement"])
    for record in ordered:
        if fingerprint(record["statement"]) == stamp:
            return record
    return None


def _best_jaccard(mine: frozenset[str], ordered: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, float]:
    """Tier 3's shortlist: the closest live record by Jaccard, and its score."""
    best, best_score = None, 0.0
    # Every live record is compared: exact where 2.x shortlisted with MinHash.
    for record in sorted(ordered, key=itemgetter("content_hash")):
        theirs = words(record["statement"])
        if len(theirs) < MIN_WORDS:
            continue
        score = jaccard(mine, theirs)
        if score > best_score:
            best, best_score = record, score
    return best, best_score


def decide(candidate: dict[str, Any], live: list[dict[str, Any]]) -> tuple[str, dict[str, Any] | None]:
    """Tiers 1 to 3 of the 2.x ladder. A current record outranks a contested one."""
    ordered = sorted(live, key=lambda r: r.get("status") != CURRENT)
    twin = _twin(candidate, ordered)
    if twin is not None:
        return RESIGHTING, twin
    mine = words(candidate["statement"])
    if len(mine) < MIN_WORDS:
        return NEW, None
    best, best_score = _best_jaccard(mine, ordered)
    if best is None:
        return NEW, None
    if best_score >= RESIGHTING_JACCARD and not flips(candidate["statement"], best["statement"]):
        return RESIGHTING, best
    if best_score >= CONTESTED_JACCARD:
        return CONTESTED, best
    return NEW, None


def terms(text: str) -> list[str]:
    """Content words, folded so "tests" meets "test"."""
    out = []
    for word in normalize(text).split():
        if word in _STOPWORDS or len(word) < 2:
            continue
        if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        out.append(word)
    return out


def _document(record: dict[str, Any]) -> list[str]:
    return terms(" ".join([record.get("subject", "").replace("-", " "), record["statement"], record.get("why", ""), record.get("how_to_apply", "")]))


class _Scored(NamedTuple):
    """One ranked record: every tie break is a named field, insertion order included."""

    score: float
    seen_count: int
    last_seen: str
    insertion_order: int
    record: dict[str, Any]


def rank(prompt: str, records: list[dict[str, Any]]) -> list[tuple[float, dict[str, Any]]]:
    """BM25 of each record against the prompt; records that share no term are dropped."""
    query = set(terms(prompt))
    if not query or not records:
        return []
    docs = [_document(r) for r in records]
    count = len(docs)
    average = sum(map(len, docs)) / count or 1.0
    frequency = {t: sum(1 for d in docs if t in d) for t in query}
    scored: list[_Scored] = []
    for insertion_order, (record, doc) in enumerate(zip(records, docs)):
        score = 0.0
        for term in query:
            tf = doc.count(term)
            if not tf:
                continue
            idf = math.log(1 + (count - frequency[term] + 0.5) / (frequency[term] + 0.5))
            score += idf * tf * (BM25_K1 + 1) / (tf + BM25_K1 * (1 - BM25_B + BM25_B * len(doc) / average))
        if score > 0:
            scored.append(
                _Scored(score, record_int(record, "seen_count", 1), record.get("last_seen", ""), insertion_order, record)
            )
    scored.sort(key=attrgetter("score", "seen_count", "last_seen", "insertion_order"), reverse=True)
    return [(ranked.score, ranked.record) for ranked in scored]


def entry(record: dict[str, Any]) -> str:
    line = f"- {record['statement']}"
    if record.get("how_to_apply"):
        line += f"\n  How to apply: {record['how_to_apply']}"
    return line


def recall_text(prompt: str, records: list[dict[str, Any]], skip: set[str]) -> tuple[str | None, list[str]]:
    """The context block for `prompt` and the hashes it holds, inside the caps."""
    kept: list[dict[str, Any]] = []
    chars = len(RECALL_HEADER)
    for _, record in rank(prompt, records):
        if record["content_hash"] in skip:
            continue
        if len(kept) == RECALL_CAP:
            break
        text = entry(record)
        if chars + len(text) + 1 > RECALL_CHAR_BUDGET:
            continue
        kept.append(record)
        chars += len(text) + 1
    if not kept:
        return None, []
    return "\n".join([RECALL_HEADER, *map(entry, kept)]), [r["content_hash"] for r in kept]


_LINK = re.compile(r"^\[([^\]]+)\]\([^)]*\)\s*")
# A hook after the link: an em dash, an en dash, a spaced hyphen or a colon.
_HOOK_SEPARATOR = re.compile(r"^(?:—|–|-|:)\s*")


def index_lines(text: str) -> list[str]:
    """The statements of a markdown index: one per top-level `- ` line, outside fences."""
    out, fenced = [], False
    for line in text.split("\n"):
        if line.lstrip().startswith("```"):
            fenced = not fenced
            continue
        if fenced or not line.startswith("- "):
            continue
        body = line[2:].strip().replace("**", "")
        if link := _LINK.match(body):
            title, hook = link.group(1).strip(), _HOOK_SEPARATOR.sub("", body[link.end():]).strip()
            body = f"{title}: {hook}" if hook else title
        if body:
            out.append(body)
    return out


def subject_for(statement: str) -> str:
    """The first five words as a slug, then the statement's fingerprint: one subject per fact."""
    head = "-".join(normalize(statement.split(":", 1)[0]).split()[:5])
    head = re.sub(r"[^a-z0-9-]", "", head).strip("-")
    tail = fingerprint(statement)[:8]
    return f"{head}-{tail}" if head else f"item-{tail}"


def preview(candidates: list[dict[str, Any]], existing: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any], dict[str, Any] | None]]:
    """What `admit` would decide for each candidate in turn, writing nothing."""
    closed = [r for r in existing if _closed_for_good(r)]
    live = [r for r in existing if r.get("status") != SUPERSEDED]
    out: list[tuple[str, dict[str, Any], dict[str, Any] | None]] = []
    for candidate in candidates:
        gone = next((r for r in closed if candidate["key"] == r["key"] or candidate["content_hash"] == r["content_hash"]), None)
        if gone is not None:
            out.append((CLOSED, candidate, gone))
            continue
        verdict, match = decide(candidate, live)
        if verdict == NEW:
            live.append(candidate)
        elif verdict == CONTESTED and match is not None:
            live.append({**candidate, "status": CONTESTED, "contested_with": match["content_hash"]})
        out.append((verdict, candidate, match))
    return out
