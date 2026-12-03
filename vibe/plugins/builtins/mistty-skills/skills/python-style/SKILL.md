---
name: python-style
description: Python coding conventions for typed, modern Python 3.12+ code. Use when writing, reviewing, or refactoring Python. Covers style, type hints, imports, Pydantic patterns, logging, error handling, and file I/O.
---

# Python Style

Derived from Mistral Vibe's `vibe-python-style` skill, Apache 2.0; changed for this hub.

Conventions for writing Python. Apply whenever writing, reviewing, or refactoring Python code. Where the repo's own rules differ, the repo wins.

## Style

- Prefer `match` / `case` over long `if` / `elif` chains.
- Use the walrus operator `:=` only when it shortens code and improves clarity.
- Be a never-nester: early returns and guard clauses over nested blocks.
- Modern type hints only: built-in generics (`list`, `dict`) and `|` unions. Never import `Optional`, `Union`, `Dict`, `List` from `typing`.
- Use `pathlib.Path` (and `anyio.Path` in async code) instead of `os.path`.
- Use f-strings, comprehensions, and context managers; follow PEP 8.
- Enums: `StrEnum` / `IntEnum` with `auto()` and UPPERCASE members. For type-mixing, the mix-in type comes before `Enum` in the bases. Add methods or `@property` rather than parallel lookup tables.
- Write declarative, minimalist code: express intent, drop boilerplate.
- Never call a private method from outside its class in production code. Tests may.
- Avoid comments and docstrings, except for a hard-to-spot corner case.

## Typing and imports

- Run the type checker in strict mode and fix types at the source.
- No relative imports: always import from the package root (`from mypkg.core.x import ...`). Ruff enforces it with `ban-relative-imports = "all"`.
- No inline `# type: ignore` or `# noqa`. Fix with refined signatures (TypeVar, Protocol), `isinstance` guards, `typing.cast` when control flow guarantees the type, or a small typed wrapper at the boundary.

### `TYPE_CHECKING` and lazy imports

Moving imports under `if TYPE_CHECKING:` or into function bodies cuts startup time but risks a runtime `NameError`. Before merging an import-deferral change:

- Run Ruff `TC004`: it flags `TYPE_CHECKING`-only names used at runtime, per file.
- Import every changed module for real, or run the test suite paths that load it. A cross-file re-export is something `TC004` cannot see.
- Rebuild Pydantic models (`model_rebuild()`) that reference deferred names, to catch field types that fail lazily.

## Pydantic

- Parse external data via `model_validate`, `field_validator`, or `model_validator(mode="before")`, never ad-hoc `getattr` / `hasattr` walks or custom `from_sdk` constructors.
- Set `ConfigDict(extra=...)` explicitly. Use `validation_alias` (or field aliases) for kebab-case TOML keys.
- Discriminated unions: use sibling final classes plus a shared base or mixin, and compose with `Annotated[Union[...], Field(discriminator=...)]`. Never narrow the discriminator field in a subclass: it violates LSP and pyright rejects it.
- Document `Raises:` only for exceptions the function actually raises (or that propagate from public API calls). Don't list speculative built-ins.

## Logging and errors

- Use the project's one logger module; do not mix logging libraries.
- Pass variables as `%s` positional args, not f-string interpolation: `logger.error("Failed to fetch url=%s", url)`, not `logger.error(f"Failed to fetch {url}")`. Formatting happens only if the message is emitted, and messages stay grep-friendly.
- Define module-local exception hierarchies. Always chain with `raise NewError(...) from e`.

## File I/O

- Read files from outside the program (user files, tool output) through one safe-decode helper, not raw `Path.read_text()` or `open()`. It tries UTF-8, then a BOM, then the locale encoding, and replaces undecodable bytes with U+FFFD unless the caller must tell a corrupt file from a valid one.
