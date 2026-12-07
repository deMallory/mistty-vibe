"""The `mistty3` entry point: MISTTy 3.x on its own home.

Sets `VIBE_HOME` to `~/.mistty3` before the Rust TUI (and the app-server it
spawns) starts, so a 3.x session never reads or writes the official `vibe`
home (`~/.vibe`) or the 2.x MISTTy home (`~/.mistty`). Kept as tiny as
`launcher.py`: stdlib plus ``vibe.utils.toml_writer`` only, no other imports
from the rest of the package.

The variable is set unconditionally: a `VIBE_HOME` inherited from the parent
environment must not redirect a 3.x session into another home.

The session's plugin data sits under `<home>/logs/session/plugins/data/`,
outside every workdir, so reading a bundled knowledge page (the mistty-style
voice page, for one) stops on a read approval the person must repeat. The
launcher therefore seeds a recursive read grant over that one tree into
`<home>/config.toml` under `[tools.read_file] allowlist`, where the config
layer and the app's own "Always allow" saves share one list. The seeding is
idempotent: every existing entry survives and the grant is appended only
when missing. Reads outside the plugin data tree keep asking (MTY-1197).
"""

from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import tomllib

from vibe.utils.toml_writer import dump_toml

MISTTY3_HOME = Path.home() / ".mistty3"

_GRANT_PREFIX = "vibe-path:directory_recursive:"


def _plugin_data_grant() -> str:
    return _GRANT_PREFIX + str(MISTTY3_HOME / "logs" / "session" / "plugins" / "data")


def _seed_read_allowlist() -> None:
    """Append the plugin-data read grant to the user config, idempotently.

    Never breaks the launch: an unreadable or malformed config file is left
    as it is, and the person keeps approving plugin-data reads by hand.
    """
    config_path = MISTTY3_HOME / "config.toml"
    try:
        data = (
            tomllib.loads(config_path.read_text(encoding="utf-8"))
            if config_path.exists()
            else {}
        )
    except (OSError, tomllib.TOMLDecodeError):
        return
    if not isinstance(data, dict):
        return

    tools = data.get("tools")
    if not isinstance(tools, dict):
        tools = {}
        data["tools"] = tools
    read_file = tools.get("read_file")
    if not isinstance(read_file, dict):
        read_file = {}
        tools["read_file"] = read_file
    allowlist = read_file.get("allowlist")
    if allowlist is None:
        allowlist = []
    elif not isinstance(allowlist, list):
        # The key is the user's, in a shape the config layer may yet reject:
        # leave it alone rather than guess at rewriting it.
        return
    grant = _plugin_data_grant()
    if any(entry == grant for entry in allowlist):
        return
    read_file["allowlist"] = [*allowlist, grant]

    tmp_path: Path | None = None
    try:
        config_path.parent.mkdir(parents=True, exist_ok=True)
        handle = tempfile.NamedTemporaryFile(
            mode="wb",
            dir=config_path.parent,
            prefix=f".{config_path.name}.",
            suffix=".tmp",
            delete=False,
        )
        tmp_path = Path(handle.name)
        with handle:
            dump_toml(data, handle)
            handle.flush()
            os.fsync(handle.fileno())
        tmp_path.replace(config_path)
    except OSError:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass


def main() -> None:
    os.environ["VIBE_HOME"] = str(MISTTY3_HOME)
    _seed_read_allowlist()
    from vibe.cli.launcher import exec_rust_cli

    exec_rust_cli(sys.argv[1:])
