"""The ``uncommitted_turn_flag_enabled`` setting (MTY-1249)."""

from __future__ import annotations

import pytest

from vibe.app_server._uncommitted_turn import (
    TreeSnapshot,
    UncommittedTurnFlag,
    UncommittedTurns,
)
from vibe.core.config.vibe_schema import VibeConfigSchema


def test_flag_is_on_by_default() -> None:
    config = VibeConfigSchema.model_validate({})
    assert config.uncommitted_turn_flag_enabled is True


def test_flag_can_be_turned_off() -> None:
    config = VibeConfigSchema.model_validate({"uncommitted_turn_flag_enabled": False})
    assert config.uncommitted_turn_flag_enabled is False
    schema = VibeConfigSchema.model_json_schema()
    assert schema["properties"]["uncommitted_turn_flag_enabled"]["default"] is True


@pytest.mark.asyncio
async def test_flag_off_means_the_probe_never_runs() -> None:
    config = VibeConfigSchema.model_validate({"uncommitted_turn_flag_enabled": False})
    store = UncommittedTurns()
    calls = 0

    async def probe(cwd: str) -> TreeSnapshot | None:
        nonlocal calls
        calls += 1
        return TreeSnapshot("h1", frozenset())

    flag = UncommittedTurnFlag(store, probe=probe)
    flag.retarget("s1", "/repo", enabled=config.uncommitted_turn_flag_enabled)
    flag.observe("turn/started", None)
    flag.observe("turn/completed", None)
    await flag.stop()
    assert calls == 0
    assert store.flag_for("s1") is None
