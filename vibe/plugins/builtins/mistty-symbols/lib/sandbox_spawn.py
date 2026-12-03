"""The sandbox a language server runs in (ADR 0036), ported from 2.x.

The 2.x code navigation profile lives beside the shell sandbox because it is a
different property: independent of any user sandbox config, network denied,
secrets unread, the workspace read-only. The mistty-sandbox plugin of this
repo wraps shell commands for the agent's own tool calls; it cannot express
this profile, so the port keeps it here rather than re-inventing a sandbox:
the rules are the 2.x ones, unchanged.

``prepare_code_nav_spawn`` never returns an argv unwrapped: None means
``unavailable`` and no spawn at all.
"""

from __future__ import annotations

from collections.abc import Sequence
import os
from pathlib import Path
import shutil
import sys
import tempfile

from store_root import vibe_home

_SANDBOX_EXEC = "/usr/bin/sandbox-exec"
_TEMP_ROOTS = (
    "/tmp",
    "/private/tmp",
    "/var/tmp",
    "/private/var/tmp",
    "/var/folders",
    "/private/var/folders",
    "/dev/shm",
)
_CODE_NAV_HOME_SECRETS = (
    "~/.ssh",
    "~/.gnupg",
    "~/.aws",
    "~/.azure",
    "~/.config/gcloud",
    "~/.config/gh",
    "~/.docker",
    "~/.kube",
    "~/.netrc",
    "~/.npmrc",
    "~/.pypirc",
    "~/.cargo/credentials",
    "~/.cargo/credentials.toml",
    "~/Library/Keychains",
)


def code_nav_secret_paths() -> tuple[str, ...]:
    """Paths a language server never reads or writes (ADR 0036).

    The Vibe home comes from the same source as the daemon's run dir, so an
    env override moves the cover along with the socket.
    """
    home_secrets = (os.path.expanduser(path) for path in _CODE_NAV_HOME_SECRETS)
    return (str(vibe_home()), *home_secrets)


def code_nav_search_path(root: Path) -> str:
    """``PATH`` without relative, empty or workspace entries.

    A binary inside the root is project-controlled, so it must not be found.
    """
    workspace = Path(os.path.realpath(root))
    kept = (
        entry
        for entry in os.environ.get("PATH", "").split(os.pathsep)
        if os.path.isabs(entry)
        and not Path(os.path.realpath(entry)).is_relative_to(workspace)
    )
    return os.pathsep.join(kept)


def code_nav_profile(
    root: Path, *, target_dir: Path | None = None, dev_null: bool = False
) -> str:
    """Seatbelt profile for a language server, independent of any sandbox config.

    Rule order is the security property: the last match wins, and the root or
    the Vibe home can sit under a temp root. ``target_dir`` and ``dev_null`` are
    for rust-analyzer alone: a build script that opens ``/dev/null`` for writing
    fails without the rule, and its generated items then answer empty for good.
    """
    lines = [
        "(version 1)",
        "(deny default)",
        "(allow process-fork)",
        "(allow process-exec)",
        "(allow signal (target same-sandbox))",
        "(allow sysctl-read)",
        "(allow file-read*)",
    ]
    for path in _expand_write_roots(_temp_roots()):
        lines.append(f"(allow file-write* (subpath {_seatbelt_string(path)}))")
    if target_dir is not None:
        for path in _path_variants(str(target_dir)):
            lines.append(f"(allow file-write* (subpath {_seatbelt_string(path)}))")
    if dev_null:
        lines.append('(allow file-write-data (literal "/dev/null"))')
    for path in _expand_write_roots(code_nav_secret_paths()):
        lines.append(
            f"(deny file-read* file-write* (subpath {_seatbelt_string(path)}))"
        )
    for path in _path_variants(str(root)):
        lines.append(f"(deny file-write* (subpath {_seatbelt_string(path)}))")
    lines.append("(deny network*)")
    return "\n".join(lines)


def code_nav_bwrap_argv(
    argv: Sequence[str],
    *,
    root: Path,
    target_dir: Path | None = None,
    cwd: Path | None = None,
    bwrap: str = "bwrap",
) -> list[str]:
    """Bubblewrap argv for a language server, independent of any sandbox config.

    Later mounts cover earlier ones, so the order matches the Seatbelt rules.
    ``--unshare-all`` does not stop a path Unix socket: only the Vibe home
    cover keeps a client away from the daemon's socket. ``cwd`` is where the
    server starts when that is not ``root``: rustup picks its toolchain file
    from there.
    """
    command = [bwrap, "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc"]
    writable = (
        _temp_roots() if target_dir is None else (*_temp_roots(), str(target_dir))
    )
    for path in _bind_sources(_expand_write_roots(writable)):
        command.extend(("--bind", path, path))
    real_root = os.path.realpath(root)
    command.extend(("--ro-bind", real_root, real_root))
    command.extend(_bwrap_secret_covers())
    command.extend(("--unshare-all", "--new-session", "--die-with-parent"))
    command.extend(("--chdir", str(cwd or root), "--", *argv))
    return command


