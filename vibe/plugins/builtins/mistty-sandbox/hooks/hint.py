"""post_tool hook: when the sandbox refused a write or a host, tell the model how to get it.

The hint goes after the shell's own output. It never retries the command.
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
from vibe_hook import read_event, respond  # noqa: E402


def event_command(tool_input: dict[str, object] | None) -> str | None:
    """The command the tool was asked to run, or None when the input names none."""
    if not isinstance(tool_input, dict):
        return None
    command = tool_input.get("command")
    return command if isinstance(command, str) else None


def output_text(output: dict[str, object] | None, plain: object) -> str | None:
    """The command's combined output, or None when it exited cleanly."""
    if not isinstance(output, dict):
        return str(plain or "")
    if output.get("returncode") == 0:
        return None
    return f"{output.get('stdout') or ''}\n{output.get('stderr') or ''}"


def hint(
    command: str | None, output: dict[str, object] | None, plain: object
) -> str | None:
    if command is None or not sandbox.is_wrapped(command):
        return None
    text = output_text(output, plain)
    if text is None:
        return None
    found = sandbox.denial(text)
    if found is None:
        return None
    config = sandbox.state_dir() / "config.toml"
    if found.host is not None:
        fix = f'The user can set network = "allow" in {config}.'
    else:
        fix = f"The user can add the folder to writable_paths in {config}."
    return f"{found.message}. {fix} Ask them; do not retry the command another way."


def main() -> None:
    event = read_event()
    text = hint(
        event_command(event.get("tool_input")),
        event.get("tool_output"),
        event.get("tool_output_text"),
    )
    if text is not None:
        respond({"hook_specific_output": {"additional_context": text}})


if __name__ == "__main__":
    main()
