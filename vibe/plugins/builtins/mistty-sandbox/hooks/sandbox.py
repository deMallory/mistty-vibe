"""Wrap an approved shell command in an OS sandbox: sandbox-exec on macOS, bwrap on Linux.

Ported from the shell sandbox of the Mistral Vibe 2.x fork (Apache 2.0). Reads
stay open. Writes go only to the session folder, its git worktree, a linked
worktree's share of the git dir, temp dirs and the configured paths. Network is
allowed unless the config denies it. A missing binary runs the command
unsandboxed and says so.

The person turns the wrap on with the `[sandbox]` table in config.toml, which
this plugin owns as MISTTy 2.x did: the table's presence is the signal, and
`enabled = false` turns it back off. Keys the table leaves out come from
$VIBE_HOME/mistty-hub/sandbox/config.toml (default ~/.vibe/mistty-hub/sandbox/),
which stays the fallback for a config that sets no table.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import functools
import hashlib
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import tomllib

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_shared"))

from config_tables import config_table  # noqa: E402

ALLOW = "allow"
DENY = "deny"

PLUGIN_NAME = "mistty-sandbox"
# The config.toml table this plugin owns, restoring MISTTy 2.x: enabled,
# writable_paths and network, in the person's own config.
SANDBOX_TABLE = "sandbox"

WINDOWS_NOTICE = "Windows has no shell sandbox; the command ran unsandboxed"
MISSING_SEATBELT = "sandbox-exec is not installed; the command ran unsandboxed"
MISSING_BWRAP = "bwrap is not installed; the command ran unsandboxed"
OTHER_PLATFORM = "this platform has no shell sandbox; the command ran unsandboxed"
SANDBOXED_NOTICE = "sandboxed: writes limited to the worktree"

_OPERATION_NOT_PERMITTED = re.compile(
    r"^(?P<prog>[^:\n]+):\s*(?P<path>.+):\s*Operation not permitted\s*$", re.MULTILINE
)
_QUOTED_PERMISSION = re.compile(
    r"cannot [^:\n]*'([^']+)': Permission denied", re.IGNORECASE
)
_HOST_DENIED = re.compile(
    r"Could not resolve host:?\s+([A-Za-z0-9._-]+)", re.IGNORECASE
)

_TEMP_ROOTS = (
    "/tmp",
    "/private/tmp",
    "/var/tmp",
    "/private/var/tmp",
    "/var/folders",
    "/private/var/folders",
    "/dev/shm",
)
_GIT_TIMEOUT_SECONDS = 2


@dataclass(frozen=True)
class Config:
    enabled: bool = False
    writable_paths: tuple[str, ...] = ()
    network: str = ALLOW


@dataclass(frozen=True)
class Policy:
    enabled: bool
    network: str
    writable: tuple[str, ...]


@dataclass(frozen=True)
class Wrap:
    command: str
    notice: str | None
    sandboxed: bool


@dataclass(frozen=True)
class Denial:
    message: str
    path: str | None = None
    host: str | None = None


def state_dir() -> Path:
    home = os.environ.get("VIBE_HOME")
    base = Path(home).expanduser() if home else Path.home() / ".vibe"
    return base / "mistty-hub" / "sandbox"


def load_config(path: Path | None = None) -> Config:
    """The user's config: config.toml's [sandbox] table over the plugin's file.

    The table's presence turns the wrap on, and its keys win, `enabled`
    included; a key it leaves out keeps the private file's value. No table keeps
    the file's own `enabled`, and a missing or unreadable file keeps the wrap
    off.
    """
    file_config = _file_config(path)
    table = config_table(PLUGIN_NAME, SANDBOX_TABLE)
    if not table:
        return file_config
    enabled = table.get("enabled")
    writable = table.get("writable_paths")
    network = table.get("network")
    return Config(
        enabled=enabled if isinstance(enabled, bool) else True,
        writable_paths=_string_items(writable)
        if isinstance(writable, list)
        else file_config.writable_paths,
        network=DENY
        if (network if isinstance(network, str) else file_config.network) == DENY
        else ALLOW,
    )


def has_config_table() -> bool:
    """Whether the person configured the sandbox in config.toml."""
    return bool(config_table(PLUGIN_NAME, SANDBOX_TABLE))


def config_source() -> str:
    """Where the person changes the sandbox: config.toml when they set the table."""
    if has_config_table():
        return "the [sandbox] table of your config.toml"
    return str(state_dir() / "config.toml")


def _file_config(path: Path | None = None) -> Config:
    """The plugin's own config.toml. A missing or unreadable file is off."""
    try:
        raw = tomllib.loads(
            (path or state_dir() / "config.toml").read_text(encoding="utf-8")
        )
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError):
        return Config()
    network = raw.get("network", ALLOW)
    return Config(
        enabled=raw.get("enabled") is True,
        writable_paths=_string_items(raw.get("writable_paths", [])),
        network=DENY if network == DENY else ALLOW,
    )


