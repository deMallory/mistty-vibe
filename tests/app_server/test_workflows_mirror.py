"""MTY-1241: a phased workflow run mirrors its phases into the session todo list."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from vibe.app_server._provided_tools import VibeProvidedTools
from vibe.app_server._workflows import (
    WORKFLOWS_START_TOOL_NAME,
    WorkflowsFeedService,
    WorkflowTodoMirror,
    is_workflows_start_tool,
    parse_workflow_start_run_id,
    project_run,
    runs_root,
)
from vibe.app_server.protocol import WorkflowRunView
from vibe.core.tools.builtins.todo import TodoItem, TodoStatus


def _write_run(home: Path, run_id: str, *, meta: dict[str, Any]) -> Path:
    directory = runs_root(home) / run_id
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "meta.json").write_text(
        json.dumps({"run_id": run_id, "created_at": 1000.0, **meta}), encoding="utf-8"
    )
    (directory / "journal.jsonl").write_text("", encoding="utf-8")
    return directory


def _view(home: Path, run_id: str, **meta_overrides: Any) -> WorkflowRunView:
    meta = {
        "display_name": "Ship it",
        "status": "running",
        "phases": [{"title": "build"}, {"title": "publish"}],
        "current_phase": "build",
        **meta_overrides,
    }
    view = project_run(_write_run(home, run_id, meta=meta), now_ms=2000)
    assert view is not None
    return view


def test_only_the_workflows_plugins_own_server_matches_the_start_tool() -> None:
    assert WORKFLOWS_START_TOOL_NAME == "mcp_workflows.workflows_start"
    assert is_workflows_start_tool("mcp_workflows.workflows_start")
    # Another server's workflows_start, the bare remote name, and a longer tool
    # on the same server must all be ignored.
    assert not is_workflows_start_tool("mcp_other.workflows_start")
    assert not is_workflows_start_tool("workflows_workflows_start")
    assert not is_workflows_start_tool("workflows_start")
    assert not is_workflows_start_tool("mcp_workflows.workflows_start_extra")


def test_parse_workflow_start_run_id_reads_the_report() -> None:
    output = {
        "content": [],
        "structuredContent": {"started": True, "report": {"run_id": "run-1"}},
    }
    assert parse_workflow_start_run_id(output) == "run-1"
    assert parse_workflow_start_run_id({"structuredContent": {}}) is None
    assert parse_workflow_start_run_id("nope") is None


def test_the_mirror_writes_one_item_per_phase_with_statuses() -> None:
    tools = VibeProvidedTools()
    tools._todos["s1"] = [TodoItem(id="agent-1", content="Agent work")]
    tools.mirror_workflow_run(
        "s1", "run-1", ["build", "publish", "ship"], ["done", "active", "pending"]
    )
    assert [(i.id, i.content, i.status) for i in tools._todos["s1"]] == [
        ("run-1:0", "build", TodoStatus.COMPLETED),
        ("run-1:1", "publish", TodoStatus.IN_PROGRESS),
        ("run-1:2", "ship", TodoStatus.PENDING),
    ]


def test_a_phaseless_run_never_wipes_the_agent_list() -> None:
    tools = VibeProvidedTools()
    tools._todos["s1"] = [TodoItem(id="agent-1", content="Agent work")]
    tools.mirror_workflow_run("s1", "run-1", [], [])
    assert [(i.id, i.content) for i in tools._todos["s1"]] == [
        ("agent-1", "Agent work")
    ]


def test_a_completed_run_completes_only_its_own_items() -> None:
    tools = VibeProvidedTools()
    tools._todos["s1"] = [
        TodoItem(id="run-1:0", content="build", status=TodoStatus.COMPLETED),
        TodoItem(id="run-1:1", content="publish", status=TodoStatus.IN_PROGRESS),
        TodoItem(id="agent-1", content="Agent work", status=TodoStatus.PENDING),
    ]
    tools.settle_workflow_run("s1", "run-1", "completed")
    assert {i.id: i.status for i in tools._todos["s1"]} == {
        "run-1:0": TodoStatus.COMPLETED,
        "run-1:1": TodoStatus.COMPLETED,
        "agent-1": TodoStatus.PENDING,
    }


def test_a_run_that_died_cancels_its_own_open_items() -> None:
    tools = VibeProvidedTools()
    tools._todos["s1"] = [
        TodoItem(id="run-1:0", content="build", status=TodoStatus.COMPLETED),
        TodoItem(id="run-1:1", content="publish", status=TodoStatus.IN_PROGRESS),
        TodoItem(id="run-1:2", content="ship", status=TodoStatus.PENDING),
        TodoItem(id="agent-1", content="Agent work", status=TodoStatus.PENDING),
    ]
    tools.settle_workflow_run("s1", "run-1", "failed")
    assert {i.id: i.status for i in tools._todos["s1"]} == {
        "run-1:0": TodoStatus.COMPLETED,
        "run-1:1": TodoStatus.CANCELLED,
        "run-1:2": TodoStatus.CANCELLED,
        "agent-1": TodoStatus.PENDING,
    }


@pytest.mark.asyncio
async def test_retain_starts_the_poller_without_a_watcher_and_release_stops_it(
    tmp_path: Path,
) -> None:
    service = WorkflowsFeedService(home=lambda: tmp_path)
    assert service._task is None
    service.retain("run-1")
    assert service._task is not None
    service.release("run-1")
    assert service._task is None
    # A watcher arriving later still gets its own poller.
    _stop = service.listen(lambda *_args: _noop())
    assert service._task is not None
    _stop()
    assert service._task is None


async def _noop() -> None:
    return None


@pytest.mark.asyncio
async def test_the_mirror_retains_on_start_mirrors_on_change_and_releases_on_settle(
    tmp_path: Path,
) -> None:
    service = WorkflowsFeedService(home=lambda: tmp_path)
    tools = VibeProvidedTools()
    mirror = WorkflowTodoMirror(tools=tools, service=service)

    mirror.note_workflow_start("s1", "run-1")
    assert "run-1" in service._retained
    assert service._task is not None

    _view(tmp_path, "run-1", status="running", current_phase="publish")
    await service._push_if_changed()
    assert [(i.id, i.status) for i in tools._todos["s1"]] == [
        ("run-1:0", TodoStatus.COMPLETED),
        ("run-1:1", TodoStatus.IN_PROGRESS),
    ]

    _view(tmp_path, "run-1", status="completed", current_phase=None)
    await service._push_if_changed()
    assert {i.id: i.status for i in tools._todos["s1"]} == {
        "run-1:0": TodoStatus.COMPLETED,
        "run-1:1": TodoStatus.COMPLETED,
    }
    assert "run-1" not in service._retained
    assert "run-1" not in mirror._runs
    assert service._task is None
