#!/usr/bin/env python3
"""mistty-gov: set the mode and open the gates for one project folder.

Run it in your own terminal, never through the agent: the gate refuses any
tool call that names it. The folder is the one Vibe was started in, by default
the current directory.

    mistty-gov mode <name>       set the mode and close its gates
    mistty-gov approve [gate]    open one gate, or every gate of the mode
    mistty-gov yes <class>       release one shared class for one call, 120 seconds
    mistty-gov root-cause <text> record the root cause (debug mode)
    mistty-gov status            show the mode and the gates
    mistty-gov off               remove the state: the gate stops refusing
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Literal, assert_never

# Vibe digests the installed folder; a __pycache__ written into it breaks the pin.
sys.dont_write_bytecode = True

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hooks"))

import gates


def main(argv: list[str] | None = None) -> int:
    args = _arguments(argv)
    state = gates.load(args.project)
    command: Literal["mode", "approve", "yes", "root-cause", "status", "off"] = (
        args.command
    )
    match command:
        case "status":
            print(gates.status_text(state))
            return 0
        case "off":
            removed = gates.remove(args.project)
            print(_off_text(removed))
            return 0
        case "yes":
            print(_lease_text(args))
            return 0
        case "mode":
            new_state = _mode_state(args)
        case "approve":
            new_state = _approved_state(args, state)
        case "root-cause":
            new_state = _recorded_state(args, state)
        case unreachable:
            assert_never(unreachable)
    if new_state is None:
        return 2
    gates.save(new_state)
    print(gates.status_text(new_state))
    return 0


def _off_text(removed: bool) -> str:
    """What `off` did, and the mode config.toml still governs the folder with."""
    mode = gates.governed_mode()
    if mode is not None:
        return (
            "No state file left; config.toml governs every folder, so this one"
            f" runs in {mode} mode."
        )
    return "Gate off." if removed else "Gate was already off."


def _arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog=gates.CLI, description=__doc__.splitlines()[0]
    )
    parser.add_argument(
        "--project", type=Path, default=Path.cwd(), help="project folder"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    mode = commands.add_parser("mode", help="set the mode and close its gates")
    mode.add_argument("name", help=", ".join(gates.MODES))
    approve = commands.add_parser(
        "approve", help="open a gate, or every gate of the mode"
    )
    approve.add_argument("gate", nargs="?", choices=gates.GATES)
    yes = commands.add_parser("yes", help="release one shared class for one call")
    yes.add_argument(
        "cls", choices=gates.SHARED_CLASSES, help=", ".join(gates.SHARED_CLASSES)
    )
    cause = commands.add_parser("root-cause", help="record the root cause")
    cause.add_argument("text", nargs="+")
    commands.add_parser("status", help="show the mode and the gates")
    commands.add_parser("off", help="remove the state for this folder")
    return parser.parse_args(argv)


def _mode_state(args: argparse.Namespace) -> gates.State | None:
    """The state the mode command sets, or None when the name is unknown."""
    name = gates.parse_mode(args.name)
    if name is None:
        print(f"Unknown mode {args.name!r}. Modes: {', '.join(gates.MODES)}.")
        return None
    return gates.State(project=str(gates.project_key(args.project)), mode=name)


def _approved_state(
    args: argparse.Namespace, state: gates.State | None
) -> gates.State | None:
    """The state after the approve command, or None when the gate is off."""
    if state is None:
        print(f"Gate off: set a mode first, for example `{gates.CLI} mode work`.")
        return None
    wanted = [args.gate] if args.gate else list(gates.MODE_GATES[state.mode])
    if "root-cause" in wanted and not state.root_cause.strip():
        print(f'Record the root cause instead: `{gates.CLI} root-cause "<text>"`.')
        return None
    approved = [*state.approved, *(g for g in wanted if g not in state.approved)]
    return gates.State(
        project=state.project,
        mode=state.mode,
        approved=approved,
        root_cause=state.root_cause,
    )


def _recorded_state(args: argparse.Namespace, state: gates.State | None) -> gates.State:
    """The state after the root-cause command; debug mode when none was set."""
    if state is None:
        state = gates.State(project=str(gates.project_key(args.project)), mode="debug")
    approved = (
        state.approved
        if "root-cause" in state.approved
        else [*state.approved, "root-cause"]
    )
    return gates.State(
        project=state.project,
        mode=state.mode,
        approved=approved,
        root_cause=" ".join(args.text),
    )


def _lease_text(args: argparse.Namespace) -> str:
    """Write the user's yes for one class and say what it releases."""
    project = gates.project_key(args.project)
    gates.grant_lease(project, args.cls)
    return (
        f"One {args.cls} call is released within {gates.LEASE_SECONDS:.0f} seconds, "
        "then the gate asks again."
    )


if __name__ == "__main__":
    sys.exit(main())
