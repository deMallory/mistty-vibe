"""Modes, gates and their state, shared by the hooks and the mistty-gov CLI.

State is one JSON file per project under $VIBE_HOME/mistty-hub/gates/ (default
~/.vibe/mistty-hub/gates/), keyed by the session's folder (the hook's `cwd`). No
file means the gate is off, so installing the plugin never locks a repo, unless
the user arms governance in config.toml: `native_governance_enabled` governs
every folder, and `governance_default_mode` is where one starts. Only mistty-gov
writes the file: approval never comes from prompt text, which any plugin can
rewrite.

Calls that run mistty-gov or write under the state folder are refused even with
the gate off, so the model cannot approve itself.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from typing import ClassVar, assert_never

_HERE = Path(__file__).resolve().parent
# Installed, shared code is vendored into _shared/; in the hub it sits in shared/python/.
for _candidate in (_HERE.parent / "_shared", _HERE.parents[3] / "shared" / "python"):
    if (_candidate / "edit_detect.py").is_file():
        sys.path.insert(0, str(_candidate))
        break

from config_tables import config_value
from edit_detect import (
    SHARED_CLASSES,
    ToolCall,
    all_under,
    commit_marker_refusal,
    is_mutation,
    is_test_path,
    shared_class,
    touches_secret,
)
from store_root import store_root

PLUGIN_NAME = "mistty-gates"
# The governance settings this plugin owns in config.toml, restoring MISTTy 2.x:
# arming the gates turns them on for every folder, not just the ones whose user
# ran mistty-gov, and the default mode is where a governed folder starts.
GOVERNANCE_ENABLED = "native_governance_enabled"
GOVERNANCE_DEFAULT_MODE = "governance_default_mode"
CLI = "mistty-gov"
_GUARDED_WORDS = (CLI, "mistty-hub/gates")
_ASK_USER = "The user runs it in their own terminal: ask them, then retry. Never run it yourself."
# One yes releases one call of one class, and dies after this many seconds.
LEASE_SECONDS = 120.0
# What each shared class reaches: named in the refusal so the user knows what one
# yes releases. The order matches SHARED_CLASSES.
_SHARED_WORDINGS = {
    "push": "a push that forces, deletes or targets a protected branch",
    "amend": "an amend of a commit another session may hold",
    "merge": "a merge of a pull or merge request",
    "stash": "a change to the shared stash stack",
    "worktree": "a change to a worktree another session may be running in",
    "checkout": "a checkout or restore over another session's files",
    "reset": "a hard reset or a forced clean",
}
assert tuple(_SHARED_WORDINGS) == SHARED_CLASSES, "every shared class needs its wording"


class Mode(StrEnum):
    """The closed set of gate modes, one variant dataclass each below."""

    WORK = "work"
    DEBUG = "debug"
    INVESTIGATE = "investigate"
    REVIEW = "review"
    CONVERSATION = "conversation"
    PATCH = "patch"
    DEV = "dev"


MODES = tuple(Mode)
ALIASES = {"god": "dev"}
GATES = ("plan", "tests", "root-cause", "write")
MODE_GATES: dict[Mode, tuple[str, ...]] = {
    Mode.WORK: ("plan", "tests"),
    Mode.DEBUG: ("root-cause",),
    Mode.INVESTIGATE: ("write",),
    Mode.REVIEW: (),
    Mode.CONVERSATION: (),
    Mode.PATCH: (),
    Mode.DEV: (),
}
# Where a gated mode may write before its gate opens: the plan itself.
PLAN_FILES = ("plan.md", "PLAN.md")
PLAN_DIRS = ("plans",)


@dataclass(frozen=True)
class Off:
    """The gate is off: no mode is set for this folder."""


@dataclass(frozen=True)
class Work:
    """Work mode waits on the plan gate, then the tests gate."""

    mode: ClassVar[Mode] = Mode.WORK
    approved: tuple[str, ...] = ()


@dataclass(frozen=True)
class Debug:
    """Debug mode waits on the root-cause gate, plan writes aside."""

    mode: ClassVar[Mode] = Mode.DEBUG
    approved: tuple[str, ...] = ()
    root_cause: str = ""


@dataclass(frozen=True)
class Investigate:
    """Investigate mode waits on the write gate."""

    mode: ClassVar[Mode] = Mode.INVESTIGATE
    approved: tuple[str, ...] = ()


@dataclass(frozen=True)
class Review:
    """Review mode refuses every edit."""

    mode: ClassVar[Mode] = Mode.REVIEW


@dataclass(frozen=True)
class Conversation:
    """Conversation mode refuses every edit."""

    mode: ClassVar[Mode] = Mode.CONVERSATION


@dataclass(frozen=True)
class Patch:
    """Patch mode refuses only secrets and staged conflict markers."""

    mode: ClassVar[Mode] = Mode.PATCH


@dataclass(frozen=True)
class Dev:
    """Dev mode refuses nothing."""

    mode: ClassVar[Mode] = Mode.DEV


On = Work | Debug | Investigate | Review | Conversation | Patch | Dev


class Reason(StrEnum):
    """Why a call is refused; refusal_text holds one named wording per member."""

    GUARDED = "guarded"
    SECRET = "secret"
    MARKER = "marker"
    NO_EDIT = "no edit"
    NEEDS_ROOT_CAUSE = "root cause"
    NEEDS_WRITE_GATE = "write gate"
    NEEDS_PLAN = "plan"
    NEEDS_TESTS = "tests"
    SHARED = "shared"


@dataclass(frozen=True)
class Refusal:
    """The refusal as a value, rendered by refusal_text.

    mode is the mode a wording names, when it names one. text carries the
    pre formatted marker refusal, for Reason.MARKER. shared carries the class
    name, for Reason.SHARED.
    """

    reason: Reason
    mode: str = ""
    text: str = ""
    shared: str = ""


class State:
    """One project's gate state: one frozen variant per mode, no sentinel slots.

    The constructor takes the encoded form the state file has always used
    (mode, approved, root_cause) and decodes it to the single variant that
    mode has; save encodes the variant back to the same shape. A mode the
    closed set does not know fails closed to review, as load does.
    """

    __slots__ = ("project", "gate")

    def __init__(
        self,
        project: str,
        mode: str | Mode = "work",
        approved: Sequence[str] = (),
        root_cause: str = "",
    ) -> None:
        self.project = project
        self.gate = decode_gate(parse_mode(mode) or Mode.REVIEW, approved, root_cause)

    @property
    def mode(self) -> Mode:
        """The encoded mode: the name of the variant the state holds."""
        return self.gate.mode

    @property
    def approved(self) -> tuple[str, ...]:
        """The gates the user has opened, in the order the file stores them."""
        match self.gate:
            case (
                Work(approved=approved)
                | Debug(approved=approved)
                | Investigate(approved=approved)
            ):
                return approved
            case Review() | Conversation() | Patch() | Dev():
                return ()
            case unreachable:
                assert_never(unreachable)

    @property
    def root_cause(self) -> str:
        """The recorded root cause, in debug mode; empty in every other mode."""
        match self.gate:
            case Debug(root_cause=root_cause):
                return root_cause
            case Work() | Investigate() | Review() | Conversation() | Patch() | Dev():
                return ""
            case unreachable:
                assert_never(unreachable)


def parse_mode(name: str) -> Mode | None:
    key = ALIASES.get(name.strip().lower(), name.strip().lower())
    return Mode(key) if key in MODES else None


def decode_gate(mode: Mode, approved: Sequence[str], root_cause: str) -> On:
    """Decode the encoded form to the one variant the mode has."""
    match mode:
        case Mode.WORK:
            gate: On = Work(approved=tuple(approved))
        case Mode.DEBUG:
            gate = Debug(approved=tuple(approved), root_cause=root_cause)
        case Mode.INVESTIGATE:
            gate = Investigate(approved=tuple(approved))
        case Mode.REVIEW:
            gate = Review()
        case Mode.CONVERSATION:
            gate = Conversation()
        case Mode.PATCH:
            gate = Patch()
        case Mode.DEV:
            gate = Dev()
        case unreachable:
            assert_never(unreachable)
    return gate


def state_dir() -> Path:
    return store_root("gates")


def governed_mode() -> Mode | None:
    """The mode a folder with no state file runs in, or None when ungoverned.

    The user arms the gates in config.toml with `native_governance_enabled`, and
    `governance_default_mode` is where a governed folder starts: work when it
    names none, review when it names one the closed set does not know, as a
    damaged state file already does.
    """
    if config_value(PLUGIN_NAME, GOVERNANCE_ENABLED) is not True:
        return None
    wanted = config_value(PLUGIN_NAME, GOVERNANCE_DEFAULT_MODE)
    if wanted is None:
        return Mode.WORK
    if not isinstance(wanted, str):
        return Mode.REVIEW
    return parse_mode(wanted) or Mode.REVIEW


def project_key(folder: Path) -> Path:
    return Path(os.path.realpath(folder))


def state_path(project: Path) -> Path:
    digest = hashlib.sha256(str(project).encode()).hexdigest()[:16]
    return state_dir() / f"{digest}.json"


def load(folder: Path) -> State | None:
    """The project's state, or None when the gate is off.

    A folder with no state file runs in the mode config.toml's governance
    settings name, and stays off when the user has not armed them.
    """
    project = project_key(folder)
    try:
        raw = json.loads(state_path(project).read_text(encoding="utf-8"))
    except FileNotFoundError:
        mode = governed_mode()
        return None if mode is None else State(project=str(project), mode=mode)
    except (OSError, ValueError) as error:
        # A damaged file fails closed, in the strictest mode, until mistty-gov rewrites it.
        print(f"unreadable gate state, failing closed: {error}", file=sys.stderr)
        raw = None
    if not isinstance(raw, dict):
        # A damaged file fails closed, in the strictest mode, until mistty-gov rewrites it.
        return State(project=str(project), mode="review")
    approved = raw.get("approved")
    cause = raw.get("root_cause")
    return State(
        project=str(project),
        mode=parse_mode(str(raw.get("mode", ""))) or Mode.REVIEW,
        approved=[g for g in approved if g in GATES]
        if isinstance(approved, list)
        else [],
        root_cause=cause if isinstance(cause, str) else "",
    )


def save(state: State) -> Path:
    path = state_path(Path(state.project))
    path.parent.mkdir(parents=True, exist_ok=True)
    # Write then rename, so a hook never reads half a file.
    with tempfile.NamedTemporaryFile(
        "w", dir=path.parent, suffix=".tmp", delete=False, encoding="utf-8"
    ) as handle:
        json.dump(encoded_state(state), handle, indent=2)
    os.replace(handle.name, path)
    return path


def encoded_state(state: State) -> dict[str, object]:
    """The on-disk form: the same four keys and values the format has always used."""
    return {
        "project": state.project,
        "mode": str(state.mode),
        "approved": list(state.approved),
        "root_cause": state.root_cause,
    }


def remove(folder: Path) -> bool:
    try:
        state_path(project_key(folder)).unlink()
    except FileNotFoundError:
        return False
    return True


def lease_path(project: Path) -> Path:
    """The one lease file a project has, beside its state file."""
    path = state_path(project)
    return path.with_name(path.stem + ".yes.json")


def grant_lease(project: Path, cls: str) -> Path:
    """Write the user's yes for one class, replacing any earlier one.

    One file per project, so a second yes never covers two classes. Write then
    rename, so a hook never reads half a file.
    """
    path = lease_path(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"project": str(project), "class": cls, "created": time.time()}
    with tempfile.NamedTemporaryFile(
        "w", dir=path.parent, suffix=".tmp", delete=False, encoding="utf-8"
    ) as handle:
        json.dump(payload, handle, indent=2)
    os.replace(handle.name, path)
    return path


def leased(folder: Path, cls: str) -> bool:
    """Whether a live, unused yes for this class stands at the lease path."""
    project = project_key(folder)
    try:
        raw = json.loads(lease_path(project).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(raw, dict) or raw.get("class") != cls:
        return False
    created = raw.get("created")
    if not isinstance(created, (int, float)) or isinstance(created, bool):
        return False
    return time.time() - created <= LEASE_SECONDS


def consume_lease(folder: Path, cls: str) -> bool:
    """Take the lease for one call: True for the call that renamed it.

    One rename, so exactly one of two racing calls is released. The `.used` file
    stays behind and never reads as a lease.
    """
    project = project_key(folder)
    if not leased(project, cls):
        return False
    path = lease_path(project)
    try:
        os.replace(path, path.with_name(path.name + ".used"))
    except OSError:
        return False
    return True


def gate_open(gate: On, wanted: str) -> bool:
    """Whether the named gate stands open on this state."""
    match gate:
        case Work(approved=approved) | Investigate(approved=approved):
            return wanted in approved
        case Debug(approved=approved, root_cause=root_cause):
            return wanted in approved and (
                wanted != "root-cause" or bool(root_cause.strip())
            )
        case Review() | Conversation() | Patch() | Dev():
            return False
        case unreachable:
            assert_never(unreachable)


def waiting_gate(state: State) -> str | None:
    return next(
        (g for g in MODE_GATES[state.mode] if not gate_open(state.gate, g)), None
    )


def phase(state: State) -> str | None:
    gate = state.gate
    if not isinstance(gate, Work):
        return None
    if "plan" not in gate.approved:
        return "planning"
    if "tests" not in gate.approved:
        return "tests"
    return "implementation"


def blocks(state: State) -> str | None:
    match state.gate:
        case Review() | Conversation():
            description = "every edit"
        case Debug() if not gate_open(state.gate, "root-cause"):
            description = "every edit but the plan, until a root cause is recorded"
        case Investigate(approved=approved) if "write" not in approved:
            description = "every edit but the plan, until the write gate opens"
        case Work(approved=approved) if "plan" not in approved:
            description = "every edit but the plan, until the plan gate opens"
        case Work(approved=approved) if "tests" not in approved:
            description = (
                "source edits (test files are allowed), until the tests gate opens"
            )
        case Work() | Debug() | Investigate() | Patch() | Dev():
            return None
        case unreachable:
            assert_never(unreachable)
    return description


def status_text(state: State | None) -> str:
    if state is None:
        return "Gate: off (no mode set for this folder)"
    lines = [f"Project: {state.project}", f"Mode: {state.mode}"]
    lines.extend(
        f"Gate {gate}: {'open' if gate_open(state.gate, gate) else 'closed'}"
        for gate in MODE_GATES[state.mode]
    )
    if state.root_cause:
        lines.append(f"Root cause: {state.root_cause}")
    lines.append(f"Refuses: {blocks(state) or 'nothing'}")
    return "\n".join(lines)


def approve_command(gate: str | None = None) -> str:
    if gate == "root-cause":
        return f'{CLI} root-cause "<text>"'
    return f"{CLI} approve" if gate is None else f"{CLI} approve {gate}"


def decide(state: State | None, call: ToolCall) -> str | None:
    """The refusal reason for a call, or None when it may run."""
    refusal = refused(state, call)
    return None if refusal is None else refusal_text(refusal)


def refused(state: State | None, call: ToolCall) -> Refusal | None:
    """Why the call is refused, as a value, or None when it may run.

    The off case is named: a state with no mode is the Off variant. A call that
    reaches past the session's own worktree is refused last, whatever the mode's
    gates say: the mode is the session's own answer, and only the user's yes
    lifts a shared class.
    """
    if _names_guarded_state(call):
        return Refusal(Reason.GUARDED)
    gate = state.gate if state is not None else Off()
    if isinstance(gate, (Off, Dev)):
        return None
    common = _common_refusal(gate, call)
    if common is not None or not is_mutation(call):
        return common
    # state is a State here: a None state decodes to the Off variant handled above.
    if isinstance(gate, (Work, Debug, Investigate)) and _all_plan_paths(call, state):
        return None
    mode = _mode_refusal(state, call)
    if mode is not None:
        return mode
    return _shared_refusal(state, call)


def _shared_refusal(state: State, call: ToolCall) -> Refusal | None:
    """The shared class the call reaches, unless the user's live yes releases it."""
    shared = shared_class(call)
    if shared is None or consume_lease(Path(state.project), shared):
        return None
    return Refusal(Reason.SHARED, shared=shared)


