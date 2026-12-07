"""Harness-side MCP stdio env expansion (MTY-1240).

The tracked harness modules are loaded by path with importlib, as in
test_pre_tool_ask.py. The harness never imports vibe or vibe.core (ADR 0004),
so the expander under test is the harness's own copy
(`mistralai_vibe_local_harness.vibe._mcp_env`); one test runs the same cases
through both copies and asserts they match the vibe-side expander.

Run from the repo root: uv run --no-sync pytest tests/harness/test_mcp_transport_env.py
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
import types
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[2]
PKG_DIR = (
    REPO / "harness" / "runtimes" / "python" / "python" / "mistralai_vibe_local_harness"
)


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _install_package() -> None:
    existing = sys.modules.get("mistralai_vibe_local_harness")
    if existing is not None and getattr(existing, "__path__", None) == [str(PKG_DIR)]:
        return
    pkg = types.ModuleType("mistralai_vibe_local_harness")
    pkg.__path__ = [str(PKG_DIR)]
    sys.modules["mistralai_vibe_local_harness"] = pkg
    vibe_pkg = types.ModuleType("mistralai_vibe_local_harness.vibe")
    vibe_pkg.__path__ = [str(PKG_DIR / "vibe")]
    sys.modules["mistralai_vibe_local_harness.vibe"] = vibe_pkg

    class _NativeStub(types.ModuleType):
        def __getattr__(self, name: str):  # type: ignore[no-untyped-def]
            def _dummy(*args, **kwargs):  # type: ignore[no-untyped-def]
                raise RuntimeError(f"native stub: {name} is unavailable in tests")

            return _dummy

    sys.modules["mistralai_vibe_local_harness._native"] = _NativeStub(
        "mistralai_vibe_local_harness._native"
    )
    pkg.HarnessSession = type("HarnessSession", (), {})  # type: ignore[attr-defined]


def _harness_modules() -> dict[str, types.ModuleType]:
    return {
        name: module
        for name, module in sys.modules.items()
        if name.split(".")[0] == "mistralai_vibe_local_harness"
    }


def _restore_package(saved: dict[str, types.ModuleType]) -> None:
    for name in _harness_modules():
        del sys.modules[name]
    sys.modules.update(saved)


_saved_package = _harness_modules()
_install_package()
mcp_models = _load(
    "mistralai_vibe_local_harness.vibe._mcp_models", PKG_DIR / "vibe" / "_mcp_models.py"
)
mcp_env = _load(
    "mistralai_vibe_local_harness.vibe._mcp_env", PKG_DIR / "vibe" / "_mcp_env.py"
)
mcp_transport = _load(
    "mistralai_vibe_local_harness.vibe._mcp_transport",
    PKG_DIR / "vibe" / "_mcp_transport.py",
)
mcp_pool = _load(
    "mistralai_vibe_local_harness.vibe._mcp_pool", PKG_DIR / "vibe" / "_mcp_pool.py"
)
_restore_package(_saved_package)

from vibe.core.config.models import expand_mcp_stdio_env_mapping as vibe_expand


def _server(env: dict[str, str], name: str = "fake") -> SimpleNamespace:
    return SimpleNamespace(env=env, name=name)


def test_spawn_path_expands_env_references(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MISTTY_FAKE_TOKEN", "fake-value-123")
    server = _server({
        "TOKEN": "$MISTTY_FAKE_TOKEN",
        "BRACED": "${MISTTY_FAKE_TOKEN}",
        "PLAIN": "costs $5, $$ stays",
    })

    assert mcp_transport._stdio_env_for_child(server) == {
        "TOKEN": "fake-value-123",
        "BRACED": "fake-value-123",
        "PLAIN": "costs $5, $$ stays",
    }


def test_spawn_path_returns_none_without_env() -> None:
    assert mcp_transport._stdio_env_for_child(_server({})) is None


def test_spawn_path_raises_naming_server_key_and_variable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The server does not start; the error names server, env key, variable.
    monkeypatch.delenv("MISTTY_UNSET_FAKE", raising=False)
    with pytest.raises(
        ValueError,
        match=r'MCP server "fake" env key "TOKEN" references unset or empty variable "MISTTY_UNSET_FAKE"',
    ):
        mcp_transport._stdio_env_for_child(_server({"TOKEN": "$MISTTY_UNSET_FAKE"}))

    # Another server with a good reference is unaffected.
    monkeypatch.setenv("MISTTY_FAKE_TOKEN", "fake-value-123")
    assert mcp_transport._stdio_env_for_child(
        _server({"TOKEN": "$MISTTY_FAKE_TOKEN"}, name="good")
    ) == {"TOKEN": "fake-value-123"}


@pytest.mark.parametrize(
    "value",
    [
        "$MISTTY_FAKE_TOKEN",
        "${MISTTY_FAKE_TOKEN}",
        "prefix-$MISTTY_FAKE_TOKEN-suffix",
        "costs $5, $$ stays",
        "no reference at all",
    ],
)
def test_harness_expander_matches_the_vibe_expander(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("MISTTY_FAKE_TOKEN", "fake-value-123")
    env = {"TOKEN": value}

    harness_result = mcp_env.expand_mcp_stdio_env_mapping(env, server="fake")
    vibe_result = vibe_expand(env, server="fake")

    assert harness_result == vibe_result


def test_both_expanders_agree_on_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MISTTY_UNSET_FAKE", raising=False)
    env = {"TOKEN": "$MISTTY_UNSET_FAKE"}

    errors = []
    for expand in (mcp_env.expand_mcp_stdio_env_mapping, vibe_expand):
        with pytest.raises(ValueError) as excinfo:
            expand(env, server="fake")
        errors.append(str(excinfo.value))

    assert errors[0] == errors[1]
    assert "MISTTY_UNSET_FAKE" in errors[0]


class _FakeConnection:
    async def list_tools(self):
        return (SimpleNamespace(name="run", description="Run it"),)

    async def aclose(self) -> None:
        pass


class _FakeFactory:
    """Opens no real process: the bad server fails in env expansion, the good one gets a fake connection."""

    async def open_stdio(self, server, *, sampling_callback):
        mcp_transport._stdio_env_for_child(server)
        return _FakeConnection()


@pytest.mark.asyncio
async def test_pool_isolates_a_server_whose_env_reference_is_unset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Two pooled servers: one whose open raises the env error, one whose
    # list_tools still returns (MTY-1240).
    monkeypatch.delenv("MISTTY_UNSET_FAKE", raising=False)
    monkeypatch.setenv("MISTTY_FAKE_TOKEN", "fake-value-123")
    bad = mcp_models.ResolvedMCPServerConfig(
        name="bad",
        transport="stdio",
        command="bad-cmd",
        env={"TOKEN": "$MISTTY_UNSET_FAKE"},
    )
    good = mcp_models.ResolvedMCPServerConfig(
        name="good",
        transport="stdio",
        command="good-cmd",
        env={"TOKEN": "$MISTTY_FAKE_TOKEN"},
    )
    pool = mcp_pool.MCPStdioPool(factory=_FakeFactory())
    lease = pool.lease()
    try:
        bad_connection = await pool.acquire(lease, bad)
        with pytest.raises(ValueError, match="MISTTY_UNSET_FAKE"):
            await bad_connection.list_tools()

        good_connection = await pool.acquire(lease, good)
        tools = await good_connection.list_tools()
        assert [tool.name for tool in tools] == ["run"]
    finally:
        await pool.aclose()
