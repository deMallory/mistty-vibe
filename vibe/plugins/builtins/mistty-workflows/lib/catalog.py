"""The workflow script catalog: builtin, project and user scopes.

Ported from the 2.x _catalog.py with the 3.x home rules: the builtin scope
ships inside the plugin, the project scope walks `.vibe/workflows` up from
a directory to the git root, and the user scope lives under the store root
(`<home>/mistty-hub/mistty-workflows/workflows`) resolved through
`_shared/store_root.py`. A name found in an earlier scope shadows the same
name in a later one: project shadows user shadows builtin.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from models import WorkflowSpec
from script import _MAX_NAME, _NAME, parse_workflow
from signals import WorkflowScriptError
from store import _atomic_write

CatalogScope = Literal["project", "user", "builtin"]

SAVE_SCOPES: tuple[CatalogScope, ...] = ("project", "user")


class WorkflowCatalogError(Exception):
    """A workflow source could not be resolved or a catalog file is invalid."""


@dataclass(frozen=True, slots=True)
class WorkflowSource:
    name: str
    description: str
    when_to_use: str | None
    scope: CatalogScope
    path: Path


@dataclass(frozen=True, slots=True)
class WorkflowCatalog:
    sources: list[WorkflowSource]
    errors: list[str]


def resolve_workflow_script(
    *,
    name: str | None = None,
    script: str | None = None,
    script_path: str | None = None,
    cwd: Path | None = None,
    user_dir: Path | None = None,
) -> str:
    """Return the script text for exactly one of name, script, or script_path."""
    chosen = _one_source(name, script, script_path)
    match chosen[0]:
        case "name":
            return _read_named(chosen[1], cwd, user_dir)
        case "script":
            return chosen[1]
        case "script_path":
            return _read_contained(
                _candidate(chosen[1], cwd), _path_roots(cwd, user_dir)
            )
        case other:
            raise WorkflowCatalogError(f"unknown workflow source {other}")


def list_workflows(
    *, cwd: Path | None = None, user_dir: Path | None = None
) -> WorkflowCatalog:
    """List catalog scripts. A broken file is reported and does not hide the rest."""
    chosen: dict[str, WorkflowSource] = {}
    errors: list[str] = []
    for directory, scope in _workflow_dirs(cwd, user_dir):
        _collect(directory, scope, chosen, errors)
    sources = sorted(chosen.values(), key=lambda source: source.name)
    return WorkflowCatalog(sources=sources, errors=errors)


def save_workflow_script(
    *,
    script: str,
    scope: CatalogScope,
    cwd: Path | None,
    user_dir: Path | None = None,
    overwrite: bool = False,
) -> Path:
    """Save a validated script into a writable catalog directory."""
    if scope not in SAVE_SCOPES:
        raise WorkflowCatalogError(f"cannot save a workflow to {scope} scope")
    spec = _parse_saved(script)
    target = _save_dir(scope, cwd, user_dir) / f"{spec.name}.star"
    if target.exists() and not overwrite:
        raise WorkflowCatalogError(
            f"{spec.name} already exists in {scope} scope; pass overwrite to replace it"
        )
    _atomic_write(target, script)
    return target


def _parse_saved(script: str) -> WorkflowSpec:
    try:
        return parse_workflow(script)
    except WorkflowScriptError as exc:
        raise WorkflowCatalogError(f"cannot save an invalid workflow: {exc}") from exc


def _save_dir(scope: CatalogScope, cwd: Path | None, user_dir: Path | None) -> Path:
    if scope == "user":
        return _user_dir(user_dir)
    if cwd is None:
        raise WorkflowCatalogError("saving to project scope needs a working directory")
    return _project_roots(cwd)[-1] / ".vibe" / "workflows"


def _one_source(
    name: str | None, script: str | None, script_path: str | None
) -> tuple[str, str]:
    present = {
        key: value
        for key, value in (
            ("name", _blank_to_none(name, strip=True)),
            ("script", _blank_to_none(script, strip=False)),
            ("script_path", _blank_to_none(script_path, strip=True)),
        )
        if value is not None
    }
    if len(present) != 1:
        raise WorkflowCatalogError("pass exactly one of name, script, or script_path")
    return next(iter(present.items()))


def _blank_to_none(value: str | None, *, strip: bool) -> str | None:
    if value is None or not value.strip():
        return None
    return value.strip() if strip else value


def _read_named(name: str, cwd: Path | None, user_dir: Path | None) -> str:
    if _NAME.fullmatch(name) is None or len(name) > _MAX_NAME:
        raise WorkflowCatalogError(
            "workflow name must be lowercase words separated by hyphens"
        )
    for directory, _scope in _workflow_dirs(cwd, user_dir):
        path = directory / f"{name}.star"
        if not path.is_file():
            continue
        text = _read_contained(path, [directory])
        _require_stem(path, text)
        return text
    raise WorkflowCatalogError(f"unknown workflow: {name}")


def _collect(
    directory: Path,
    scope: CatalogScope,
    chosen: dict[str, WorkflowSource],
    errors: list[str],
) -> None:
    try:
        files = _star_files(directory)
    except WorkflowCatalogError as exc:
        errors.append(f"{directory}: {exc}")
        return
    for path in files:
        try:
            source = _source(path, directory, scope)
        except WorkflowCatalogError as exc:
            errors.append(f"{path}: {exc}")
            continue
        if source.name not in chosen:
            chosen[source.name] = source


def _source(path: Path, directory: Path, scope: CatalogScope) -> WorkflowSource:
    text = _read_contained(path, [directory])
    spec = _require_stem(path, text)
    return WorkflowSource(
        name=spec.name,
        description=spec.description,
        when_to_use=spec.when_to_use,
        scope=scope,
        path=path,
    )


def _require_stem(path: Path, text: str) -> WorkflowSpec:
    try:
        spec = parse_workflow(text)
    except WorkflowScriptError as exc:
        raise WorkflowCatalogError(str(exc)) from exc
    if path.stem != spec.name:
        raise WorkflowCatalogError(
            f"file name {path.stem} does not match meta.name {spec.name}"
        )
    return spec


def _read_contained(path: Path, roots: list[Path]) -> str:
    if path.suffix.lower() != ".star":
        raise WorkflowCatalogError("workflow scripts use the .star extension")
    resolved = path.resolve()
    if not any(_within(resolved, root) for root in roots):
        raise WorkflowCatalogError("workflow path is outside the workflow directories")
    if not resolved.is_file():
        raise WorkflowCatalogError(f"workflow script does not exist: {path}")
    try:
        return resolved.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise WorkflowCatalogError(f"could not read {path}: {exc}") from exc


def _within(resolved: Path, root: Path) -> bool:
    try:
        resolved.relative_to(root.resolve())
    except (OSError, ValueError):
        return False
    return True


def _candidate(text: str, cwd: Path | None) -> Path:
    raw = Path(text)
    if raw.is_absolute():
        return raw
    if cwd is None:
        raise WorkflowCatalogError("script_path needs a working directory")
    return cwd / raw


def _path_roots(cwd: Path | None, user_dir: Path | None) -> list[Path]:
    roots = [directory for directory, _scope in _workflow_dirs(cwd, user_dir)]
    return roots


def _workflow_dirs(
    cwd: Path | None, user_dir: Path | None
) -> list[tuple[Path, CatalogScope]]:
    dirs: list[tuple[Path, CatalogScope]] = []
    if cwd is not None:
        for root in _project_roots(cwd):
            dirs.append((root / ".vibe" / "workflows", "project"))
    dirs.append((_user_dir(user_dir), "user"))
    dirs.append((Path(__file__).resolve().parent.parent / "builtins", "builtin"))
    return dirs


def _user_dir(user_dir: Path | None) -> Path:
    if user_dir is not None:
        return user_dir
    from store_root import store_root  # the server puts _shared on sys.path

    return store_root("mistty-workflows") / "workflows"


def _project_roots(cwd: Path) -> list[Path]:
    current = cwd.resolve()
    walked: list[Path] = []
    while True:
        walked.append(current)
        if (current / ".git").exists():
            return walked
        parent = current.parent
        if parent == current:
            return [cwd.resolve()]
        current = parent


def _star_files(directory: Path) -> list[Path]:
    if not directory.is_dir():
        return []
    try:
        entries = list(directory.iterdir())
    except OSError as exc:
        raise WorkflowCatalogError(str(exc)) from exc
    return sorted(
        path for path in entries if path.is_file() and path.suffix.lower() == ".star"
    )