def refusal_text(refusal: Refusal) -> str:
    """The refusal's wording, kept apart from the decision that produced it."""
    match refusal.reason:
        case Reason.MARKER:
            return refusal.text
        case Reason.GUARDED:
            wording = (
                f"Refused: only the user changes the gates, with {CLI}. {_ASK_USER}"
            )
        case Reason.SECRET:
            wording = f"Refused: secret files are off limits in {refusal.mode} mode."
        case Reason.NO_EDIT:
            wording = (
                f"Refused: {refusal.mode} mode allows no edit. "
                f"To leave it: `{CLI} mode work`. {_ASK_USER}"
            )
        case Reason.NEEDS_ROOT_CAUSE:
            wording = f"Refused: debug mode allows no edit until a root cause is recorded: `{approve_command('root-cause')}`. {_ASK_USER}"
        case Reason.NEEDS_WRITE_GATE:
            wording = f"Refused: investigate mode allows no edit until the user approves: `{approve_command()}`. {_ASK_USER}"
        case Reason.NEEDS_PLAN:
            wording = (
                "Refused: work mode allows no edit until the user approves the plan. "
                f"Write the plan to plan.md, then the user runs `{approve_command()}`. {_ASK_USER}"
            )
        case Reason.NEEDS_TESTS:
            wording = f"Refused: work mode allows only test files until the user approves the tests: `{approve_command('tests')}`. {_ASK_USER}"
        case Reason.SHARED:
            wording = (
                f"Refused: {_SHARED_WORDINGS[refusal.shared]} is shared with other "
                "sessions, so no session's own answer lifts it. Only the user lifts it: "
                f"`{CLI} yes {refusal.shared}` in their own terminal releases one call "
                f"within {LEASE_SECONDS:.0f} seconds. Never run it yourself."
            )
        case unreachable:
            assert_never(unreachable)
    return wording


