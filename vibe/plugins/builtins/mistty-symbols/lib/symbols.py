"""Search Python and Rust symbols by name, outline a file or package, and ask a
language server for a Python or Rust name's definition, references, callers and
callees.

Ported from 2.x `vibe/core/tools/builtins/symbols.py`. Dropped with 2.x: tool UI
metadata, telemetry, the permission machinery (an MCP tool carries its own
contract) and the legacy key/value field rendering. The wording a model reads,
including every refusal sentence, is the 2.x text.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
import os
from pathlib import Path, PurePath
import tokenize
from typing import Any, Literal

from indexer import CallSite, FileEvents, PythonIndex, SymbolEntry, SymbolKind
from nav import LspLocation, LspRow, NavAnswer, NavServer, replaced_location

SymbolsAction = Literal[
    "search", "outline", "definition", "references", "callers", "callees"
]
SymbolsLanguage = Literal["python", "rust"]
SymbolsStatus = Literal[
    "ok",
    "ambiguous",
    "not_found",
    "indexing",
    "server_missing",
    "needs_fetch",
    "unavailable",
]

# What a settled call shows when it has no answer to count. The model reads the text.
SYMBOLS_STATUS_WORDS: dict[SymbolsStatus, str] = {
    "ambiguous": "Ambiguous",
    "not_found": "Not found",
    "indexing": "Still indexing",
    "server_missing": "No server",
    "needs_fetch": "Needs fetch",
    "unavailable": "Unavailable",
}

DEFAULT_SENSITIVE_PATTERNS: list[str] = [
    "**/.env",
    "**/.env.*",
    "**/.env~",
    "**/.envrc",
    "**/.envrc.*",
    "**/.envrc~",
]
DEFAULT_MAX_OUTPUT_BYTES = 32_000
DEFAULT_MAX_ENTRIES = 50
MAX_ENTRY_LIMIT = 500

# A SymbolEntry for search and outline. An LspRow for the language server actions,
# with the wire's 0-based lines and with its file rewritten the way a SymbolEntry's is.
SymbolRow = SymbolEntry | LspRow

_RUST_SUFFIX = ".rs"
_LANGUAGES: dict[str, SymbolsLanguage] = {
    ".py": "python",
    ".pyi": "python",
    _RUST_SUFFIX: "rust",
}
_NAV_SUFFIXES = frozenset(_LANGUAGES)
_CLASS_KINDS = frozenset({SymbolKind.CLASS, SymbolKind.DATACLASS, SymbolKind.PORT})
_MODULE_CALLER = "<module>"
_INDEXING_TEXT = "The language server is still indexing. Try again in a few seconds."
_SERVER_MISSING_TEXT = (
    "pyright-langserver is not installed or did not start. Install it with "
    "`npm install -g pyright`, or set the python_server_command setting of the "
    "mistty-symbols plugin."
)
_RUST_SERVER_MISSING_TEXT = (
    "rust-analyzer is not installed or did not start. Install it with "
    "`rustup component add rust-analyzer`, or set the rust_server_command setting "
    "of the mistty-symbols plugin."
)
_NEEDS_FETCH_TEXT = "Run `cargo fetch` in the workspace; rust-analyzer runs offline."
_PARTIAL_NOTE = "The language server reports problems here: results can be partial."
_PARTIAL_EMPTY_NOTE = (
    "The language server reports problems here: an empty list is not proof that "
    "none exists."
)
_UNAVAILABLE_TEXT: dict[str, str] = {
    "cache_in_root": (
        "rust-analyzer keeps its build files in the user cache, and this session's "
        "root holds that cache. Start the session in the project."
    ),
    "daemon_failed": "vibe-lsp could not be reached.",
    "no_cargo_root": "No Cargo.toml holds this file inside the session's root.",
    "no_sandbox": "No sandbox can hold a language server on this machine.",
    "not_built": (
        "The vibe-lsp host is not installed: the plugin ships it as a prebuilt "
        "binary per platform, and this install is missing it. The orchestrator "
        "pins it the way vibe-rs is pinned; it is never built on first run."
    ),
    "queue_full": "The language server is busy. Try again in a few seconds.",
    "server_failed": "The language server failed.",
    "workspace_failed": (
        "rust-analyzer could not load this workspace. Use `search` or `grep`."
    ),
    "server_in_workspace": (
        "The language server binary sits inside a workspace, so it was not started."
    ),
    "socket_path_too_long": "The vibe-lsp socket path under the Vibe home is too long.",
    "toolchain_refused": (
        "A rust-toolchain file here names a toolchain by path or does not parse, "
        "so rust-analyzer was not started."
    ),
}


class SymbolsError(Exception):
    """A refused call: the argument text a model reads."""


@dataclass(frozen=True, slots=True)
class SymbolsArgs:
    """The 2.x symbols tool argument shape, unchanged."""

    action: SymbolsAction
    name: str = ""
    path: str = "."
    line: int | None = None
    exact: bool = False
    max_entries: int = DEFAULT_MAX_ENTRIES

    @classmethod
    def from_arguments(cls, arguments: dict[str, Any]) -> SymbolsArgs:
        action = arguments.get("action")
        if action not in {
            "search",
            "outline",
            "definition",
            "references",
            "callers",
            "callees",
        }:
            raise SymbolsError(
                "symbols needs one action: search, outline, definition, references,"
                " callers or callees."
            )
        name = arguments.get("name", "")
        if not isinstance(name, str):
            raise SymbolsError("symbols needs a string in `name`.")
        path = arguments.get("path", ".")
        if not isinstance(path, str) or not path:
            raise SymbolsError("symbols needs a string in `path`.")
        line = arguments.get("line")
        if line is not None and (isinstance(line, bool) or not isinstance(line, int)):
            raise SymbolsError("symbols needs a 1-based integer line in `line`.")
        exact = arguments.get("exact", False)
        if not isinstance(exact, bool):
            raise SymbolsError("symbols needs a boolean in `exact`.")
        max_entries = arguments.get("max_entries", DEFAULT_MAX_ENTRIES)
        if isinstance(max_entries, bool) or not isinstance(max_entries, int):
            raise SymbolsError("symbols needs an integer in `max_entries`.")
        if not 1 <= max_entries <= MAX_ENTRY_LIMIT:
            raise SymbolsError(f"max_entries must be between 1 and {MAX_ENTRY_LIMIT}.")
        return cls(
            action=action,  # type: ignore[arg-type]
            name=name,
            path=path,
            line=line,
            exact=exact,
            max_entries=max_entries,
        )


@dataclass(frozen=True, slots=True)
class SymbolsResult:
    action: str
    status: SymbolsStatus
    row_count: int
    was_truncated: bool
    text: str
    rows: tuple[SymbolRow, ...] = ()
    language: SymbolsLanguage | None = None

    def about(self, file: Path) -> SymbolsResult:
        """Name the language of the file this call was about, when it has one."""
        return replace(self, language=_LANGUAGES.get(file.suffix))

    def rows_as_json(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for row in self.rows:
            if isinstance(row, SymbolEntry):
                out.append({
                    "kind": str(row.kind),
                    "name": row.name,
                    "qualname": row.qualname,
                    "file": row.file,
                    "line": row.line,
                    "column": row.column,
                    "signature": row.signature,
                    "doc_summary": row.doc_summary,
                    "decorators": list(row.decorators),
                })
            else:
                out.append(row.as_dict())
        return out

    def to_json(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "status": self.status,
            "row_count": self.row_count,
            "was_truncated": self.was_truncated,
            "text": self.text,
            "language": self.language,
            "rows": self.rows_as_json(),
        }


def settled_wording(
    action: str, status: SymbolsStatus, row_count: int, was_truncated: bool
) -> tuple[str, str]:
    """The verb and message of a settled call. Zero rows is an answer only on ok."""
    if status != "ok":
        return "", SYMBOLS_STATUS_WORDS[status]
    word = "row" if row_count == 1 else "rows"
    suffix = " (truncated)" if was_truncated else ""
    verb = "Outlined" if action == "outline" else "Found"
    return verb, f"{row_count} {word}{suffix}"


def not_built_result(args: SymbolsArgs) -> SymbolsResult:
    """The host-missing refusal, answered before any indexing starts."""
    return _status_result(args, "unavailable", _UNAVAILABLE_TEXT["not_built"])


def run_symbols(
    index: PythonIndex,
    args: SymbolsArgs,
    *,
    sensitive_patterns: list[str],
    max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
    cwd: Path | None = None,
) -> SymbolsResult:
    """Answer one call from a refreshed index. The caller holds the index lock.

    ``cwd`` is where the caller's relative paths start, when the index sits
    elsewhere: the path argument resolves from it, and so must every row.
    """
    if args.action == "search" and not args.name.strip():
        raise SymbolsError("search needs a name.")
    base = cwd or index.root
    scope = resolve_tool_path(args.path, base)
    if not scope.exists():
        raise SymbolsError(f"Path does not exist: {args.path}")

    if args.action == "search":
        entries = [
            entry
            for entry in index.find(args.name, exact=args.exact)
            if (index.root / entry.file).resolve().is_relative_to(scope)
        ]
        header = f"symbols matching {args.name} under {args.path}"
        missing = f"No symbol named {args.name} under {args.path}"
    elif args.action == "outline":
        entries = [entry for fi in index.list_api(scope) for entry in fi.symbols]
        header = f"outline of {args.path}"
        missing = f"No symbols under {args.path}"
    else:
        raise SymbolsError(f"{args.action} is not answered by the index alone.")
    entries = _drop_sensitive(entries, index.root, sensitive_patterns)

    if not entries:
        return SymbolsResult(
            action=args.action,
            status="not_found",
            row_count=0,
            was_truncated=False,
            text=missing,
        )

    total = len(entries)
    rows = _rows_from(base, entries[: args.max_entries], index.root)
    blocks = [(f"{row.file}:", _row_line(row)) for row in rows]
    text, shown = _render(f"{header}, {total} rows", blocks, total, max_output_bytes)
    return SymbolsResult(
        action=args.action,
        status="ok",
        row_count=len(rows),
        was_truncated=shown < total,
        text=text,
        rows=tuple(rows),
    )


@dataclass(frozen=True, slots=True)
class _NavTarget:
    """The position a server is asked about. ``entry`` is None for a use site."""

    file: Path
    line: int
    column: int
    entry: SymbolEntry | None = None


@dataclass(frozen=True, slots=True)
class _NavQuery:
    server: NavServer
    target: _NavTarget
    events: FileEvents


def answer_navigation(
    index: PythonIndex,
    args: SymbolsArgs,
    *,
    port: Any,
    sensitive_patterns: list[str],
    max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
    cwd: Path | None = None,
    avoid: Sequence[Path] = (),
) -> SymbolsResult:
    """Ask a language server. No index lock is held while it answers.

    Every failure answers with fixed text: nothing a server wrote reaches the
    model but the paths and lines of its rows.
    """
    base = cwd or index.root
    locate = _locator(index, args, sensitive_patterns, max_output_bytes, base)

    # The index goes first, scoped: a call reads only the files its answer can
    # come from, and the definition use site needs no index at all (locate()
    # tokenizes the file). The full build runs in the background or on demand.
    # The lock drops before locate(): _resolved_definition takes it again for
    # its own find, and threading.Lock is not reentrant.
    if args.action != "definition":
        with index.lock:
            index.ensure_scope(resolve_tool_path(args.path, base))
    target = locate()
    if isinstance(target, SymbolsResult):
        return target.about(Path(args.path))
    server = port.prepare(index.root, index, avoid=avoid, file=target.file)
    if isinstance(server, NavAnswer):
        return _status_result(
            args, server.status, _nav_text(server, target.file)
        ).about(target.file)
    with index.lock:
        events = _events_for(index, server)
    answer = port.query(
        server,
        kind={
            "definition": "definition",
            "references": "references",
            "callers": "incoming",
            "callees": "outgoing",
        }[args.action],
        file=target.file,
        line=target.line,
        column=target.column,
        events=events,
        source=index,
    )
    if answer.status != "ok":
        return _status_result(
            args, answer.status, _nav_text(answer, target.file)
        ).about(target.file)
    reply = _ReplyFacts(index, sensitive_patterns, base)
    file = target.file
    if target.entry is None:
        result = _finish_definition(reply, args, answer, max_output_bytes)
    else:
        result = _finish_calls(reply, args, target.entry, answer, max_output_bytes)
    return result.about(file)


def _locator(
    index: PythonIndex,
    args: SymbolsArgs,
    sensitive_patterns: list[str],
    max_output_bytes: int,
    base: Path,
) -> Callable[[], _NavTarget | SymbolsResult]:
    """Check the arguments now, and find the position once the index is fresh."""
    if args.action == "definition":
        file = _use_site(args, base)
        return lambda: _use_site_position(args, file, sensitive_patterns)
    if not args.name.strip():
        raise SymbolsError(f"{args.action} needs a name.")
    scope = resolve_tool_path(args.path, base)
    if not scope.exists():
        raise SymbolsError(f"Path does not exist: {args.path}")
    return lambda: _resolved_definition(
        index, args, scope, sensitive_patterns, max_output_bytes, base
    )


def _use_site(args: SymbolsArgs, base: Path) -> Path:
    if not args.name.strip():
        raise SymbolsError("definition needs a name.")
    if args.line is None:
        raise SymbolsError("definition needs a line.")
    file = resolve_tool_path(args.path, base)
    if not file.is_file():
        raise SymbolsError(f"definition needs a file, got: {args.path}")
    return file


def _use_site_position(
    args: SymbolsArgs, file: Path, sensitive_patterns: list[str]
) -> _NavTarget | SymbolsResult:
    missing = f"No {args.name} on line {args.line} of {args.path}"
    if file.suffix not in _NAV_SUFFIXES:
        return _status_result(
            args, "unavailable", "definition covers Python and Rust files for now."
        )
    if matches_sensitive_pattern(str(file), sensitive_patterns):
        return _status_result(args, "not_found", missing)
    line = args.line or 0
    name = args.name.strip().rpartition(".")[2]
    column = (
        _rust_identifier_column(file, line, name)
        if file.suffix == _RUST_SUFFIX
        else _identifier_column(file, line, name)
    )
    if column is None:
        return _status_result(args, "not_found", missing)
    return _NavTarget(file, line - 1, column)


def _resolved_definition(
    index: PythonIndex,
    args: SymbolsArgs,
    scope: Path,
    sensitive_patterns: list[str],
    max_output_bytes: int,
    base: Path,
) -> _NavTarget | SymbolsResult:
    """The one symbol ``args`` names. Several answer ``ambiguous``: no guess.

    Candidates count across languages. A lone Python one behind a Rust one of the
    same name would be a guess too.
    """
    name = args.name.strip()
    with index.lock:
        found = index.find(name.rpartition(".")[2], exact=True)
    candidates = _drop_sensitive(
        [
            entry
            for entry in found
            if (entry.qualname == name or entry.qualname.endswith(f".{name}"))
            and (args.line is None or entry.line == args.line)
            and (index.root / entry.file).resolve().is_relative_to(scope)
        ],
        index.root,
        sensitive_patterns,
    )
    if not candidates:
        return _status_result(args, "not_found", f"No {name} under {args.path}")
    if len(candidates) > 1:
        return _ambiguous(args, candidates, index.root, max_output_bytes, base)
    entry = candidates[0]
    file = index.root / entry.file
    if file.suffix not in _NAV_SUFFIXES:
        return _status_result(
            args, "unavailable", f"{args.action} covers Python and Rust files for now."
        )
    return _NavTarget(file, entry.line - 1, entry.column, entry)


def _relative(path: Path, base: Path) -> Path:
    return path.relative_to(base) if path.is_relative_to(base) else path


def _ambiguous(
    args: SymbolsArgs,
    candidates: list[SymbolEntry],
    root: Path,
    max_output_bytes: int,
    base: Path,
) -> SymbolsResult:
    blocks = sorted(
        (
            "candidates:",
            f"  {_relative(root / entry.file, base)}:{entry.line} {entry.qualname}",
        )
        for entry in candidates
    )
    total = len(blocks)
    header = f"{args.name} names {total} symbols. Pass line to pick one."
    text, _ = _render(header, blocks[: args.max_entries], total, max_output_bytes)
    return _status_result(args, "ambiguous", text)


def _events_for(index: PythonIndex, server: NavServer) -> FileEvents:
    """What the server has not heard. The caller holds the index lock."""
    if server.known_generation is None:
        # A new server reads the disk at start, so it needs no backlog.
        return FileEvents(generation=index.generation, events=[])
    if server.replaced:
        return FileEvents(generation=index.generation, events=[], overflowed=True)
    return index.events_since(server.known_generation)


def _identifier_column(path: Path, line: int, name: str) -> int | None:
    """The UTF-8 byte offset of the first ``name`` token on a 1-based ``line``.

    Tokens, not a text search: a mention in a string or a comment is no use site,
    and ``greet`` must not match inside ``greeter``.
    """
    try:
        with path.open("rb") as source:
            for token in tokenize.tokenize(source.readline):
                if token.start[0] > line:
                    return None
                if (
                    token.type == tokenize.NAME
                    and token.start[0] == line
                    and token.string == name
                ):
                    return len(token.line[: token.start[1]].encode("utf-8"))
    except (OSError, SyntaxError, UnicodeError, tokenize.TokenError):
        return None
    return None


def _rust_identifier_column(path: Path, line: int, name: str) -> int | None:
    """The same answer for a Rust file, from a tree-sitter parse.

    Loaded on the first Rust question: a Python root never pays for the grammar.
    A missing grammar is a missing answer, never a crash.
    """
    from rust_index import RustIndexUnavailable, identifier_column

    try:
        source = path.read_bytes()
    except OSError:
        return None
    try:
        return identifier_column(source, line, name)
    except RustIndexUnavailable:
        return None


def _status_result(
    args: SymbolsArgs, status: SymbolsStatus, text: str
) -> SymbolsResult:
    return SymbolsResult(
        action=args.action, status=status, row_count=0, was_truncated=False, text=text
    )


def _nav_text(answer: NavAnswer, file: Path) -> str:
    if answer.status == "indexing":
        return _INDEXING_TEXT
    if answer.status == "needs_fetch":
        return _NEEDS_FETCH_TEXT
    if answer.status == "server_missing":
        return (
            _RUST_SERVER_MISSING_TEXT
            if file.suffix == _RUST_SUFFIX
            else _SERVER_MISSING_TEXT
        )
    return _UNAVAILABLE_TEXT[answer.reason or "server_failed"]


@dataclass(frozen=True, slots=True)
class _Place:
    """Where a server's location really is, rewritten for a reader at the base."""

    location: LspLocation
    resolved: Path
    inside: bool


