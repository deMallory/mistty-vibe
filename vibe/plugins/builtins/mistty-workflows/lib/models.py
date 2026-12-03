"""The workflow models, ported from the 2.x pydantic models as dataclasses.

Same fields, same defaults, same enum values; pydantic's extra="forbid"
lives in the from_json helpers, which reject unknown keys so a corrupt
journal or meta file is detected, and jsonschema-free validation stays in
the parser and the subset schema validator.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum, auto
from typing import Any, Literal

DEFAULT_AGENT_BUDGET = 128
MAX_AGENT_BUDGET = 1024
DEFAULT_MAX_IN_FLIGHT = 8
SCHEMA_VERSION = 1


class RunStatus(StrEnum):
    RUNNING = auto()
    PAUSED = auto()
    AWAITING_USER = auto()
    COMPLETED = auto()
    BUDGET_LIMITED = auto()
    FAILED = auto()
    INTERRUPTED = auto()


class JournalOp(StrEnum):
    AGENT = auto()
    PARALLEL = auto()
    AWAIT_USER = auto()
    APPLY = auto()
    TELEMETRY = auto()
    AMEND = auto()


class JournalAction(StrEnum):
    ADMIT = auto()
    BIND = auto()
    RESULT = auto()
    ABANDON = auto()
    AMEND = auto()


@dataclass
class PhaseSpec:
    title: str
    detail: str | None = None


@dataclass
class WorkflowSpec:
    name: str
    description: str
    phases: list[PhaseSpec] = field(default_factory=list)
    when_to_use: str | None = None


@dataclass
class JournalLine:
    seq: int
    op: JournalOp
    action: JournalAction
    attempt: int
    slot: int | None = None
    invocation_id: str | None = None
    child_session_id: str | None = None
    label: str | None = None
    phase: str | None = None
    model: str | None = None
    # What the call asked for, so replay can refuse a call the script changed.
    # Absent on lines journaled before the check existed (ADR 0014).
    spec_sha256: str | None = None
    # An AMEND line (seq -1, so no call ever reads it) records the script swap.
    old_sha256: str | None = None
    new_sha256: str | None = None
    result: dict[str, Any] | None = None
    kind: str | None = None
    message: str | None = None

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> JournalLine:
        fields = {f.name for f in cls.__dataclass_fields__.values()}
        unknown = set(data) - fields
        if unknown:
            raise ValueError(f"unknown journal keys {sorted(unknown)}")
        converted = dict(data)
        converted["op"] = JournalOp(data["op"])
        converted["action"] = JournalAction(data["action"])
        return cls(**converted)


@dataclass
class JournalChildRow:
    seq: int
    slot: int | None = None
    attempt: int = 1
    invocation_id: str = ""
    label: str | None = None
    phase: str | None = None
    model: str | None = None
    child_session_id: str | None = None
    status: str = "running"
    prompt_tokens: int = 0
    completion_tokens: int = 0
    duration_ms: int = 0


CapabilityMode = Literal["read-only", "read-write", "execute", "all"]


@dataclass
class AgentRequest:
    invocation_id: str
    prompt: str
    label: str | None = None
    capability_mode: CapabilityMode = "read-only"
    output_schema: dict[str, Any] | None = None
    isolation_worktree: bool = False
    agent_type: str | None = None
    model: str | None = None
    thinking: str | None = None
    max_output_tokens: int | None = None
    max_turns: int | None = None
    # Whether the child reaches the parent's MCP and connector tools. The
    # script decides; the kernel defaults it from the capability mode.
    integrations: bool = False
    # The run's scratch directory: the child may read under it without an
    # approval, so a script can hand it data too large for the prompt.
    scratch_dir: str | None = None

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AgentResult:
    agent_id: str
    success: bool
    output: Any = None
    cancelled: bool = False
    tokens_used: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    duration_ms: int = 0
    child_session_id: str = ""

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ChildSnapshot:
    session_id: str
    finished: bool
    result: AgentResult | None = None


@dataclass
class RunEvent:
    kind: str
    text: str
    replayed: bool


@dataclass
class GateNote:
    kind: str
    message: str


WorkflowErrorKind = Literal["script_error", "budget", "child_failure"]


@dataclass
class RunMeta:
    schema_version: int = SCHEMA_VERSION
    run_id: str = ""
    display_name: str = ""
    workflow_name: str = ""
    description: str = ""
    phases: list[PhaseSpec] = field(default_factory=list)
    script_sha256: str = ""
    args: dict[str, Any] = field(default_factory=dict)
    status: RunStatus = RunStatus.RUNNING
    agent_budget: int = 0
    created_at: float = 0.0
    settled_at: float | None = None
    agents_admitted: int = 0
    total_prompt_tokens: int = 0
    total_completion_tokens: int = 0
    total_cost_usd: float = 0.0
    result: Any | None = None
    pause_kind: str | None = None
    pause_message: str | None = None
    current_phase: str | None = None
    error: str | None = None

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> RunMeta:
        fields = {f.name for f in cls.__dataclass_fields__.values()}
        unknown = set(data) - fields
        if unknown:
            raise ValueError(f"unknown meta keys {sorted(unknown)}")
        converted = dict(data)
        converted["status"] = RunStatus(data["status"])
        converted["phases"] = [PhaseSpec(**p) for p in data.get("phases", [])]
        return cls(**converted)


@dataclass
class WorkflowProgress:
    """One phase snapshot of a live run, for surfaces mirroring its design."""

    run_id: str
    display_name: str
    workflow_name: str
    phases: list[str] = field(default_factory=list)
    current_phase: str | None = None


@dataclass
class WorkflowReport:
    status: RunStatus
    workflow_name: str = ""
    display_name: str | None = None
    run_id: str | None = None
    result: Any | None = None
    message: str | None = None
    kind: str | None = None
    error: str | None = None
    error_kind: WorkflowErrorKind | None = None
    agent_budget: int | None = None
    agents_admitted: int = 0
    total_prompt_tokens: int = 0
    total_completion_tokens: int = 0
    total_cost_usd: float = 0.0
    nb_retry_attempts: int = 0
    gates: list[GateNote] = field(default_factory=list)
    events: list[RunEvent] = field(default_factory=list)

    def to_json(self) -> dict[str, Any]:
        return asdict(self)
