"""AST-based Python and Rust symbol index behind the symbols tool.

Ported from 2.x `vibe/core/codeintel/_indexer.py` onto stdlib dataclasses.

Python call sites are recorded in the same parse as the symbols, so a later
language server answer can be diffed against the calls a body really makes.
"""

from __future__ import annotations

import ast
from collections import deque
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from enum import StrEnum, auto
import fnmatch
import os
from pathlib import Path, PurePosixPath
import subprocess
import threading

SIGNATURE_MAX_CHARS = 200
GIT_LIST_TIMEOUT_S = 10.0
EVENT_LOG_CAPACITY = 4096

_SOURCE_SUFFIXES = (".py", ".rs")
# Stat-only: a language server needs to hear about these, the symbol index does not.
_STAT_ONLY_SUFFIXES = (".pyi",)
_STAT_ONLY_NAMES = ("pyproject.toml", "pyrightconfig.json", "Cargo.toml", "Cargo.lock")
_EXCLUDED_DIR_NAMES = frozenset({
    "__pycache__",
    "venv",
    "node_modules",
    "build",
    "dist",
    "tmp",
    # Cargo's output: the plain walk would index generated build-script code.
    "target",
})
_EXCLUDED_DIR_GLOBS = ("*.egg-info",)


class SymbolKind(StrEnum):
    CLASS = auto()
    FUNCTION = auto()
    METHOD = auto()
    PROPERTY = auto()
    PORT = auto()
    DATACLASS = auto()
    VARIABLE = auto()
    STRUCT = auto()
    ENUM = auto()
    TRAIT = auto()
    CONSTANT = auto()
    STATIC = auto()


@dataclass(frozen=True, slots=True)
class SymbolEntry:
    """One extracted symbol: a class, function, method, property, or a name a
    module-level assignment binds; in Rust a fn, struct, enum, trait, const or
    static.

    ``line`` is 1-based. ``column`` is the 0-based UTF-8 byte offset of the
    name itself, the position a language server query starts from.
    """

    kind: SymbolKind
    name: str
    qualname: str
    file: str
    line: int
    signature: str
    column: int = 0
    doc_summary: str = ""
    decorators: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class CallSite:
    """One call expression, attributed to the symbol whose body contains it.

    ``caller`` is ``"<module>"`` for a call that sits outside any function.
    ``callee`` is the trailing name: ``bar`` for both ``bar()`` and ``foo.bar()``.
    ``receiver`` is empty for a bare call, or the dotted prefix of a simple
    attribute call. The index never says which symbol a call reaches: a
    language server answers that.

    ``line`` (1-based) and ``column`` (0-based UTF-8 bytes) locate the callee
    name, not the start of the call: in ``a.b.run()`` they point at ``run``,
    which may sit on a later line than ``a``.
    """

    caller: str
    callee: str
    file: str
    line: int
    column: int = 0
    receiver: str = ""


@dataclass(slots=True)
class FileIndex:
    """The symbols of one source file, with parse-time metadata."""

    file: str
    symbols: list[SymbolEntry]
    mtime: float
    size: int = 0
    calls: list[CallSite] = field(default_factory=list)
    error: str | None = None


@dataclass(slots=True)
class CodeIndex:
    """A snapshot of every indexed file under a root."""

    root: Path
    files: dict[str, FileIndex]


class FileEventType(StrEnum):
    CREATED = auto()
    CHANGED = auto()
    DELETED = auto()


@dataclass(frozen=True, slots=True)
class FileEvent:
    """One file change a refresh saw. ``path`` is POSIX and relative to the root."""

    path: str
    type: FileEventType


@dataclass(frozen=True, slots=True)
class FileEvents:
    """What ``events_since`` answers.

    ``overflowed`` means the log cannot say what changed since that generation,
    so ``events`` is empty and the caller must restart that language server.
    """

    generation: int
    events: list[FileEvent] = field(default_factory=list)
    overflowed: bool = False