@dataclass(frozen=True, slots=True)
class _FileFacts:
    """A file's symbols and call sites, keyed for the rows of one reply."""

    symbols: tuple[SymbolEntry, ...] = ()
    calls: tuple[CallSite, ...] = ()
    calls_at: dict[tuple[int, int], CallSite] = field(default_factory=dict)
    symbols_on: dict[int, list[SymbolEntry]] = field(default_factory=dict)

    @classmethod
    def of(
        cls, symbols: Sequence[SymbolEntry], calls: Sequence[CallSite]
    ) -> _FileFacts:
        on_line: dict[int, list[SymbolEntry]] = {}
        for entry in symbols:
            on_line.setdefault(entry.line, []).append(entry)
        return cls(
            symbols=tuple(symbols),
            calls=tuple(calls),
            calls_at={(call.line, call.column): call for call in calls},
            symbols_on=on_line,
        )

    def call_at(self, location: LspLocation) -> CallSite | None:
        if location.column is None:
            return None
        return self.calls_at.get((location.line + 1, location.column))


class _ReplyFacts:
    """What one reply reads, once each.

    A reply can hold 2,000 rows. A file's facts cost one take of the index lock
    and its paths one trip to the disk, whatever the number of rows that name
    them.
    """

    def __init__(
        self, index: PythonIndex, sensitive_patterns: list[str], base: Path
    ) -> None:
        self.root = index.root
        self.base = base
        self._index = index
        self._patterns = sensitive_patterns
        self._facts: dict[Path, _FileFacts] = {}
        self._paths: dict[str, Path | None] = {}

    def facts_of(self, resolved: Path) -> _FileFacts:
        known = self._facts.get(resolved)
        if known is not None:
            return known
        with self._index.lock:
            indexes = self._index.list_api(resolved)
        facts = _FileFacts.of(
            [entry for file_index in indexes for entry in file_index.symbols],
            [call for file_index in indexes for call in file_index.calls],
        )
        self._facts[resolved] = facts
        return facts

    def real_path(self, file: str) -> Path | None:
        """The file a server's path resolves to, or None if it must not be shown.

        A row's ``file`` is the server's own, so ``..`` or a symlink can make an
        outside file look in-root. A path that is no file on disk is server text.
        """
        if file not in self._paths:
            self._paths[file] = self._check_path(file)
        return self._paths[file]

    def _check_path(self, file: str) -> Path | None:
        if not os.path.isabs(file):
            return None
        resolved = Path(os.path.realpath(file))
        if not resolved.is_file() or any(
            matches_sensitive_pattern(path, self._patterns)
            for path in (file, str(resolved))
        ):
            return None
        return resolved

    def place(self, location: LspLocation | None) -> _Place | None:
        if location is None:
            return None
        resolved = self.real_path(location.file)
        if resolved is None:
            return None
        if not resolved.is_relative_to(self.root):
            # Its columns are the server's raw units: never shown as bytes.
            kept = replaced_location(
                location, file=str(resolved), column=None, end_column=None
            )
            return _Place(kept, resolved, inside=False)
        # The daemon converted columns only for a path it saw inside the root.
        same_path = location.file == str(resolved)
        kept = replaced_location(
            location,
            file=self.shown_path(resolved),
            column=location.column if same_path else None,
            end_column=location.end_column if same_path else None,
        )
        return _Place(kept, resolved, inside=True)

    def shown_path(self, resolved: Path) -> str:
        if resolved.is_relative_to(self.base):
            return str(resolved.relative_to(self.base))
        return str(resolved)