def _string_items(values: list[object] | None) -> tuple[str, ...]:
    """Only the string entries of a raw config list."""
    if not isinstance(values, list):
        return ()
    return tuple(value for value in values if isinstance(value, str))


def decide(cwd: Path, config: Config) -> Policy:
    if not config.enabled:
        return Policy(enabled=False, network=config.network, writable=())
    roots = [str(cwd)]
    worktree = git_worktree_root(str(cwd))
    if worktree is not None:
        roots.append(worktree)
    roots.extend(git_linked_worktree_paths(str(cwd)))
    roots.extend(_temp_roots())
    roots.extend(config.writable_paths)
    return Policy(
        enabled=True, network=config.network, writable=expand_write_roots(roots)
    )


def policy_for_paths(paths: Sequence[str], *, network: str = ALLOW) -> Policy:
    return Policy(enabled=True, network=network, writable=expand_write_roots(paths))


def wrap_command(
    command: str, *, cwd: Path, policy: Policy, platform: str = sys.platform
) -> Wrap:
    """The command to run instead, or the original one with a notice."""
    if not policy.enabled:
        return Wrap(command, None, False)
    if platform == "win32":
        return Wrap(command, WINDOWS_NOTICE, False)
    if platform == "darwin":
        return _wrap_with_seatbelt(command, policy)
    if platform.startswith("linux"):
        return _wrap_with_bwrap(command, cwd=cwd, policy=policy)
    return Wrap(command, OTHER_PLATFORM, False)


def _wrap_with_seatbelt(command: str, policy: Policy) -> Wrap:
    binary = shutil.which("sandbox-exec")
    if binary is None:
        return Wrap(command, MISSING_SEATBELT, False)
    profile = write_profile(seatbelt_profile(policy))
    argv = [binary, "-f", str(profile), _shell(), "-c", command]
    return Wrap(shlex.join(argv), SANDBOXED_NOTICE, True)


def _wrap_with_bwrap(command: str, *, cwd: Path, policy: Policy) -> Wrap:
    binary = shutil.which("bwrap")
    if binary is None:
        return Wrap(command, MISSING_BWRAP, False)
    argv = bwrap_argv([_shell(), "-c", command], cwd=cwd, policy=policy, bwrap=binary)
    return Wrap(shlex.join(argv), SANDBOXED_NOTICE, True)


def seatbelt_profile(policy: Policy) -> str:
    lines = [
        "(version 1)",
        "(deny default)",
        "(allow process*)",
        "(allow signal)",
        "(allow sysctl-read)",
        "(allow mach*)",
        "(allow ipc*)",
        "(allow system-socket)",
        "(allow file-read*)",
        "(allow file-map-executable)",
        "(allow file-ioctl)",
        '(allow file-write* (subpath "/dev"))',
    ]
    lines.extend(
        f"(allow file-write* (subpath {_seatbelt_string(path)}))"
        for path in policy.writable
    )
    lines.append("(deny network*)" if policy.network == DENY else "(allow network*)")
    return "\n".join(lines)


def write_profile(text: str) -> Path:
    """One profile file per distinct policy, named by its hash and written once.

    A file keeps the command on the approval card short.
    """
    folder = state_dir() / "profiles"
    path = folder / f"{hashlib.sha256(text.encode()).hexdigest()}.sb"
    if not path.is_file():
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w", dir=folder, suffix=".tmp", delete=False, encoding="utf-8"
        ) as handle:
            handle.write(text)
        os.replace(handle.name, path)
    return path


def bwrap_argv(
    argv: Sequence[str], *, cwd: Path, policy: Policy, bwrap: str = "bwrap"
) -> list[str]:
    command = [bwrap, "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc"]
    for path in _bind_sources(policy.writable):
        command.extend(("--bind", path, path))
    command.append("--die-with-parent")
    if policy.network == DENY:
        command.append("--unshare-net")
    command.extend(("--chdir", str(cwd), "--", *argv))
    return command


def is_wrapped(command: str) -> bool:
    try:
        first = shlex.split(command)[:1]
    except ValueError:
        return False
    return bool(first) and Path(first[0]).name in {"sandbox-exec", "bwrap"}


