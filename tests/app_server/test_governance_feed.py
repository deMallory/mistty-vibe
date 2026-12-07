"""The governance status feed (MTY-1234, ADR 0024 shape on 3.x)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import importlib.util
import json
from pathlib import Path
import sys
from typing import Any

import pytest

from vibe.app_server import _governance_feed as feed
from vibe.app_server._connection_protocol import InitializeParams
from vibe.app_server._governance_feed import (
    GATES,
    GOVERNANCE_STATUS_UPDATED,
    MAX_CHARS,
    MAX_GATES,
    MAX_PROVIDERS,
    GovernanceFeed,
    GovernanceReports,
)
from vibe.app_server._host_hooks import _session_start_output
from vibe.app_server._model import validate_wire
from vibe.app_server.protocol import (
    EXPERIMENTAL_SERVER_METHODS,
    SERVER_METHODS,
    EmptyResponse,
    GovernanceApproveParams,
    GovernanceStatusWatchParams,
)

SESSION_ID = "11111111-2222-3333-4444-555555555555"
OTHER_SESSION_ID = "66666666-7777-8888-9999-000000000000"
GATES_PLUGIN = (
    Path(__file__).resolve().parents[2]
    / "vibe"
    / "plugins"
    / "builtins"
    / "mistty-gates"
    / "hooks"
    / "gates.py"
)
# (mode, approved, root cause, phase, blocks) over every mode and gate state.
PLUGIN_CASES = [
    ("work", [], "", "planning", "every edit but the plan, until the plan gate opens"),
    (
        "work",
        ["plan"],
        "",
        "tests",
        "source edits (test files are allowed), until the tests gate opens",
    ),
    ("work", ["plan", "tests"], "", "implementation", None),
    ("debug", [], "", None, "every edit but the plan, until a root cause is recorded"),
    (
        "debug",
        ["root-cause"],
        "",
        None,
        "every edit but the plan, until a root cause is recorded",
    ),
    ("debug", ["root-cause"], "the cache never expired", None, None),
    (
        "investigate",
        [],
        "",
        None,
        "every edit but the plan, until the write gate opens",
    ),
    ("investigate", ["write"], "", None, None),
    ("review", [], "", None, "every edit"),
    ("conversation", [], "", None, "every edit"),
    ("patch", [], "", None, None),
    ("dev", [], "", None, None),
]


@pytest.fixture(autouse=True)
def _state_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    state_dir = tmp_path / "gates"
    monkeypatch.setattr(feed, "STATE_DIR", state_dir)
    return state_dir


class _Pushes:
    """The notifications one feed sent, and waiting for the next one."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, Any]] = []

    async def send(self, method: str, params: Any) -> None:
        self.sent.append((method, params))

    def governance(self) -> list[Any]:
        return [
            params
            for method, params in self.sent
            if method == GOVERNANCE_STATUS_UPDATED
        ]

    async def next_governance(self, count: int = 1, timeout: float = 5.0) -> list[Any]:
        """Wait for the pushes that arrive after this call; the first ``count``."""
        baseline = len(self.governance())
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while len(self.governance()) - baseline < count:
            if loop.time() > deadline:
                pytest.fail(
                    f"only {len(self.governance()) - baseline} of {count}"
                    " new pushes arrived"
                )
            await asyncio.sleep(0.02)
        return self.governance()[baseline : baseline + count]

    async def a_push_where(
        self, predicate: Callable[[Any], bool], timeout: float = 5.0
    ) -> Any:
        """The first push so far that matches; polls until one arrives."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while True:
            for params in self.governance():
                if predicate(params):
                    return params
            if loop.time() > deadline:
                pytest.fail("no matching push arrived")
            await asyncio.sleep(0.02)

    async def stays_at(self, count: int, wait: float = 1.0) -> None:
        await asyncio.sleep(wait)
        assert len(self.governance()) == count


def _write_state(
    state_dir: Path, project: Path, mode: str, approved: list[str], root_cause: str = ""
) -> None:
    state_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "project": str(project),
        "mode": mode,
        "approved": approved,
        "root_cause": root_cause,
    }
    path = feed.state_path(project)
    path.write_text(json.dumps(payload), encoding="utf-8")


async def _watch(governance: GovernanceFeed, session_id: str, project: Path) -> None:
    result = await governance.watch(session_id, project)
    assert isinstance(result.response, EmptyResponse)
    assert result.after_response is not None
    result.after_response()


def _close(governance: GovernanceFeed) -> None:
    for task in governance.close():
        task.cancel()


def _feed(pushes: _Pushes, reports: GovernanceReports | None = None) -> GovernanceFeed:
    return GovernanceFeed(pushes.send, reports or GovernanceReports())


@pytest.mark.asyncio
async def test_first_push_reports_the_state_file_entry(tmp_path: Path) -> None:
    project = tmp_path / "checkout"
    _write_state(feed.STATE_DIR, project, "work", ["plan"])
    pushes = _Pushes()
    governance = _feed(pushes)
    try:
        await _watch(governance, SESSION_ID, project)
        [first] = await pushes.next_governance(1)
        assert first.session_id == SESSION_ID
        [provider] = first.providers
        assert provider.source == "mistty-gates"
        assert provider.mode == "work"
        assert provider.phase == "tests"
        assert provider.blocks == (
            "source edits (test files are allowed), until the tests gate opens"
        )
        assert provider.grants == []
        assert [(gate.name, gate.approved) for gate in provider.gates] == [
            ("plan", True),
            ("tests", False),
        ]
    finally:
        _close(governance)


@pytest.mark.asyncio
async def test_first_push_reports_an_ungoverned_session(tmp_path: Path) -> None:
    pushes = _Pushes()
    governance = _feed(pushes)
    try:
        await _watch(governance, SESSION_ID, tmp_path / "checkout")
        [first] = await pushes.next_governance(1)
        assert first.providers == []
    finally:
        _close(governance)


@pytest.mark.asyncio
async def test_state_file_pushes_only_on_change(tmp_path: Path) -> None:
    project = tmp_path / "checkout"
    _write_state(feed.STATE_DIR, project, "work", [])
    pushes = _Pushes()
    governance = _feed(pushes)
    try:
        await _watch(governance, SESSION_ID, project)
        await pushes.next_governance(1)
        await asyncio.sleep(0.5)  # let the file watcher arm
        _write_state(feed.STATE_DIR, project, "work", [])  # same content
        await pushes.stays_at(1)
        _write_state(feed.STATE_DIR, project, "review", [])
        [second] = await pushes.next_governance(1)
        assert second.providers[0].mode == "review"
        assert second.providers[0].blocks == "every edit"
        assert second.providers[0].phase is None
    finally:
        _close(governance)


@pytest.mark.asyncio
async def test_a_write_outside_the_gates_dir_does_not_wake_the_feed(
    tmp_path: Path,
) -> None:
    project = tmp_path / "checkout"
    # No state file yet: the gates dir is missing, so the watch sits on its
    # parent non-recursively.
    pushes = _Pushes()
    governance = _feed(pushes)
    try:
        await _watch(governance, SESSION_ID, project)
        await pushes.next_governance(1)
        await asyncio.sleep(0.5)  # let the file watcher arm
        (tmp_path / "unrelated.txt").write_text("noise", encoding="utf-8")
        (tmp_path / "other").mkdir()
        await pushes.stays_at(1)
        # The gates dir created after the watch starts is picked up with its
        # first write.
        _write_state(feed.STATE_DIR, project, "work", ["plan"])
        [second] = await pushes.next_governance(1)
        assert second.providers[0].mode == "work"
        assert [(gate.name, gate.approved) for gate in second.providers[0].gates] == [
            ("plan", True),
            ("tests", False),
        ]
    finally:
        _close(governance)


@pytest.mark.asyncio
async def test_turn_end_catches_a_change_the_watcher_missed(tmp_path: Path) -> None:
    project = tmp_path / "checkout"
    _write_state(feed.STATE_DIR, project, "work", [])
    pushes = _Pushes()
    governance = _feed(pushes)
    try:
        await _watch(governance, SESSION_ID, project)
        await pushes.next_governance(1)
        _write_state(feed.STATE_DIR, project, "dev", [])
        governance.turn_ended(SESSION_ID)
        [second] = await pushes.next_governance(1)
        assert second.providers[0].mode == "dev"
        assert second.providers[0].blocks is None
        # A turn of another session does not touch this watch.
        governance.turn_ended(OTHER_SESSION_ID)
        await pushes.stays_at(2)
    finally:
        _close(governance)


@pytest.mark.asyncio
async def test_hook_report_pushes_after_the_state_entry(tmp_path: Path) -> None:
    project = tmp_path / "checkout"
    _write_state(feed.STATE_DIR, project, "review", [])
    reports = GovernanceReports()
    pushes = _Pushes()
    governance = _feed(pushes, reports)
    try:
        await _watch(governance, SESSION_ID, project)
        await pushes.next_governance(1)
        reports.report(
            SESSION_ID,
            "team-board",
            {"mode": "solo", "gates": [{"name": "plan", "approved": True}]},
        )
        [second] = await pushes.next_governance(1)
        assert [provider.source for provider in second.providers] == [
            "mistty-gates",
            "team-board",
        ]
        assert second.providers[1].mode == "solo"
        assert [(gate.name, gate.approved) for gate in second.providers[1].gates] == [
            ("plan", True)
        ]
        # The same report again changes nothing.
        reports.report(
            SESSION_ID,
            "team-board",
            {"mode": "solo", "gates": [{"name": "plan", "approved": True}]},
        )
        await pushes.stays_at(2)
        # A different mode from the same source replaces its entry.
        reports.report(SESSION_ID, "team-board", {"mode": "pair"})
        [third] = await pushes.next_governance(1)
        assert [provider.source for provider in third.providers] == [
            "mistty-gates",
            "team-board",
        ]
        assert third.providers[1].mode == "pair"
    finally:
        _close(governance)


@pytest.mark.asyncio
async def test_provider_and_gate_bounds(tmp_path: Path) -> None:
    reports = GovernanceReports()
    pushes = _Pushes()
    governance = _feed(pushes, reports)
    try:
        await _watch(governance, SESSION_ID, None)
        [first] = await pushes.next_governance(1)
        assert first.providers == []
        for index in range(MAX_PROVIDERS + 1):
            reports.report(SESSION_ID, f"hook-{index}", {"mode": str(index)})
        second = await pushes.a_push_where(
            lambda push: len(push.providers) == MAX_PROVIDERS
        )
        assert [provider.source for provider in second.providers] == [
            f"hook-{index}" for index in range(MAX_PROVIDERS)
        ]
        # A fresh watch for the gate and character bounds, so the earlier
        # reports do not consume the provider bound first.
        await _watch(governance, OTHER_SESSION_ID, None)
        await pushes.next_governance(1)
        gates = [
            {"name": f"gate-{index}", "approved": index % 2 == 0} for index in range(10)
        ]
        reports.report(OTHER_SESSION_ID, "wide", {"mode": "m" * 200, "gates": gates})
        third = await pushes.a_push_where(
            lambda push: [provider.source for provider in push.providers] == ["wide"]
        )
        assert len(third.providers) == 1
        wide = third.providers[0]
        assert wide.mode == "m" * MAX_CHARS
        assert len(wide.gates) == MAX_GATES
        assert [gate.name for gate in wide.gates] == [
            f"gate-{index}" for index in range(MAX_GATES)
        ]
    finally:
        _close(governance)


@pytest.mark.asyncio
async def test_retarget_cancels_the_first_watch(tmp_path: Path) -> None:
    first_project = tmp_path / "one"
    second_project = tmp_path / "two"
    _write_state(feed.STATE_DIR, first_project, "review", [])
    _write_state(feed.STATE_DIR, second_project, "work", [])
    pushes = _Pushes()
    governance = _feed(pushes)
    try:
        await _watch(governance, SESSION_ID, first_project)
        await pushes.next_governance(1)
        first_task = governance._task
        assert first_task is not None
        await _watch(governance, OTHER_SESSION_ID, second_project)
        [second] = await pushes.next_governance(1)
        assert second.session_id == OTHER_SESSION_ID
        assert second.providers[0].mode == "work"
        await asyncio.sleep(0.5)  # let the second watcher arm
        _write_state(feed.STATE_DIR, first_project, "dev", [])  # old project
        _write_state(feed.STATE_DIR, second_project, "dev", [])  # new project
        [third] = await pushes.next_governance(1)
        assert third.session_id == OTHER_SESSION_ID
        await pushes.stays_at(3)
    finally:
        _close(governance)


def test_malformed_hook_report_drops_alone() -> None:
    reports = GovernanceReports()
    reports.report(SESSION_ID, "bad-hook", "not an object")
    reports.report(SESSION_ID, "good-hook", {"mode": "review"})
    assert [entry["source"] for entry in reports.entries(SESSION_ID)] == ["good-hook"]
    # A malformed gate inside an otherwise valid report drops the report.
    reports.report(SESSION_ID, "bad-gate", {"gates": ["plan"]})
    assert [entry["source"] for entry in reports.entries(SESSION_ID)] == ["good-hook"]


def test_malformed_hook_governance_keeps_the_hook_decision() -> None:
    stdout = json.dumps({
        "hook_specific_output": {"additional_context": "board: go"},
        "decision": "approve",
        "governance": ["not", "an", "object"],
    })
    context, message, failure, governance = _session_start_output(stdout)
    assert context == "board: go"
    assert message is None
    assert failure is None
    assert governance is None
    # A well formed report reaches the feed side intact.
    stdout = json.dumps({"governance": {"mode": "review"}})
    _, _, failure, governance = _session_start_output(stdout)
    assert failure is None
    assert governance == {"mode": "review"}


def test_damaged_state_file_fails_closed_to_review(tmp_path: Path) -> None:
    project = tmp_path / "checkout"
    feed.STATE_DIR.mkdir(parents=True, exist_ok=True)
    feed.state_path(project).write_text("{not json", encoding="utf-8")
    entry = feed.entry_from_state(project)
    assert entry is not None
    assert entry["source"] == "mistty-gates"
    assert entry["mode"] == "review"
    assert entry["blocks"] == "every edit"
    assert entry["phase"] is None
    assert entry["grants"] == []


def test_protocol_declares_the_watch() -> None:
    assert "governance/status/watch" in SERVER_METHODS
    assert "governance/status/watch" in EXPERIMENTAL_SERVER_METHODS
    params = validate_wire(GovernanceStatusWatchParams, {"sessionId": SESSION_ID})
    assert params.session_id == SESSION_ID
    with pytest.raises(Exception, match="sessionId"):
        validate_wire(GovernanceStatusWatchParams, {})


def test_protocol_declares_the_owner_only_approve() -> None:
    assert "governance/approve" in SERVER_METHODS
    assert "governance/approve" in EXPERIMENTAL_SERVER_METHODS
    params = validate_wire(
        GovernanceApproveParams, {"sessionId": SESSION_ID, "gate": "plan"}
    )
    assert params.session_id == SESSION_ID
    assert params.gate == "plan"
    assert params.root_cause is None
    with pytest.raises(Exception, match="sessionId"):
        validate_wire(GovernanceApproveParams, {})


def test_initialize_without_the_launch_claim_still_parses() -> None:
    """ADR 0014: the claim field is optional; the older shape (absent) means
    no claim.
    """
    params = validate_wire(
        InitializeParams, {"clientInfo": {"name": "t", "version": "0"}}
    )
    assert params.launch_secret is None
    claimed = validate_wire(
        InitializeParams,
        {"clientInfo": {"name": "t", "version": "0"}, "launchSecret": "aGVsbG8="},
    )
    assert claimed.launch_secret == "aGVsbG8="


def _load_gates_plugin() -> Any:
    """The vendored mistty-gates vocabulary, loaded read-only for the drift
    test; its hooks dir is on ``sys.path`` only while it loads.
    """
    spec = importlib.util.spec_from_file_location(
        "mistty_gates_drift_test", GATES_PLUGIN
    )
    assert spec is not None and spec.loader is not None
    saved_path = sys.path.copy()
    saved_bytecode = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(GATES_PLUGIN.parent))
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
        return module
    finally:
        sys.modules.pop(spec.name, None)
        sys.path[:] = saved_path
        sys.dont_write_bytecode = saved_bytecode


def test_gates_plugin_vocabulary_has_not_drifted() -> None:
    plugin = _load_gates_plugin()
    assert tuple(plugin.GATES) == feed.GATES == GATES
    assert {str(mode): gates for mode, gates in plugin.MODE_GATES.items()} == (
        feed.MODE_GATES
    )
    assert tuple(str(mode) for mode in plugin.MODES) == feed.MODES
    plugin_path = plugin.state_path(Path("/any/project"))
    fork_path = feed.state_path(Path("/any/project"))
    # The digest rule and the store dir rule, plugin against fork; the fork's
    # own dir is monkeypatched to a tmp dir by this file's fixture, so its
    # default rule is checked through the function that computes it.
    assert plugin_path.name == fork_path.name
    assert plugin.state_dir().name == feed._default_state_dir().name == "gates"
    assert (
        plugin.state_dir().parent.name
        == feed._default_state_dir().parent.name
        == "mistty-hub"
    )
    for mode, approved, root_cause, want_phase, want_blocks in PLUGIN_CASES:
        state = plugin.State(
            project="/any/project", mode=mode, approved=approved, root_cause=root_cause
        )
        assert plugin.phase(state) == want_phase
        assert plugin.phase(state) == feed._phase(
            str(state.mode), list(state.approved), state.root_cause
        )
        assert plugin.blocks(state) == want_blocks
        assert plugin.blocks(state) == feed._blocks(
            str(state.mode), list(state.approved), state.root_cause
        )
        for gate in GATES:
            assert plugin.gate_open(state.gate, gate) == feed._gate_open(
                str(state.mode), list(state.approved), state.root_cause, gate
            )