def _finish_definition(
    reply: _ReplyFacts, args: SymbolsArgs, answer: NavAnswer, max_output_bytes: int
) -> SymbolsResult:
    rows, blocks = _classify_rows(reply, answer.rows)
    if not rows:
        missing = f"No definition of {args.name} from {args.path}"
        if answer.partial:
            missing = f"{missing}\n{_PARTIAL_EMPTY_NOTE}"
        return _status_result(args, "not_found", missing)
    header = f"definition of {args.name} ({args.path}:{args.line}), {len(rows)} rows"
    return _nav_result(args, answer, header, rows, blocks, max_output_bytes)


def _nav_result(
    args: SymbolsArgs,
    answer: NavAnswer,
    header: str,
    rows: list[LspRow],
    blocks: list[tuple[str, str]],
    max_output_bytes: int,
) -> SymbolsResult:
    total = len(rows)
    kept = rows[: args.max_entries]
    if answer.partial:
        header = f"{header}\n{_PARTIAL_NOTE if rows else _PARTIAL_EMPTY_NOTE}"
    text, shown = _render(header, blocks[: args.max_entries], total, max_output_bytes)
    return SymbolsResult(
        action=args.action,
        status="ok",
        row_count=len(kept),
        was_truncated=shown < total or answer.truncated,
        text=text,
        rows=tuple(kept),
    )