class PythonIndex:
    """Parses the Python and Rust files under a root into queryable symbol entries.

    Refresh is mtime-incremental: unchanged files keep their cached
    ``FileIndex`` and are never re-parsed. ``ensure_scope`` is the lazy first
    answer: it indexes only the files a call names, so a full refresh can run
    in the background. Not thread-safe on its own: callers hold ``lock``
    around a refresh and the queries that follow it.
    """

    def __init__(self, root: Path | str, exclude: Sequence[str] = ()) -> None:
        self.root = Path(root).resolve()
        self._exclude = tuple(exclude)
        self._files: dict[str, FileIndex] = {}
        self.complete = False
        self.lock = threading.Lock()
        self._stats: dict[str, tuple[float, int]] = {}
        self._baseline_taken = False
        self._generation = 0
        self._events: deque[FileEvent] = deque(maxlen=EVENT_LOG_CAPACITY)

    @property
    def generation(self) -> int:
        """How many file events this index has recorded. A server starts from here."""
        return self._generation

    def events_since(self, generation: int) -> FileEvents:
        """File events recorded after ``generation``, oldest first.

        A generation the log cannot answer reports ``overflowed``: it fell off the
        bounded log, or it came from an index since replaced.
        """
        missed = self._generation - generation
        if missed < 0 or missed > len(self._events):
            return FileEvents(generation=self._generation, events=[], overflowed=True)
        recent = list(self._events)[len(self._events) - missed :]
        return FileEvents(generation=self._generation, events=recent)

    def build(self) -> CodeIndex:
        """Parse every source file under the root from scratch."""
        self._files = {}
        return self.refresh()

    def refresh(self, stop: threading.Event | None = None) -> CodeIndex:
        """Re-walk the root, parsing only new or mtime/size-changed files.

        ``stop`` is checked between files. A stopped walk keeps what it parsed,
        prunes nothing, since it has not seen most files, and leaves
        ``complete`` false; the next refresh walks again and skips the files
        already cached.

        The first finished walk records no events: a server reads the disk at start.
        A stopped walk records what it saw and no deletion, for the same reason it
        prunes nothing.
        """
        seen: set[str] = set()
        for path in self._iter_source_files():
            if stop is not None and stop.is_set():
                self.complete = False
                return CodeIndex(root=self.root, files=dict(self._files))
            if path.is_symlink() and not path.resolve().is_relative_to(self.root):
                # An outside file's symbols would show under an inside path.
                continue
            rel = path.relative_to(self.root).as_posix()
            seen.add(rel)
            self._absorb(path)
        for rel in list(self._files):
            if rel not in seen:
                del self._files[rel]
        for rel in list(self._stats):
            if rel not in seen:
                del self._stats[rel]
                self._record_event(rel, FileEventType.DELETED)
        self._baseline_taken = True
        self.complete = True
        return CodeIndex(root=self.root, files=dict(self._files))

    def refresh_background(self) -> None:
        """The full build for a background thread: the lock is taken per file.

        A refresh() holds ``lock`` for the whole walk, so a scoped first
        answer (MTY-1221) would queue behind a 6.6k-file build. This walk
        absorbs one file per lock take and never blocks a caller for long.
        It prunes only at the end, in one cheap pass, and its ``seen`` set
        can miss a file a concurrent scoped parse just added; that entry
        returns on the next walk, so the miss is transient. Sets
        ``complete`` when it settles, however the walk ends.
        """
        seen: set[str] = set()
        for path in self._iter_source_files():
            if path.is_symlink() and not path.resolve().is_relative_to(self.root):
                continue
            with self.lock:
                if not self._absorb(path):
                    continue
                seen.add(path.relative_to(self.root).as_posix())
        with self.lock:
            for rel in list(self._files):
                if rel not in seen:
                    del self._files[rel]
            for rel in list(self._stats):
                if rel not in seen:
                    del self._stats[rel]
                    self._record_event(rel, FileEventType.DELETED)
            self._baseline_taken = True
            self.complete = True

    def ensure_scope(self, scope: Path) -> CodeIndex:
        """Index the source files under ``scope`` (or the file itself) on demand.

        The lazy first answer: a call reads the files it names while the full
        refresh builds the rest in the background or on demand. A scoped walk
        prunes nothing (it has not seen the rest of the root), takes no event
        baseline and leaves ``complete`` false; a full refresh owns all three.
        The caller holds ``lock``.
        """
        resolved = Path(scope).resolve()
        try:
            resolved.relative_to(self.root)
        except ValueError:
            # A scope outside the root can hold no entry the answers show.
            return CodeIndex(root=self.root, files=dict(self._files))
        if resolved == self.root:
            return self.refresh()
        for path in self._scoped_source_files(resolved):
            if path.is_symlink() and not path.resolve().is_relative_to(self.root):
                continue
            self._absorb(path)
        return CodeIndex(root=self.root, files=dict(self._files))

    def _absorb(self, path: Path) -> bool:
        """Stat, note and parse one file when new or changed; False when gone."""
        try:
            stat = path.stat()
        except OSError:
            return False
        rel = path.relative_to(self.root).as_posix()
        self._note_stat(rel, stat.st_mtime, stat.st_size)
        if not rel.endswith(_SOURCE_SUFFIXES):
            return True
        cached = self._files.get(rel)
        if (
            cached is not None
            and cached.mtime == stat.st_mtime
            and (cached.size == stat.st_size)
        ):
            return True
        self._files[rel] = self._parse_file(path, rel, stat.st_mtime, stat.st_size)
        return True

    def _scoped_source_files(self, scope: Path) -> Iterator[Path]:
        if scope.is_file():
            yield scope
            return
        for dirpath, dirnames, filenames in os.walk(scope):
            dirnames[:] = [d for d in dirnames if not self._is_excluded(d)]
            for filename in filenames:
                if _is_walked_file(filename) and not self._is_excluded(filename):
                    yield Path(dirpath) / filename

    def find(self, name: str, *, exact: bool = False) -> list[SymbolEntry]:
        """Symbols whose name matches; substring and case-insensitive unless exact.

        Exact names rank first, then prefixes, then substrings; path breaks ties.
        """
        needle = name.casefold()
        return sorted(
            (
                entry
                for file_index in self._files.values()
                for entry in file_index.symbols
                if _name_matches(entry.name, name, exact=exact)
            ),
            key=lambda entry: (_match_rank(entry.name, needle), entry.file, entry.line),
        )

    def list_api(self, path: Path) -> list[FileIndex]:
        """File indexes under a directory, or of a single file, sorted by path."""
        try:
            resolved = path.resolve().relative_to(self.root)
        except ValueError:
            return []
        if path.resolve().is_file():
            file_index = self._files.get(resolved.as_posix())
            return [file_index] if file_index is not None else []
        prefix = resolved.as_posix()
        prefix = "" if prefix == "." else prefix + "/"
        return [
            self._files[key] for key in sorted(self._files) if key.startswith(prefix)
        ]

    def _note_stat(self, rel: str, mtime: float, size: int) -> None:
        known = self._stats.get(rel)
        if known == (mtime, size):
            return
        self._stats[rel] = (mtime, size)
        kind = FileEventType.CREATED if known is None else FileEventType.CHANGED
        self._record_event(rel, kind)

    def _record_event(self, rel: str, kind: FileEventType) -> None:
        if not self._baseline_taken:
            return
        self._events.append(FileEvent(path=rel, type=kind))
        self._generation += 1

    def _iter_source_files(self) -> Iterator[Path]:
        listed = _git_listed_source_files(self.root)
        if listed is None:
            yield from self._walk_source_files()
            return
        for rel in listed:
            parts = PurePosixPath(rel).parts
            if not any(self._is_excluded(part) for part in parts):
                yield self.root / rel

    def _walk_source_files(self) -> Iterator[Path]:
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = [d for d in dirnames if not self._is_excluded(d)]
            for filename in filenames:
                if _is_walked_file(filename) and not self._is_excluded(filename):
                    yield Path(dirpath) / filename

    def _is_excluded(self, name: str) -> bool:
        if name.startswith("."):
            return True
        if name in _EXCLUDED_DIR_NAMES:
            return True
        if any(fnmatch.fnmatch(name, glob) for glob in _EXCLUDED_DIR_GLOBS):
            return True
        return any(fnmatch.fnmatch(name, pattern) for pattern in self._exclude)

    def _parse_file(self, path: Path, rel: str, mtime: float, size: int) -> FileIndex:
        try:
            source = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            return FileIndex(
                file=rel, symbols=[], mtime=mtime, size=size, error=str(exc)
            )
        if rel.endswith(".rs"):
            # Loaded on the first Rust file: a Python root never pays for the
            # grammar, and rust_index imports the models from this module.
            from rust_index import RustIndexUnavailable, rust_symbols

            try:
                return FileIndex(
                    file=rel, symbols=rust_symbols(source, rel), mtime=mtime, size=size
                )
            except RustIndexUnavailable as exc:
                return FileIndex(
                    file=rel, symbols=[], mtime=mtime, size=size, error=str(exc)
                )
        try:
            tree = ast.parse(source)
        except SyntaxError as exc:
            return FileIndex(
                file=rel,
                symbols=[],
                mtime=mtime,
                size=size,
                error=f"SyntaxError: {exc}",
            )
        collector = _CallCollector(rel)
        collector.visit(tree)
        return FileIndex(
            file=rel,
            symbols=_extract_symbols(tree, rel, _SourceLines(source)),
            calls=collector.calls,
            mtime=mtime,
            size=size,
            error=None,
        )


