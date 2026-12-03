"""pre_tool hook: run bash and process.start commands inside the OS sandbox.

Vibe checks approval against the rewritten command, so an allowlisted command
asks once wrapped. Silent while the wrap is off, which is the default.
"""

from __future__ import annotations

from pathlib import Path
import sys

# Vibe digests the installed folder; a __pycache__ written into it breaks the pin.
sys.dont_write_bytecode = True

_HERE = Path(__file__).resolve().parent
# Installed, shared code is vendored into _shared/; in the hub it sits in shared/python/.
for _candidate in (_HERE.parent / "_shared", _HERE.parents[3] / "shared" / "python"):
    if _candidate.is_dir():
        sys.path.insert(0, str(_candidate))
        break
sys.path.insert(0, str(_HERE))

import sandbox  # noqa: E402
from vibe_hook import project_dir, read_event, respond  # noqa: E402

FAILED_NOTICE = "the sandbox hook failed; the command ran unsandboxed"


def main() -> None:
    event = read_event()
    folder = project_dir(event)
    if folder is None:
        return
    tool_input: dict[str, object] | None = event.get("tool_input")
    if not isinstance(tool_input, dict):
        return
    command = tool_input.get("command")
    if (
        not isinstance(command, str)
        or not command.strip()
        or sandbox.is_wrapped(command)
    ):
        return
    rewrite_or_notice(tool_input, command, folder)


def rewrite_or_notice(
    tool_input: dict[str, object], command: str, folder: Path
) -> None:
    """Answer with the sandboxed command, or the notice that keeps the run bare."""
    config = sandbox.load_config()
    if not config.enabled:
        return
    try:
        wrap = sandbox.wrap_command(
            command, cwd=folder, policy=sandbox.decide(folder, config)
        )
    except Exception:  # noqa: BLE001 - the user must hear the command ran bare
        respond({"system_message": FAILED_NOTICE})
        return
    if wrap.sandboxed:
        respond({
            "hook_specific_output": {
                "tool_input": {**tool_input, "command": wrap.command}
            },
            "system_message": wrap.notice,
        })
    elif wrap.notice:
        respond({"system_message": wrap.notice})


if __name__ == "__main__":
    main()