def _classify_rows(
    reply: _ReplyFacts, rows: Sequence[LspRow]
) -> tuple[list[LspRow], list[tuple[str, str]]]:
    """Definition rows and their text, in-root first."""
    inside: list[tuple[LspRow, tuple[str, str]]] = []
    outside: list[tuple[LspRow, tuple[str, str]]] = []
    for row in rows:
        place = reply.place(row.target)
        if place is None:
            continue
        kept = place.location
        line = kept.line + 1
        if place.inside:
            name = _name_at(reply.facts_of(place.resolved), kept)
            label = f"{name} at line {line}" if name else f"line {line}"
            inside.append((LspRow(target=kept), (f"{kept.file}:", f"  {label}")))
        else:
            block = ("external:", f"  {kept.file}: line {line}")
            outside.append((LspRow(target=kept), block))
    both = [*inside, *outside]
    return [row for row, _ in both], [block for _, block in both]


def _name_at(facts: _FileFacts, target: LspLocation) -> str:
    """The qualname the AST index holds at this line. The server's name is not used."""
    on_line = facts.symbols_on.get(target.line + 1, [])
    for entry in on_line:
        if entry.column == target.column:
            return entry.qualname
    return on_line[0].qualname if on_line else ""


@dataclass(frozen=True, slots=True)
class _Listed:
    """One shown row, and what it sorts by."""

    row: LspRow
    group: str
    line_text: str
    inside: bool
    file: str
    line: int

    @property
    def block(self) -> tuple[str, str]:
        return self.group, self.line_text


