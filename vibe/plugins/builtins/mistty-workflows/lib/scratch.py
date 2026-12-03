from __future__ import annotations

from pathlib import Path

from signals import WorkflowScriptError
from store import _atomic_write

MAX_SCRATCH_FILES = 64
MAX_SCRATCH_FILE_BYTES = 10 * 1024 * 1024
MAX_SCRATCH_TOTAL_BYTES = 64 * 1024 * 1024
_MAX_SCRATCH_NAME_BYTES = 255
_REFERENCE_PREFIX = "scratch/"


class ScratchStore:
    """Run-scoped scratch files for workflow scripts.

    A name must be a single relative path component, so nothing outside the
    run's scratch directory is reachable. Writes are atomic and symlinks are
    rejected in the directory and on the target.
    """

    def __init__(self, root: Path) -> None:
        self.root = root

    def write(self, name: str, content: str) -> str:
        path = self._path(name)
        if len(content.encode("utf-8")) > MAX_SCRATCH_FILE_BYTES:
            raise WorkflowScriptError(
                f"scratch file exceeds {MAX_SCRATCH_FILE_BYTES} byte limit"
            )
        _reject_symlink_dir(self.root)
        self.root.mkdir(parents=True, exist_ok=True)
        if path.is_symlink():
            raise WorkflowScriptError(f"scratch file must not be a symlink: {name}")
        other_files, other_bytes = self._usage(replacing=path)
        target_exists = path.is_file() and not path.is_symlink()
        resulting_files = other_files + (0 if target_exists else 1)
        resulting_bytes = other_bytes + len(content.encode("utf-8"))
        if resulting_files > MAX_SCRATCH_FILES:
            raise WorkflowScriptError(
                f"scratch file quota exceeded (maximum {MAX_SCRATCH_FILES})"
            )
        if resulting_bytes > MAX_SCRATCH_TOTAL_BYTES:
            raise WorkflowScriptError(
                f"scratch byte quota exceeded (maximum {MAX_SCRATCH_TOTAL_BYTES})"
            )
        _atomic_write(path, content)
        return f"{_REFERENCE_PREFIX}{name}"

    def read(self, name: str) -> str:
        path = self._path(name)
        _reject_symlink_dir(self.root)
        if path.is_symlink():
            raise WorkflowScriptError(f"scratch file must not be a symlink: {name}")
        if not path.is_file():
            raise WorkflowScriptError(f"scratch file does not exist: {name}")
        if path.stat().st_size > MAX_SCRATCH_FILE_BYTES:
            raise WorkflowScriptError(
                f"scratch file exceeds {MAX_SCRATCH_FILE_BYTES} byte read limit"
            )
        try:
            return path.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise WorkflowScriptError(f"scratch file is not UTF-8: {exc}") from exc

    def path_of(self, name: str) -> Path:
        """The resolved absolute path of one scratch file, to name in a prompt.

        Takes a bare name or the ``scratch/<name>`` reference ``write``
        returns. The file need not exist yet.
        """
        if isinstance(name, str):
            name = name.removeprefix(_REFERENCE_PREFIX)
        path = self._path(name)
        _reject_symlink_dir(self.root)
        if path.is_symlink():
            raise WorkflowScriptError(f"scratch file must not be a symlink: {name}")
        return self.root.resolve() / name

    def _path(self, name: str) -> Path:
        if not isinstance(name, str):
            raise WorkflowScriptError("scratch file name must be a string")
        _reject_bad_name(name)
        if len(name.encode("utf-8")) > _MAX_SCRATCH_NAME_BYTES:
            raise WorkflowScriptError(
                f"scratch file name exceeds {_MAX_SCRATCH_NAME_BYTES} bytes"
            )
        return self.root / name

    def _usage(self, replacing: Path) -> tuple[int, int]:
        if not self.root.is_dir():
            return 0, 0
        files = 0
        total = 0
        for entry in self.root.iterdir():
            if entry.is_symlink():
                raise WorkflowScriptError(
                    f"scratch directory contains a symlink: {entry.name}"
                )
            if entry.is_file() and entry != replacing:
                files += 1
                total += entry.stat().st_size
        return files, total


def list_artifacts(root: Path) -> list[tuple[str, int]]:
    """The run's scratch file names and sizes, sorted by name.

    Tolerant where ScratchStore is strict: a feed composing a view must not
    fail on a symlink, a directory entry, or a file that vanishes mid-listing.
    """
    if not root.is_dir() or root.is_symlink():
        return []
    artifacts: list[tuple[str, int]] = []
    for entry in sorted(root.iterdir(), key=lambda item: item.name):
        try:
            if entry.is_symlink() or not entry.is_file():
                continue
            artifacts.append((entry.name, entry.stat().st_size))
        except OSError:
            continue
    return artifacts


def _reject_bad_name(name: str) -> None:
    bad = f"scratch file name must be a single relative path component, got: {name}"
    if not name or name in {".", ".."}:
        raise WorkflowScriptError(bad)
    if "/" in name or "\\" in name or "\x00" in name or Path(name).is_absolute():
        raise WorkflowScriptError(bad)


def _reject_symlink_dir(root: Path) -> None:
    if root.is_symlink():
        raise WorkflowScriptError(f"scratch directory must not be a symlink: {root}")