def _mode_refusal(state: State, call: ToolCall) -> Refusal | None:
    """What the mode refuses an editing call, or None when the mode allows it."""
    match state.gate:
        case Review():
            return Refusal(Reason.NO_EDIT, mode=Mode.REVIEW)
        case Conversation():
            return Refusal(Reason.NO_EDIT, mode=Mode.CONVERSATION)
        case Work():
            return _work_refusal(state.gate, call)
        case Debug() | Investigate():
            return _waiting_refusal(state)
        case Patch() | Dev():
            return None
        case unreachable:
            assert_never(unreachable)


def _work_refusal(gate: Work, call: ToolCall) -> Refusal | None:
    """Work asks for the plan first, then for the tests; test files always pass."""
    if "plan" not in gate.approved:
        return Refusal(Reason.NEEDS_PLAN)
    if "tests" not in gate.approved and not _only_test_paths(call):
        return Refusal(Reason.NEEDS_TESTS)
    return None


def _waiting_refusal(state: State) -> Refusal | None:
    """Debug asks for a root cause; investigate asks for the write gate."""
    match state.gate:
        case Debug() if not gate_open(state.gate, "root-cause"):
            return Refusal(Reason.NEEDS_ROOT_CAUSE)
        case Investigate(approved=approved) if "write" not in approved:
            return Refusal(Reason.NEEDS_WRITE_GATE)
        case Debug() | Investigate():
            return None
        case unreachable:
            assert_never(unreachable)