def prepare_code_nav_spawn(
    argv: Sequence[str],
    *,
    root: Path,
    target_dir: Path | None = None,
    dev_null: bool = False,
    cwd: Path | None = None,
) -> tuple[str, ...] | None:
    """The wrapped argv, or None when the profile cannot hold.

    None means ``unavailable`` and no spawn: this never returns ``argv``
    unwrapped. ``dev_null`` changes macOS only: ``--dev /dev`` already gives
    Linux that write.
    """
    if _root_inside_a_secret(root) or (
        target_dir is not None and _target_refused(target_dir, root)
    ):
        return None
    if sys.platform == "darwin":
        if not os.access(_SANDBOX_EXEC, os.X_OK):
            return None
        profile = code_nav_profile(root, target_dir=target_dir, dev_null=dev_null)
        return (_SANDBOX_EXEC, "-p", profile, "--", *argv)
    if sys.platform != "linux" or not vibe_home().is_dir():
        # bwrap cannot cover a missing path, and the socket appears there later.
        return None
    bwrap = shutil.which("bwrap", path=code_nav_search_path(root))
    if bwrap is None:
        return None
    return tuple(
        code_nav_bwrap_argv(
            argv, root=root, target_dir=target_dir, cwd=cwd, bwrap=bwrap
        )
    )


def _temp_roots() -> tuple[str, ...]:
    roots = [tempfile.gettempdir()]
    for name in ("TMPDIR", "TMP", "TEMP"):
        if value := os.environ.get(name):
            roots.append(value)
    roots.extend(_TEMP_ROOTS)
    return tuple(roots)


def _expand_write_roots(paths: Sequence[str]) -> tuple[str, ...]:
    ordered: list[str] = []
    seen: set[str] = set()
    for raw in paths:
        for variant in _path_variants(raw):
            if variant in seen:
                continue
            seen.add(variant)
            ordered.append(variant)
    return tuple(ordered)


def _path_variants(raw: str) -> tuple[str, ...]:
    text = str(raw).strip()
    if not text:
        return ()
    expanded = os.path.abspath(os.path.expanduser(text))
    try:
        resolved = os.path.realpath(expanded)
    except OSError:
        resolved = expanded
    variants = [expanded, resolved]
    for item in (expanded, resolved):
        variants.extend(_private_twins(item))
    return tuple(dict.fromkeys(variants))


def _private_twins(path: str) -> tuple[str, ...]:
    twins: list[str] = []
    if path.startswith("/var/") or path.startswith("/tmp"):
        twins.append("/private" + path)
    if path.startswith("/private/var/") or path.startswith("/private/tmp"):
        twins.append(path.removeprefix("/private"))
    return tuple(twins)


def _bind_sources(paths: Sequence[str]) -> tuple[str, ...]:
    seen: list[str] = []
    for path in paths:
        if not path or path == "/":
            continue
        candidate = Path(path)
        try:
            exists = candidate.exists()
        except OSError:
            continue
        if exists and path not in seen:
            seen.append(path)
    return tuple(seen)


def _bwrap_secret_covers() -> list[str]:
    covers: list[str] = []
    seen: set[str] = set()
    for raw in code_nav_secret_paths():
        # A symlinked secret is covered at its target, which hides both names.
        real = os.path.realpath(raw)
        if real in seen:
            continue
        seen.add(real)
        if os.path.isdir(real):
            covers.extend(("--tmpfs", real))
        elif os.path.exists(real):
            covers.extend(("--ro-bind", "/dev/null", real))
    return covers


def _root_inside_a_secret(root: Path) -> bool:
    real_root = Path(os.path.realpath(root))
    return any(
        real_root.is_relative_to(os.path.realpath(secret))
        for secret in code_nav_secret_paths()
    )


def _target_refused(target_dir: Path, root: Path) -> bool:
    real_target = Path(os.path.realpath(target_dir))
    return real_target.is_relative_to(os.path.realpath(root)) or any(
        real_target.is_relative_to(os.path.realpath(secret))
        for secret in code_nav_secret_paths()
    )


def _seatbelt_string(path: str) -> str:
    escaped = path.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'
