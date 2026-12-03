"""Rust symbols for the index, read from a tree-sitter parse.

Ported from 2.x `vibe/core/codeintel/_rust.py`. tree-sitter recovers from a
syntax error, so a broken file still gives the items around the break and
never sets ``FileIndex.error``.

The tree-sitter grammar is optional here: this plugin runs on the bare
interpreter Vibe starts it with, and a missing grammar must degrade to a
clear per-file error, never a crash or a hang. ``RustIndexUnavailable`` is
what the indexer records in that case.
"""

from __future__ import annotations

from bisect import bisect_right
from functools import lru_cache
import re

from indexer import SIGNATURE_MAX_CHARS, SymbolEntry, SymbolKind

_ITEM_KINDS = {
    "function_item": SymbolKind.FUNCTION,
    "function_signature_item": SymbolKind.FUNCTION,
    "struct_item": SymbolKind.STRUCT,
    "enum_item": SymbolKind.ENUM,
    "trait_item": SymbolKind.TRAIT,
    "const_item": SymbolKind.CONSTANT,
    "static_item": SymbolKind.STATIC,
}
_CONTAINERS = frozenset({"source_file", "declaration_list"})
# Item kinds whose body holds named items: the field naming the scope, and whether
# a function inside is a method.
_SCOPE_OPENERS = {
    "mod_item": ("name", False),
    "trait_item": ("name", True),
    "impl_item": ("type", True),
}
# The field holding the named type inside each wrapper: Foo<T>, &Foo and a::Foo
# all name Foo.
_TYPE_WRAPPERS = {
    "generic_type": "type",
    "reference_type": "type",
    "scoped_type_identifier": "name",
}
# Enough bytes for SIGNATURE_MAX_CHARS of any UTF-8 text.
_SIGNATURE_SCAN_BYTES = SIGNATURE_MAX_CHARS * 4
# The leaves a use site can be. A string or a comment is one leaf of another kind, so
# a mention there never matches.
_NAME_LEAVES = frozenset({
    "identifier",
    "type_identifier",
    "field_identifier",
    "shorthand_field_identifier",
})

_MISSING_GRAMMAR = (
    "the tree-sitter Rust grammar is not installed; Rust files are not indexed"
)


class RustIndexUnavailable(Exception):
    """The Rust grammar is missing: a Rust file records this as its error."""


try:  # pragma: no cover - import availability depends on the machine
    from tree_sitter import Language, Node, Parser
    import tree_sitter_rust as tsrust
except ImportError as _missing:  # pragma: no cover
    _grammar_error = str(_missing)

    def identifier_column(source: bytes, line: int, name: str) -> int | None:
        raise RustIndexUnavailable(_MISSING_GRAMMAR)

    def rust_symbols(source: str, rel: str) -> list[SymbolEntry]:
        raise RustIndexUnavailable(_MISSING_GRAMMAR)

else:  # pragma: no cover - the guarded port below needs the grammar to run

    @lru_cache(maxsize=1)
    def _language() -> Language:
        return Language(tsrust.language())

    def identifier_column(source: bytes, line: int, name: str) -> int | None:
        """The UTF-8 byte offset of the first ``name`` leaf on a 1-based ``line``.

        Byte offsets, not ``start_point``: reading that point crashes on tree-sitter
        0.26.0. A file with fewer lines answers None.
        """
        lines = source.split(b"\n")
        if not 1 <= line <= len(lines):
            return None
        start = sum(len(text) + 1 for text in lines[: line - 1])
        end = start + len(lines[line - 1])
        wanted = name.encode("utf-8")
        stack = [Parser(_language()).parse(source).root_node]
        while stack:
            node = stack.pop()
            if node.end_byte <= start or node.start_byte >= end:
                continue
            if node.children:
                stack.extend(reversed(node.children))
            elif (
                node.type in _NAME_LEAVES
                and source[node.start_byte : node.end_byte] == wanted
            ):
                return node.start_byte - start
        return None

    def rust_symbols(source: str, rel: str) -> list[SymbolEntry]:
        """The items of one Rust file, in source order.

        Items nested in a function body stay out, as they do for Python. A stack
        instead of recursion, so modules nested thousands deep cannot overflow.
        """
        data = source.encode("utf-8")
        # One parser per file: two roots refresh on two threads, and a parser holds
        # parse state.
        root = Parser(_language()).parse(data).root_node
        # Positions come from these offsets: on tree-sitter 0.26.0, reading
        # node.start_point.row segfaults the process within a few files.
        line_starts = [0, *(match.end() for match in re.finditer(b"\n", data))]
        entries: list[SymbolEntry] = []
        stack: list[tuple[Node, tuple[str, ...], bool]] = [(root, (), False)]
        while stack:
            node, prefix, in_type = stack.pop()
            if node.type in _CONTAINERS:
                stack.extend(
                    (child, prefix, in_type) for child in reversed(node.children)
                )
                continue
            kind = _ITEM_KINDS.get(node.type)
            if kind is not None:
                entry = _entry(node, data, line_starts, rel, kind, prefix, in_type)
                if entry is not None:
                    entries.append(entry)
            scope = _body_scope(node, data, prefix)
            if scope is not None:
                stack.append(scope)
        return entries

    def _body_scope(
        node: Node, data: bytes, prefix: tuple[str, ...]
    ) -> tuple[Node, tuple[str, ...], bool] | None:
        """The body an item opens for further items, with its prefix."""
        body = node.child_by_field_name("body")
        if body is None:
            return None
        if node.type == "foreign_mod_item":
            return body, prefix, False
        opener = _SCOPE_OPENERS.get(node.type)
        named = node.child_by_field_name(opener[0]) if opener else None
        if opener is None or named is None:
            return None
        return body, (*prefix, _impl_type_name(named, data)), opener[1]

    def _entry(
        node: Node,
        data: bytes,
        line_starts: list[int],
        rel: str,
        kind: SymbolKind,
        prefix: tuple[str, ...],
        in_type: bool,
    ) -> SymbolEntry | None:
        name_node = node.child_by_field_name("name")
        if name_node is None:
            return None
        name = _text(name_node, data)
        # Error recovery can insert a zero-width name.
        if not name:
            return None
        if in_type and kind is SymbolKind.FUNCTION:
            kind = SymbolKind.METHOD
        line = bisect_right(line_starts, name_node.start_byte)
        return SymbolEntry(
            kind=kind,
            name=name,
            qualname="::".join((*prefix, name)),
            file=rel,
            line=line,
            column=name_node.start_byte - line_starts[line - 1],
            signature=_signature(node, data),
        )

    def _impl_type_name(node: Node, data: bytes) -> str:
        """The type's own name; a type with none, such as ``[u8]``, keeps its text."""
        current = node
        while (field := _TYPE_WRAPPERS.get(current.type)) and (
            inner := current.child_by_field_name(field)
        ):
            current = inner
        return _text(current, data)

    def _signature(node: Node, data: bytes) -> str:
        """The item up to its body, on one line.

        Sliced before collapsing whitespace, since a const can hold a huge literal.
        """
        body = node.child_by_field_name("body")
        end = body.start_byte if body is not None else node.end_byte
        raw = data[node.start_byte : min(end, node.start_byte + _SIGNATURE_SCAN_BYTES)]
        text = " ".join(raw.decode("utf-8", errors="ignore").split())
        return text.removesuffix(";").rstrip()[:SIGNATURE_MAX_CHARS]

    def _text(node: Node, data: bytes) -> str:
        return data[node.start_byte : node.end_byte].decode("utf-8", errors="replace")
