from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, cast

import pytest

from vibe.app_server import _workflows
from vibe.app_server._session_backend_port import SessionMCPControl
from vibe.app_server._workflows import (
    WorkflowsFeedService,
    control_workflow,
    project_run,
    runs_root,
)
from vibe.app_server.protocol import (
    WORKFLOWS_RUNS_UPDATED,
    ProtocolModel,
    WorkflowControlParams,
    WorkflowRunsWatchResponse,
)


def _write_run(
    home: Path,
    run_id: str,
    *,
    meta: dict[str, Any],
    journal: list[dict[str, Any]] | None = None,
) -> Path:
    import json

    directory = runs_root(home) / run_id
    directory.mkdir(parents=True, exist_ok=True)
    meta = {"run_id": run_id, "created_at": 1000.0, **meta}
    (directory / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    lines = journal if journal is not None else []
    (directory / "journal.jsonl").write_text(
        "".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8"
    )
    return directory


def _meta(**overrides: Any) -> dict[str, Any]:
    return {
        "display_name": "Ship it",
        "workflow_name": "release",
        "description": "cut a release",
        "status": "awaiting_user",
        "phases": [{"title": "build"}, {"title": "publish"}],
        "current_phase": "build",
        "agent_budget": 8,
        "agents_admitted": 1,
        "pause_message": "approve the publish?",
        **overrides,
    }


def _journal() -> list[dict[str, Any]]:
    return [
        {
            "seq": 1,
            "op": "agent",
            "action": "admit",
            "attempt": 1,
            "slot": 0,
            "invocation_id": "inv-1",
            "label": "builder",
            "phase": "build",
            "model": "glm",
        },
        {
            "seq": 1,
            "op": "agent",
            "action": "bind",
            "attempt": 1,
            "slot": 0,
            "child_session_id": "child-1",
        },
        {
            "seq": 1,
            "op": "agent",
            "action": "result",
            "attempt": 1,
            "slot": 0,
            "child_session_id": "child-1",
            "result": {
                "success": True,
                "prompt_tokens": 10,
                "completion_tokens": 5,
                "duration_ms": 42,
            },
        },
        {
            "seq": 2,
            "op": "parallel",
            "action": "admit",
            "attempt": 1,
            "slot": 1,
            "invocation_id": "inv-2",
            "label": "linter",
        },
        {"seq": 2, "op": "parallel", "action": "abandon", "attempt": 1, "slot": 1},
    ]


def test_project_run_reads_meta_and_journal(tmp_path: Path) -> None:
    directory = _write_run(tmp_path, "r1", meta=_meta(), journal=_journal())
    view = project_run(directory, now_ms=1_500_000)
    assert view is not None
    assert view.run_id == "r1"
    assert view.display_name == "Ship it"
    assert view.workflow_name == "release"
    assert view.status == "awaiting_user"
    assert view.phases == ["build", "publish"]
    assert view.phase_states == ["active", "pending"]
    assert view.current_phase == "build"
    assert view.agents_admitted == 1
    assert view.agent_budget == 8
    assert view.elapsed_ms == 500_000
    assert view.gates[0].kind == "await_user"
    assert view.gates[0].message == "approve the publish?"
    assert [(c.label, c.status) for c in view.children] == [
        ("builder", "completed"),
        ("linter", "abandoned"),
    ]
    assert view.children[0].session_id == "child-1"
    assert view.children[0].prompt_tokens == 10
    assert view.children[0].completion_tokens == 5
    assert view.children[0].duration_ms == 42


def test_project_run_marks_phases_around_the_current_one(tmp_path: Path) -> None:
    directory = _write_run(
        tmp_path,
        "r2",
        meta=_meta(status="running", current_phase="publish", pause_message=None),
    )
    view = project_run(directory, now_ms=2_000_000)
    assert view is not None
    assert view.phase_states == ["done", "active"]
    assert view.gates == []


def test_project_run_returns_none_without_a_run_id(tmp_path: Path) -> None:
    directory = runs_root(tmp_path) / "broken"
    directory.mkdir(parents=True)
    (directory / "meta.json").write_text('{"status": "running"}', encoding="utf-8")
    assert project_run(directory, now_ms=0) is None


class _Updates:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.changed = asyncio.Event()

    async def __call__(self, method: str, params: ProtocolModel) -> None:
        # Serialized as the server's `_send_notification` does.
        self.calls.append((method, params.model_dump(mode="json", by_alias=True)))
        self.changed.set()

    async def wait_for_count(self, count: int) -> None:
        async with asyncio.timeout(10):
            while len(self.calls) < count:
                self.changed.clear()
                await self.changed.wait()


class _Root:
    """Records the MCP tool call control_workflow makes."""

    def __init__(self, result: dict[str, Any]) -> None:
        self.result = result
        self.calls: list[dict[str, Any]] = []

    async def call_mcp_server_tool(
        self, *, server_name: str, remote_name: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        self.calls.append({
            "server_name": server_name,
            "remote_name": remote_name,
            "arguments": arguments,
        })
        return self.result


@pytest.mark.asyncio
async def test_watch_pushes_once_then_only_on_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_workflows, "POLL_INTERVAL_S", 0.05)
    _write_run(tmp_path, "r1", meta=_meta())
    service = WorkflowsFeedService(home=lambda: tmp_path)
    updates = _Updates()
    response, stop = await service.dispatch(
        "workflows/runs/watch", {}, root=None, notify=updates
    )
    assert isinstance(response, WorkflowRunsWatchResponse)
    assert stop is not None
    # The first poll after a watch always pushes once.
    await updates.wait_for_count(1)
    method, params = updates.calls[0]
    assert method == WORKFLOWS_RUNS_UPDATED
    assert params["runs"][0]["runId"] == "r1"
    assert params["runs"][0]["phaseStates"] == ["active", "pending"]
    # No change: the poller stays quiet.
    await asyncio.sleep(0.3)
    assert len(updates.calls) == 1
    # A journal append changes size, so the next poll pushes.
    directory = runs_root(tmp_path) / "r1"
    with (directory / "journal.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(
            '{"seq": 3, "op": "agent", "action": "admit", "attempt": 1, "slot": 2}\n'
        )
    await updates.wait_for_count(2)
    assert updates.calls[1][1]["runs"][0]["children"][-1]["status"] == "running"
    # The last watcher leaving stops the poller.
    stop()
    assert service._task is None
    await service.close()


@pytest.mark.asyncio
async def test_two_watchers_share_one_poller(tmp_path: Path) -> None:
    _write_run(tmp_path, "r1", meta=_meta())
    service = WorkflowsFeedService(home=lambda: tmp_path)
    first, second = _Updates(), _Updates()
    _, stop_first = await service.dispatch(
        "workflows/runs/watch", {}, root=None, notify=first
    )
    _, stop_second = await service.dispatch(
        "workflows/runs/watch", {}, root=None, notify=second
    )
    assert stop_first is not None and stop_second is not None
    assert service._task is not None
    await first.wait_for_count(1)
    await second.wait_for_count(1)
    stop_first()
    assert service._task is not None
    stop_second()
    assert service._task is None
    await service.close()


@pytest.mark.asyncio
async def test_control_workflow_calls_the_plugin_mcp_tool() -> None:
    root = _Root({"content": [{"text": "resumed r1"}], "isError": False})
    params = WorkflowControlParams(session_id="s1", run_id="r1", action="resume")
    response = await control_workflow(cast(SessionMCPControl, root), params)
    assert response.ok is True
    assert response.message == "resumed r1"
    assert root.calls == [
        {
            "server_name": "workflows",
            "remote_name": "workflows_control",
            "arguments": {"action": "resume", "run_id": "r1"},
        }
    ]


@pytest.mark.asyncio
async def test_control_workflow_reports_an_mcp_error() -> None:
    root = _Root({"content": [{"text": "no such run"}], "isError": True})
    params = WorkflowControlParams(session_id="s1", run_id="gone", action="stop")
    response = await control_workflow(cast(SessionMCPControl, root), params)
    assert response.ok is False
    assert response.message == "no such run"


@pytest.mark.asyncio
async def test_control_workflow_without_a_session_root() -> None:
    params = WorkflowControlParams(session_id="s1", run_id="r1", action="pause")
    response = await control_workflow(None, params)
    assert response.ok is False
    assert response.message == "no session on this connection"


@pytest.mark.asyncio
async def test_dispatch_workflows_control_through_the_service(tmp_path: Path) -> None:
    root = _Root({"content": [], "isError": False})
    service = WorkflowsFeedService(home=lambda: tmp_path)
    response, stop = await service.dispatch(
        "workflows/control",
        {"sessionId": "s1", "runId": "r1", "action": "pause"},
        root=cast(SessionMCPControl, root),
        notify=_Updates(),
    )
    assert stop is None
    assert response.ok is True
    assert root.calls[0]["arguments"] == {"action": "pause", "run_id": "r1"}
    await service.close()


def test_handles_covers_both_methods() -> None:
    assert WorkflowsFeedService.handles("workflows/runs/watch")
    assert WorkflowsFeedService.handles("workflows/control")
    assert not WorkflowsFeedService.handles("storage/usage/read")


def test_runs_root_lives_under_the_hub_store(tmp_path: Path) -> None:
    assert runs_root(tmp_path) == tmp_path / "mistty-hub" / "mistty-workflows" / "runs"