def _finish_calls(
    reply: _ReplyFacts,
    args: SymbolsArgs,
    entry: SymbolEntry,
    answer: NavAnswer,
    max_output_bytes: int,
) -> SymbolsResult:
    """Rows for references, callers and callees, named from the AST index alone."""
    if args.action == "references":
        listed = _reference_rows(reply, answer.rows)
    elif args.action == "callers":
        listed = _caller_rows(reply, answer.rows)
    else:
        listed = _callee_rows(reply, answer.rows)
    listed.sort(key=lambda item: (not item.inside, item.file, item.line))
    if args.action == "callees" and not answer.truncated:
        listed.extend(_unresolved_rows(reply, entry, answer.rows))
    file = reply.shown_path((reply.root / entry.file).resolve())
    header = (
        f"{args.action} of {entry.qualname} ({file}:{entry.line}), {len(listed)} rows"
    )
    if answer.truncated:
        header = f"{header}\n{_cut_note(args)}"
    return _nav_result(
        args,
        answer,
        header,
        [item.row for item in listed],
        [item.block for item in listed],
        max_output_bytes,
    )


def _cut_note(args: SymbolsArgs) -> str:
    note = "The language server's answer was cut at its row limit."
    if args.action == "callees":
        return f"{note} Unresolved calls are not listed."
    return note