def denial(text: str) -> Denial | None:
    match = _OPERATION_NOT_PERMITTED.search(text)
    if match is not None and (path := match.group("path").strip()):
        return Denial(f"sandbox denied write to {path}", path=path)
    quoted = _QUOTED_PERMISSION.search(text)
    if quoted is not None:
        path = quoted.group(1)
        return Denial(f"sandbox denied write to {path}", path=path)
    host = _HOST_DENIED.search(text)
    if host is None:
        return None
    name = host.group(1).rstrip(".")
    return Denial(f"sandbox denied network to {name}", host=name)


@functools.lru_cache(maxsize=128)
def git_worktree_root(cwd: str) -> str | None:
    out = _git(cwd, "rev-parse", "--show-toplevel")
    return out.strip() or None if out is not None else None


def git_linked_worktree_paths(
    cwd: str, *, per_file: bool | None = None
) -> tuple[str, ...]:
    """The paths a commit writes outside a linked worktree's own directory.

    A linked worktree keeps its index and HEAD in the primary checkout's
    `.git/worktrees/<name>/`. A commit also writes new objects and moves the
    checked-out branch, which live in the shared git dir. Nothing else there is
    returned: not `config`, not `hooks`, not other worktrees, not other branches.

    Seatbelt can scope a write to one file, so the branch ref, its lock and its
    reflog come back as files. Bubblewrap binds only existing paths and a rename
    onto a bind mount fails, so there the ref's parent dirs come back.
    """
    out = _git(
        cwd,
        "rev-parse",
        "--path-format=absolute",
        "--git-dir",
        "--git-common-dir",
        "--symbolic-full-name",
        "HEAD",
    )
    if out is None:
        return ()
    git_dir, common_dir, ref = (*out.splitlines(), "", "", "")[:3]
    if not git_dir.strip() or not common_dir.strip():
        return ()
    git = Path(os.path.realpath(git_dir.strip()))
    common = Path(os.path.realpath(common_dir.strip()))
    if git == common or git.parent != common / "worktrees":
        return ()
    paths = [str(git), str(common / "objects")]
    branch = ref.strip()
    if _is_branch_ref(branch):
        files = per_file if per_file is not None else sys.platform != "linux"
        paths.extend(_ref_paths(common, branch, per_file=files))
    return tuple(paths)


def expand_write_roots(paths: Sequence[str]) -> tuple[str, ...]:
    ordered: dict[str, None] = {}
    for raw in paths:
        for variant in _path_variants(raw):
            ordered.setdefault(variant)
    return tuple(ordered)


def _git(cwd: str, *args: str) -> str | None:
    try:
        completed = subprocess.run(
            ["git", "-C", cwd, *args],
            check=False,
            capture_output=True,
            text=True,
            timeout=_GIT_TIMEOUT_SECONDS,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return completed.stdout if completed.returncode == 0 else None


def _shell() -> str:
    # The model writes for Vibe's bash tool, so keep bash syntax working.
    return "/bin/bash" if Path("/bin/bash").exists() else "/bin/sh"


def _is_branch_ref(ref: str) -> bool:
    return ref.startswith("refs/heads/") and all(
        part not in {"", ".", ".."} for part in ref.split("/")
    )


def _ref_paths(common: Path, ref: str, *, per_file: bool) -> tuple[str, ...]:
    loose = common / ref
    reflog = common / "logs" / ref
    if per_file:
        return (str(loose), f"{loose}.lock", str(reflog))
    return (str(loose.parent), str(reflog.parent))


def _temp_roots() -> tuple[str, ...]:
    roots = [tempfile.gettempdir()]
    roots.extend(
        value for name in ("TMPDIR", "TMP", "TEMP") if (value := os.environ.get(name))
    )
    roots.extend(_TEMP_ROOTS)
    return tuple(roots)


def _path_variants(raw: str) -> tuple[str, ...]:
    text = str(raw).strip()
    if not text:
        return ()
    expanded = os.path.abspath(os.path.expanduser(text))
    try:
        resolved = os.path.realpath(expanded)
    except (OSError, ValueError):
        resolved = expanded
    variants = [expanded, resolved]
    for item in (expanded, resolved):
        variants.extend(_private_twins(item))
    return tuple(dict.fromkeys(variants))


def _private_twins(path: str) -> tuple[str, ...]:
    # macOS links /tmp and /var into /private; Seatbelt matches the real path.
    if path.startswith(("/var/", "/tmp")):
        return ("/private" + path,)
    if path.startswith(("/private/var/", "/private/tmp")):
        return (path.removeprefix("/private"),)
    return ()


def _bind_sources(paths: Sequence[str]) -> tuple[str, ...]:
    seen: list[str] = []
    for path in paths:
        if not path or path == "/" or path in seen:
            continue
        try:
            if Path(path).exists():
                seen.append(path)
        except (OSError, ValueError):
            continue
    return tuple(seen)


def _seatbelt_string(path: str) -> str:
    escaped = path.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'
