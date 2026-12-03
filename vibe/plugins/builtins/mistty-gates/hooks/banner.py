"""pre_agent hook: tell the model the mode and the gate it waits on.

Silent when the gate is off, so the plugin costs nothing in a folder with no mode.
"""

from __future__ import annotations

from pathlib import Path
import sys

# Vibe digests the installed folder; a __pycache__ written into it breaks the pin.
sys.dont_write_bytecode = True

sys.path.insert(0, str(Path(__file__).resolve().parent))

import gates
from vibe_hook import project_dir, read_event, respond


def main() -> None:
    folder = project_dir(read_event())
    state = gates.load(folder) if folder is not None else None
    if state is not None:
        respond({"hook_specific_output": {"additional_context": gates.banner(state)}})


if __name__ == "__main__":
    main()