def _by_target_line(rows: Sequence[LspRow]) -> list[LspRow]:
    # Overloads give one call range several targets: the lowest line goes first
    # and stays through the dedupe.
    return sorted(rows, key=lambda row: row.target.line if row.target else 0)


def _call_rows(
    reply: _ReplyFacts, rows: Sequence[LspRow]
) -> list[tuple[_Place, _Place]]:
    """Each call and its target, once per call position, both ends fit to show."""
    placed: list[tuple[_Place, _Place]] = []
    seen: set[tuple[str, int, int | None]] = set()
    for row in _by_target_line(rows):
        call, target = reply.place(row.call), reply.place(row.target)
        if call is None or target is None:
            continue
        where = (call.location.file, call.location.line, call.location.column)
        if where not in seen:
            seen.add(where)
            placed.append((call, target))
    return placed


def _shown_at(place: _Place) -> str:
    return f"{place.location.file}:{place.location.line + 1}"


def _callee_rows(reply: _ReplyFacts, rows: Sequence[LspRow]) -> list[_Listed]:
    listed: list[_Listed] = []
    for call, target in _call_rows(reply, rows):
        kept = target.location
        line = kept.line + 1
        called = f"(called at {_shown_at(call)})"
        # A nested def or an external target has no AST symbol. The call names it.
        site = reply.facts_of(call.resolved).call_at(call.location)
        spoken = site.callee if site else ""
        if target.inside:
            name = _name_at(reply.facts_of(target.resolved), kept) or spoken
            group, prefix = f"{kept.file}:", ""
        else:
            name = spoken
            group, prefix = "external:", f"{kept.file}: "
        label = f"{name} at line {line}" if name else f"line {line}"
        text = f"  {prefix}{label} {called}"
        row = LspRow(call=call.location, target=kept)
        listed.append(_Listed(row, group, text, target.inside, kept.file, line))
    return listed