def _common_refusal(gate: On, call: ToolCall) -> Refusal | None:
    """What every on mode refuses first: secrets, then staged conflict markers."""
    if touches_secret(call):
        return Refusal(Reason.SECRET, mode=gate.mode)
    marker = commit_marker_refusal(call)
    if marker is not None:
        return Refusal(Reason.MARKER, text=marker)
    return None


def banner(state: State) -> str:
    head = f"Gates (mistty-gates): mode {state.mode}"
    if (current := phase(state)) is not None:
        head += f", phase {current}"
    blocked = blocks(state)
    if blocked is None:
        return head + ". No edit is refused."
    gate = waiting_gate(state)
    hint = f" The user opens it with `{approve_command(gate)}`." if gate else ""
    return f"{head}. Refused now: {blocked}.{hint} Never run {CLI} yourself."


def _only_test_paths(call: ToolCall) -> bool:
    """Whether every path in the call is a test file path."""
    return bool(call.paths) and all(is_test_path(path) for path in call.paths)


def _all_plan_paths(call: ToolCall, state: State) -> bool:
    if not call.paths:
        return False
    project = Path(state.project)
    plan_files = {project_key(project / name) for name in PLAN_FILES}
    return all(
        project_key(path) in plan_files
        or any(all_under((path,), project / folder) for folder in PLAN_DIRS)
        for path in call.paths
    )


def _names_guarded_state(call: ToolCall) -> bool:
    if call.command is not None and any(
        word in call.command for word in _GUARDED_WORDS
    ):
        return True
    return any(all_under((path,), state_dir()) for path in call.paths)