def _is_walked_file(name: str) -> bool:
    return name.endswith((*_SOURCE_SUFFIXES, *_STAT_ONLY_SUFFIXES)) or (
        name in _STAT_ONLY_NAMES
    )


def _git_listed_source_files(root: Path) -> list[str] | None:
    """Tracked and untracked source files git does not ignore, relative to root.

    ``None`` sends the caller to a plain walk: no git, not a repository, a root
    git ignores, or a git that hangs. The timeout matters because the caller
    holds the root's index lock while it waits.
    """
    try:
        ignored = subprocess.run(
            ["git", "check-ignore", "-q", "."],
            cwd=root,
            capture_output=True,
            timeout=GIT_LIST_TIMEOUT_S,
            check=False,
        )
        # git lists nothing under a root it ignores, so that root needs the walk.
        if ignored.returncode == 0:
            return None
        completed = subprocess.run(
            [
                "git",
                "ls-files",
                "-z",
                "--cached",
                "--others",
                "--exclude-standard",
                "--",
                *(f"*{suffix}" for suffix in _SOURCE_SUFFIXES),
                *(f"*{suffix}" for suffix in _STAT_ONLY_SUFFIXES),
                *(f":(glob)**/{name}" for name in _STAT_ONLY_NAMES),
            ],
            cwd=root,
            capture_output=True,
            timeout=GIT_LIST_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if completed.returncode != 0:
        return None
    output = completed.stdout.decode("utf-8", errors="surrogateescape")
    # --cached keeps a deleted tracked file listed; refresh's stat drops it.
    return sorted({rel for rel in output.split("\0") if rel})


def _name_matches(candidate: str, pattern: str, *, exact: bool) -> bool:
    if exact:
        return candidate == pattern
    return pattern.casefold() in candidate.casefold()


def _match_rank(candidate: str, needle: str) -> int:
    """0 for an exact name, 1 for a prefix, 2 for a substring; needle is casefolded."""
    folded = candidate.casefold()
    if folded == needle:
        return 0
    if folded.startswith(needle):
        return 1
    return 2


class _SourceLines:
    """The file's lines as UTF-8 bytes, for the name columns ast does not give.

    ``ast`` columns are UTF-8 byte offsets, and a def or class node's column
    points at its keyword, not its name.
    """

    def __init__(self, source: str) -> None:
        self._lines = source.encode("utf-8").splitlines()

    def line(self, lineno: int) -> bytes:
        if 0 < lineno <= len(self._lines):
            return self._lines[lineno - 1]
        return b""

    def name_column(
        self, node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef
    ) -> int:
        line = self.line(node.lineno)
        if isinstance(node, ast.AsyncFunctionDef):
            # Past "def" too, or a name such as "de" matches inside it.
            start = line.find(b"def", node.col_offset + len(b"async")) + len(b"def")
        elif isinstance(node, ast.FunctionDef):
            start = node.col_offset + len(b"def")
        else:
            start = node.col_offset + len(b"class")
        column = line.find(node.name.encode("utf-8"), start)
        return column if column >= 0 else node.col_offset

    def text_from(self, lineno: int, column: int) -> str:
        return self.line(lineno)[column:].decode("utf-8", errors="replace").strip()


def _extract_symbols(
    tree: ast.Module, rel: str, lines: _SourceLines
) -> list[SymbolEntry]:
    is_port_module = PurePosixPath(rel).name.endswith("_port.py")
    entries: list[SymbolEntry] = []
    for stmt in _walk_statements(tree.body):
        if isinstance(stmt, ast.ClassDef):
            entries.append(
                _class_entry(stmt, rel, lines, prefix=(), is_port_module=is_port_module)
            )
            entries.extend(_class_members(stmt, rel, lines, stmt.name, is_port_module))
        elif isinstance(stmt, ast.FunctionDef | ast.AsyncFunctionDef):
            entries.append(
                _function_entry(stmt, rel, lines, SymbolKind.FUNCTION, prefix=())
            )
        elif isinstance(stmt, ast.Assign | ast.AnnAssign):
            entries.extend(_variable_entries(stmt, rel, lines))
    return entries


def _class_members(
    node: ast.ClassDef,
    rel: str,
    lines: _SourceLines,
    qualname: str,
    is_port_module: bool,
) -> list[SymbolEntry]:
    entries: list[SymbolEntry] = []
    for stmt in _walk_statements(node.body):
        if isinstance(stmt, ast.ClassDef):
            nested_qualname = f"{qualname}.{stmt.name}"
            entries.append(
                _class_entry(
                    stmt, rel, lines, prefix=(qualname,), is_port_module=is_port_module
                )
            )
            entries.extend(
                _class_members(stmt, rel, lines, nested_qualname, is_port_module)
            )
        elif isinstance(stmt, ast.FunctionDef | ast.AsyncFunctionDef):
            kind = (
                SymbolKind.PROPERTY
                if "property" in _decorator_names(stmt)
                else SymbolKind.METHOD
            )
            entries.append(_function_entry(stmt, rel, lines, kind, prefix=(qualname,)))
    return entries


def _variable_entries(
    stmt: ast.Assign | ast.AnnAssign, rel: str, lines: _SourceLines
) -> list[SymbolEntry]:
    """One entry per name a module-level assignment binds.

    The signature is the statement's first source line, so a constant shows
    its value without unparsing a large literal.
    """
    targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
    names: list[ast.Name] = []
    for target in targets:
        _collect_target_names(target, names)
    signature = lines.text_from(stmt.lineno, stmt.col_offset)[:SIGNATURE_MAX_CHARS]
    return [
        SymbolEntry(
            kind=SymbolKind.VARIABLE,
            name=name.id,
            qualname=name.id,
            file=rel,
            line=name.lineno,
            column=name.col_offset,
            signature=signature,
        )
        for name in names
    ]


def _collect_target_names(target: ast.expr, names: list[ast.Name]) -> None:
    if isinstance(target, ast.Name):
        names.append(target)
    elif isinstance(target, ast.Tuple | ast.List):
        for elt in target.elts:
            _collect_target_names(elt, names)
    elif isinstance(target, ast.Starred):
        _collect_target_names(target.value, names)


def _walk_statements(body: list[ast.stmt]) -> Iterator[ast.stmt]:
    """Yield statements in a scope, descending into compound blocks but
    never into function bodies or class bodies (callers handle those).
    """
    for stmt in body:
        yield stmt
        if isinstance(stmt, ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        yield from _walk_nested(stmt)


def _walk_nested(node: ast.AST) -> Iterator[ast.stmt]:
    for child in ast.iter_child_nodes(node):
        if not isinstance(child, ast.stmt):
            continue
        yield child
        if isinstance(child, ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        yield from _walk_nested(child)


def _function_entry(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    rel: str,
    lines: _SourceLines,
    kind: SymbolKind,
    *,
    prefix: tuple[str, ...],
) -> SymbolEntry:
    return SymbolEntry(
        kind=kind,
        name=node.name,
        qualname=".".join((*prefix, node.name)),
        file=rel,
        line=node.lineno,
        column=lines.name_column(node),
        signature=_render_function_signature(node)[:SIGNATURE_MAX_CHARS],
        doc_summary=_doc_summary(node),
        decorators=tuple(_decorator_names(node)),
    )


def _class_entry(
    node: ast.ClassDef,
    rel: str,
    lines: _SourceLines,
    *,
    prefix: tuple[str, ...],
    is_port_module: bool,
) -> SymbolEntry:
    if "dataclass" in _decorator_names(node):
        kind = SymbolKind.DATACLASS
    elif is_port_module:
        kind = SymbolKind.PORT
    else:
        kind = SymbolKind.CLASS
    return SymbolEntry(
        kind=kind,
        name=node.name,
        qualname=".".join((*prefix, node.name)),
        file=rel,
        line=node.lineno,
        column=lines.name_column(node),
        signature=_render_class_signature(node)[:SIGNATURE_MAX_CHARS],
        doc_summary=_doc_summary(node),
        decorators=tuple(_decorator_names(node)),
    )


def _decorator_names(
    node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef,
) -> list[str]:
    names: list[str] = []
    for decorator in node.decorator_list:
        if name := _decorator_name(decorator):
            names.append(name)
    return names


def _decorator_name(expr: ast.expr) -> str | None:
    if isinstance(expr, ast.Name):
        return expr.id
    if isinstance(expr, ast.Attribute):
        return expr.attr
    if isinstance(expr, ast.Call):
        return _decorator_name(expr.func)
    return None


def _render_function_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    args = node.args
    parts: list[str] = []
    positional = [*args.posonlyargs, *args.args]
    first_default = len(positional) - len(args.defaults)
    for index, arg in enumerate(positional):
        default = (
            args.defaults[index - first_default] if index >= first_default else None
        )
        parts.append(_render_arg(arg, default))
        if args.posonlyargs and index == len(args.posonlyargs) - 1:
            parts.append("/")
    if args.vararg is not None:
        parts.append(f"*{_render_arg(args.vararg, None)}")
    elif args.kwonlyargs:
        parts.append("*")
    for arg, default in zip(args.kwonlyargs, args.kw_defaults, strict=False):
        parts.append(_render_arg(arg, default))
    if args.kwarg is not None:
        parts.append(f"**{_render_arg(args.kwarg, None)}")
    signature = f"def {node.name}({', '.join(parts)})"
    if isinstance(node, ast.AsyncFunctionDef):
        signature = f"async {signature}"
    if node.returns is not None:
        signature = f"{signature} -> {ast.unparse(node.returns)}"
    return signature


def _render_arg(arg: ast.arg, default: ast.expr | None) -> str:
    text = arg.arg
    if arg.annotation is not None:
        text = f"{text}: {ast.unparse(arg.annotation)}"
    if default is not None:
        if arg.annotation is not None:
            text = f"{text} = {ast.unparse(default)}"
        else:
            text = f"{text}={ast.unparse(default)}"
    return text


def _render_class_signature(node: ast.ClassDef) -> str:
    if not node.bases:
        return f"class {node.name}"
    bases = ", ".join(ast.unparse(base) for base in node.bases)
    return f"class {node.name}({bases})"


class _CallCollector(ast.NodeVisitor):
    """Records calls. Defaults and decorators stay on the enclosing caller."""

    def __init__(self, rel: str) -> None:
        self._rel = rel
        self._stack: list[str] = ["<module>"]
        self.calls: list[CallSite] = []

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_scope(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_scope(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._visit_scope(node)

    def visit_Call(self, node: ast.Call) -> None:
        shape = _call_shape(node.func)
        if shape is not None:
            callee, receiver = shape
            line, column = _callee_position(node.func, callee)
            self.calls.append(
                CallSite(
                    caller=self._stack[-1],
                    callee=callee,
                    file=self._rel,
                    line=line,
                    column=column,
                    receiver=receiver,
                )
            )
        self.generic_visit(node)

    def _visit_scope(
        self, node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef
    ) -> None:
        for decorator in node.decorator_list:
            self.visit(decorator)
        if isinstance(node, ast.ClassDef):
            for base in (*node.bases, *node.keywords):
                self.visit(base)
        else:
            for default in (*node.args.defaults, *node.args.kw_defaults):
                if default is not None:
                    self.visit(default)
        parent = self._stack[-1]
        self._stack.append(
            node.name if parent == "<module>" else f"{parent}.{node.name}"
        )
        for stmt in node.body:
            self.visit(stmt)
        self._stack.pop()


def _callee_position(func: ast.expr, callee: str) -> tuple[int, int]:
    """Line and byte column of the callee name.

    An attribute's name ends the node, and an identifier holds no space, so
    it starts at the end column minus its own UTF-8 length.
    """
    if (
        isinstance(func, ast.Attribute)
        and func.end_lineno is not None
        and func.end_col_offset is not None
    ):
        return func.end_lineno, func.end_col_offset - len(callee.encode("utf-8"))
    return func.lineno, func.col_offset


def _call_shape(func: ast.expr) -> tuple[str, str] | None:
    if isinstance(func, ast.Name):
        return func.id, ""
    if isinstance(func, ast.Attribute):
        return _attribute_call(func)
    return None


def _attribute_call(func: ast.Attribute) -> tuple[str, str]:
    names: list[str] = []
    node: ast.expr = func
    while isinstance(node, ast.Attribute):
        names.append(node.attr)
        node = node.value
    names.reverse()
    callee = names[-1]
    if isinstance(node, ast.Name):
        return callee, ".".join((node.id, *names[:-1]))
    return callee, ""


def _doc_summary(node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) -> str:
    doc = ast.get_docstring(node)
    if not doc:
        return ""
    return " ".join(doc.splitlines()[0].split())[:SIGNATURE_MAX_CHARS]