def _caller_rows(reply: _ReplyFacts, rows: Sequence[LspRow]) -> list[_Listed]:
    """Grouped and printed by the call: the target is only the caller's own name."""
    listed: list[_Listed] = []
    for call, target in _call_rows(reply, rows):
        kept = call.location
        line = kept.line + 1
        row = LspRow(call=kept, target=target.location)
        if call.inside:
            site = reply.facts_of(call.resolved).call_at(kept)
            label = _caller_label(site, line)
            if site is None and target.inside:
                # The Rust index holds no call sites: the caller's own row names it.
                name = _name_at(reply.facts_of(target.resolved), target.location)
                label = f"{name} at line {line}" if name else label
            block = (f"{kept.file}:", f"  {label}")
        else:
            block = ("external:", f"  {kept.file}: line {line}")
        listed.append(_Listed(row, *block, call.inside, kept.file, line))
    return listed


def _caller_label(site: CallSite | None, line: int) -> str:
    if site is None or site.caller == _MODULE_CALLER:
        return f"line {line}"
    return f"{site.caller} at line {line}"


def _reference_rows(reply: _ReplyFacts, rows: Sequence[LspRow]) -> list[_Listed]:
    """Printed by the target, the place of the use. Only a call there has a name."""
    listed: list[_Listed] = []
    seen: set[tuple[str, int, int | None]] = set()
    for row in rows:
        target = reply.place(row.target)
        if target is None:
            continue
        kept = target.location
        where = (kept.file, kept.line, kept.column)
        if where in seen:
            continue
        seen.add(where)
        line = kept.line + 1
        if target.inside:
            site = reply.facts_of(target.resolved).call_at(kept)
            block = (f"{kept.file}:", f"  {_caller_label(site, line)}")
        else:
            block = ("external:", f"  {kept.file}: line {line}")
        listed.append(
            _Listed(LspRow(target=kept), *block, target.inside, kept.file, line)
        )
    return listed


def _unresolved_rows(
    reply: _ReplyFacts, entry: SymbolEntry, rows: Sequence[LspRow]
) -> list[_Listed]:
    """The AST's calls in scope that no server range covers.

    Coverage reads every raw row, so a row dropped as sensitive still covers its
    call.
    """
    resolved = (reply.root / entry.file).resolve()
    calls = [row.call for row in rows if row.call is not None]
    same_file = {
        file
        for file in {call.file for call in calls}
        if Path(os.path.realpath(file)) == resolved
    }
    ranges = [
        ((c.line, c.column), (c.end_line, c.end_column))
        for c in calls
        if c.file in same_file and c.column is not None and c.end_column is not None
    ]
    file = reply.shown_path(resolved)
    listed: list[_Listed] = []
    for call in sorted(_calls_in_scope(entry, reply.facts_of(resolved)), key=_site_key):
        start = (call.line - 1, call.column)
        if any(low <= start < high for low, high in ranges):
            continue
        location = LspLocation(
            file=file, line=call.line - 1, column=call.column, end_line=call.line - 1
        )
        text = f"  {call.callee} at {file}:{call.line}"
        row = LspRow(call=location)
        listed.append(_Listed(row, "unresolved:", text, True, file, call.line))
    return listed


