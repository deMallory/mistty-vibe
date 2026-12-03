"""Terminal entry points for the bundled hub plugin CLIs, on the mistty3 home.

The bundled plugins ship terminal CLIs (mistty-gov, the decisions CLI, the
memory CLI) that resolve their store root as `VIBE_HOME`, else the home
recovered from `PLUGIN_DATA`, else `~/.vibe`. Run from a plain terminal the
last branch wins, so the CLIs would write to the official Vibe home while a
mistty3 session reads `the mistty3 home`.

These entry points close that gap without touching a vendored file: they
default `VIBE_HOME` to `the mistty3 home` when the variable is unset or empty,
honor an explicit `VIBE_HOME`, and run the vendored CLI unchanged. Kept as
tiny as `mistty3_launcher.py`: stdlib only plus the launcher's
`MISTTY3_HOME`, so the CLIs and the session can never split homes.
"""

from __future__ import annotations

import os
from pathlib import Path
import runpy
import sys

from vibe.cli.mistty3_launcher import MISTTY3_HOME

_BUILTIN_PLUGINS = Path(__file__).resolve().parents[1] / "plugins" / "builtins"


def default_home() -> None:
    """Point `VIBE_HOME` at the mistty3 home when the terminal set nothing.

    An explicit `VIBE_HOME` always wins: a terminal the person pointed at
    another home keeps that home.
    """
    if not os.environ.get("VIBE_HOME"):
        os.environ["VIBE_HOME"] = str(MISTTY3_HOME)


def _run(plugin: str, script: str) -> None:
    default_home()
    cli = _BUILTIN_PLUGINS / plugin / "bin" / script
    sys.argv[0] = str(cli)
    # The vendored scripts guard their work on `__name__ == "__main__"` and
    # exit through sys.exit; SystemExit carries their exit code through.
    runpy.run_path(str(cli), run_name="__main__")


def mistty_gov() -> None:
    _run("mistty-gates", "mistty-gov.py")


def mistty_decisions() -> None:
    _run("mistty-decisions", "decisions.py")


def mistty_memory() -> None:
    _run("mistty-memory", "mistty-memory.py")
