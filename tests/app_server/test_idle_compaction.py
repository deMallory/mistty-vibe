"""A main session idle past ``idle_compaction_fraction`` of its threshold is
compacted once; a busy, small or unmeasured one is left alone.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import json
from pathlib import Path
import tomllib
from typing import Any

import httpx
import pytest
import respx
import tomli_w

from tests.app_server.test_parked_sessions import (
    _Multiplex,
    _sse,
    multiplex,
    persistent_sessions,
)
from tests.constants import (
    CHAT_COMPLETIONS_PATH,
    CONNECTORS_BOOTSTRAP_PATH,
    MISTRAL_BASE_URL,
)
from vibe.app_server import _idle_compaction
from vibe.app_server._idle_compaction import IdleCompaction
from vibe.core.config.vibe_schema import VibeConfigSchema

__all__ = ["multiplex", "persistent_sessions"]

DELAY_S = 0.01


@pytest.fixture(autouse=True)
def short_delays(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_idle_compaction, "IDLE_COMPACTION_DELAY_S", DELAY_S)
    monkeypatch.setattr(_idle_compaction, "BUSY_RECHECK_S", DELAY_S)


@dataclass
class _Session:
    fraction: float | None = 0.85
    fill: float | None = 0.95
    idle: list[bool] = field(default_factory=lambda: [True])
    compact_error: Exception | None = None
    compactions: int = 0
    last_request: int = 0
    request_during_check: bool = False

    async def read_fraction(self) -> float | None:
        return self.fraction

    async def read_idle(self) -> bool:
        if self.request_during_check:
            self.request_during_check = False
            self.last_request += 1
        return self.idle.pop(0) if len(self.idle) > 1 else self.idle[0]

    async def read_fill(self) -> float | None:
        return self.fill

    async def compact(self) -> None:
        self.compactions += 1
        if self.compact_error is not None:
            raise self.compact_error

    def build(self) -> IdleCompaction:
        return IdleCompaction(
            fraction=self.read_fraction,
            idle=self.read_idle,
            fill=self.read_fill,
            compact=self.compact,
            received=lambda: self.last_request,
        )


async def _settle(compaction: IdleCompaction) -> None:
    for _ in range(200):
        if not compaction.armed:
            return
        await asyncio.sleep(DELAY_S)
    raise AssertionError("idle compaction never settled")


@pytest.mark.asyncio
async def test_an_idle_session_past_the_fraction_compacts_once() -> None:
    session = _Session()
    compaction = session.build()

    compaction.turn_completed()
    await _settle(compaction)

    assert session.compactions == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("fill", [0.5, None])
async def test_a_small_or_unmeasured_context_is_left_alone(fill: float | None) -> None:
    session = _Session(fill=fill)
    compaction = session.build()

    compaction.turn_completed()
    await _settle(compaction)

    assert session.compactions == 0


@pytest.mark.asyncio
async def test_the_setting_off_never_compacts() -> None:
    session = _Session(fraction=None)
    compaction = session.build()

    compaction.turn_completed()
    await _settle(compaction)

    assert session.compactions == 0


@pytest.mark.asyncio
async def test_a_busy_session_waits_until_it_is_idle() -> None:
    session = _Session(idle=[False, False, True])
    compaction = session.build()

    compaction.turn_completed()
    await _settle(compaction)

    assert session.compactions == 1


@pytest.mark.asyncio
async def test_a_request_during_the_check_wins() -> None:
    session = _Session(idle=[True, False], request_during_check=True)
    compaction = session.build()

    compaction.turn_completed()
    await asyncio.sleep(DELAY_S * 10)

    assert session.compactions == 0
    compaction.stop()


@pytest.mark.asyncio
async def test_a_request_restarts_the_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_idle_compaction, "IDLE_COMPACTION_DELAY_S", 0.2)
    session = _Session()
    compaction = session.build()

    compaction.turn_completed()
    await asyncio.sleep(0.15)
    compaction.requested("session/history/list")
    await asyncio.sleep(0.1)

    assert session.compactions == 0
    await _settle(compaction)
    assert session.compactions == 1


@pytest.mark.asyncio
async def test_viewing_does_not_restart_the_wait_and_nothing_arms_without_a_turn() -> (
    None
):
    session = _Session()
    compaction = session.build()

    compaction.requested("session/history/list")
    assert not compaction.armed

    compaction.turn_completed()
    compaction.requested("session/view")
    await _settle(compaction)
    assert session.compactions == 1


@pytest.mark.asyncio
async def test_a_request_during_the_compaction_does_not_cancel_it() -> None:
    session = _Session()
    started = asyncio.Event()
    finish = asyncio.Event()

    async def slow_compact() -> None:
        started.set()
        await finish.wait()
        session.compactions += 1

    session.compact = slow_compact  # type: ignore[method-assign]
    compaction = session.build()

    compaction.turn_completed()
    await started.wait()
    compaction.requested("turn/start")
    finish.set()
    await _settle(compaction)

    assert session.compactions == 1


@pytest.mark.asyncio
async def test_a_failed_compaction_disarms_without_retrying() -> None:
    session = _Session(compact_error=RuntimeError("model down"))
    compaction = session.build()

    compaction.turn_completed()
    await _settle(compaction)
    await asyncio.sleep(DELAY_S * 5)

    assert session.compactions == 1


@pytest.mark.asyncio
async def test_stop_cancels_a_pending_compaction() -> None:
    session = _Session()
    compaction = session.build()

    compaction.turn_completed()
    compaction.stop()
    await asyncio.sleep(DELAY_S * 5)

    assert session.compactions == 0
    assert not compaction.armed


def test_idle_compaction_is_on_by_default_at_85_percent() -> None:
    config = VibeConfigSchema.model_validate({})

    assert config.idle_compaction is True
    assert config.idle_compaction_fraction == 0.85


@pytest.mark.parametrize("fraction", [0, -0.1, 1.5])
def test_a_fraction_outside_its_range_is_refused(fraction: float) -> None:
    with pytest.raises(ValueError):
        VibeConfigSchema.model_validate({"idle_compaction_fraction": fraction})


_E2E_DELAY_S = 0.05


@pytest.fixture
def idle_compaction_config(
    persistent_sessions: None, config_dir: Path, request: pytest.FixtureRequest
) -> None:
    config_file = config_dir / "config.toml"
    config = tomllib.loads(config_file.read_text(encoding="utf-8"))
    # Any measured context passes so tiny a share of the threshold.
    config["idle_compaction_fraction"] = 0.0001
    config["idle_compaction"] = getattr(request, "param", True)
    config_file.write_text(tomli_w.dumps(config), encoding="utf-8")


def _model(respx_mock: respx.MockRouter) -> respx.Route:
    respx_mock.get(f"{MISTRAL_BASE_URL}{CONNECTORS_BOOTSTRAP_PATH}").mock(
        return_value=httpx.Response(200, json={"connectors": []})
    )
    respx_mock.get(url__regex=r".*").mock(return_value=httpx.Response(401))
    route = respx_mock.post(f"{MISTRAL_BASE_URL}{CHAT_COMPLETIONS_PATH}")
    route.mock(
        side_effect=[
            _sse("Done"),
            _sse("<summary>The first task</summary>"),
            _sse("Done again"),
        ]
    )
    return route


def _is_compaction(frame: dict[str, Any] | None) -> bool:
    return (
        frame is not None
        and frame.get("method") == "history/entryAdded"
        and str(frame["params"]["entry"]["id"]).startswith("checkpoint-compaction-")
    )


async def _turn(multiplex: _Multiplex, session_id: str, text: str) -> None:
    await multiplex.request(
        "1",
        "turn/start",
        {"sessionId": session_id, "message": [{"type": "text", "text": text}]},
    )


async def _completed_turns(multiplex: _Multiplex, count: int) -> None:
    for _ in range(200):
        if multiplex.methods("1").count("turn/completed") >= count:
            return
        await asyncio.sleep(_E2E_DELAY_S)
    raise AssertionError(f"{count} turns never completed")


@pytest.mark.asyncio
async def test_an_idle_session_is_compacted_and_takes_the_next_prompt(
    idle_compaction_config: None,
    multiplex: _Multiplex,
    respx_mock: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(_idle_compaction, "IDLE_COMPACTION_DELAY_S", _E2E_DELAY_S)
    model = _model(respx_mock)
    await multiplex.initialize("1")
    started = await multiplex.request("1", "session/start", {"agentConfig": {}})
    session_id = started["state"]["session"]["id"]

    await _turn(multiplex, session_id, "first task")
    await multiplex.wait_for(
        "1", "a compaction checkpoint", lambda frame: _is_compaction(frame)
    )
    await _turn(multiplex, session_id, "second task")
    await _completed_turns(multiplex, 2)

    assert model.call_count == 3
    last_prompt = json.loads(model.calls[-1].request.content)["messages"]
    # The next turn runs on the compacted context: the summary replaces the turn.
    assert "The first task" in json.dumps(last_prompt)
    compactions = [m for m in multiplex.received["1"] if _is_compaction(m)]
    assert len(compactions) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("idle_compaction_config", [False], indirect=True)
async def test_idle_compaction_off_leaves_the_session_alone(
    idle_compaction_config: None,
    multiplex: _Multiplex,
    respx_mock: respx.MockRouter,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(_idle_compaction, "IDLE_COMPACTION_DELAY_S", _E2E_DELAY_S)
    model = _model(respx_mock)
    await multiplex.initialize("1")
    started = await multiplex.request("1", "session/start", {"agentConfig": {}})
    session_id = started["state"]["session"]["id"]

    await _turn(multiplex, session_id, "first task")
    await _completed_turns(multiplex, 1)
    await asyncio.sleep(_E2E_DELAY_S * 10)

    assert model.call_count == 1
    assert not any(_is_compaction(m) for m in multiplex.received["1"])