def _site_key(call: CallSite) -> tuple[int, int]:
    return call.line, call.column


def _calls_in_scope(entry: SymbolEntry, facts: _FileFacts) -> list[CallSite]:
    """The call sites a server walks for this symbol.

    A function's walk takes its nested bodies. A class's is its own ``__init__``,
    so class-level calls and other methods never list. ``CallSite.caller`` is a
    name, and a property's getter and setter share one, so the scope also stops
    at the next symbol of the same qualname.
    """
    walked = entry.qualname
    if entry.kind in _CLASS_KINDS:
        walked = f"{walked}.__init__"
    below = f"{walked}."
    end = min(
        (
            other.line
            for other in facts.symbols
            if other.qualname == entry.qualname and other.line > entry.line
        ),
        default=None,
    )
    return [
        call
        for call in facts.calls
        if (call.caller == walked or call.caller.startswith(below))
        and call.line >= entry.line
        and (end is None or call.line < end)
    ]


def _rows_from(base: Path, entries: list[SymbolEntry], root: Path) -> list[SymbolEntry]:
    """Rows a reader at ``base`` can open: relative under it, absolute elsewhere."""
    if base == root:
        return entries
    rows: list[SymbolEntry] = []
    for entry in entries:
        path = root / entry.file
        file = path.relative_to(base) if path.is_relative_to(base) else path
        rows.append(replace(entry, file=str(file)))
    return rows


def _drop_sensitive(
    entries: list[SymbolEntry], root: Path, patterns: list[str]
) -> list[SymbolEntry]:
    if not patterns:
        return entries
    # Many rows share a file: match each file once.
    sensitive: dict[str, bool] = {}
    kept: list[SymbolEntry] = []
    for entry in entries:
        if entry.file not in sensitive:
            sensitive[entry.file] = matches_sensitive_pattern(
                str((root / entry.file).resolve()), patterns
            )
        if not sensitive[entry.file]:
            kept.append(entry)
    return kept


def _truncation_marker(count: int) -> str:
    return f"[truncated: {count} more rows, raise max_entries or narrow path]"


def _row_line(entry: SymbolEntry) -> str:
    summary = f"  # {entry.doc_summary}" if entry.doc_summary else ""
    return f"  {entry.qualname} at line {entry.line}: {entry.signature}{summary}"


def _fill(
    header: str, rows: list[tuple[str, str]], budget: int
) -> tuple[list[str], int]:
    """Lines that fit in budget bytes, newlines counted, and the rows shown.

    Each row is its group's heading and its line.
    """
    lines = [header]
    used = len(header.encode("utf-8"))
    current_group: str | None = None
    shown = 0
    for group, line in rows:
        block = [] if group == current_group else [group]
        block.append(line)
        cost = sum(len(part.encode("utf-8")) + 1 for part in block)
        if used + cost > budget:
            break
        used += cost
        lines.extend(block)
        current_group = group
        shown += 1
    return lines, shown


def _render(
    header: str, rows: list[tuple[str, str]], total: int, budget: int
) -> tuple[str, int]:
    """The text, at most budget bytes, and how many rows it shows.

    A cut, by max_entries or by bytes, ends with the truncation marker, and
    the marker's bytes count toward the budget.
    """
    lines, shown = _fill(header, rows, budget)
    if shown < total:
        # Reserve the marker for the worst case: no row shown.
        reserve = len(_truncation_marker(total).encode("utf-8")) + 1
        lines, shown = _fill(header, rows, budget - reserve)
        lines.append(_truncation_marker(total - shown))
    text = "\n".join(lines)
    encoded = text.encode("utf-8")
    if len(encoded) > budget:
        text = encoded[:budget].decode("utf-8", errors="ignore")
    return text, shown


def resolve_tool_path(raw: str | None, cwd: Path) -> Path:
    """A path argument a model sent, made absolute against ``cwd``.

    Ported from 2.x tools/utils: never escapes the host through ``..`` magic, a
    relative path is a child of the caller's directory, ``~`` expands.
    """
    if not raw:
        return cwd
    path = Path(raw).expanduser()
    if path.is_absolute():
        return path
    return cwd / path


def matches_sensitive_pattern(resolved_path: str, patterns: list[str]) -> bool:
    """True if a resolved path matches any sensitive glob, case-insensitively."""
    lowered = PurePath(resolved_path.lower())
    return any(lowered.match(pattern.lower()) for pattern in patterns)
