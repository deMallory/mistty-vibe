"""Harness Python tests for the pre_tool "ask" outcome (MTY-1216).

The tracked harness modules are loaded by path with importlib: a plain
pytest run imports the gitignored root copy, which lacks these edits, and
PYTHONPATH does not work because the native extension is not built there.

Run from the repo root: uv run --no-sync pytest tests/harness/test_pre_tool_ask.py
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
import types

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

    # The native extension is a build artifact the tracked tree does not
    # carry; the pure-Python paths under test never call it.
    class _NativeStub(types.ModuleType):
        def __getattr__(self, name: str):  # type: ignore[no-untyped-def]
            def _dummy(*args, **kwargs):  # type: ignore[no-untyped-def]
                raise RuntimeError(f"native stub: {name} is unavailable in tests")

            return _dummy

    sys.modules["mistralai_vibe_local_harness._native"] = _NativeStub(
        "mistralai_vibe_local_harness._native"
    )
    # The real __init__ pulls the native extension; the paths under test only
    # need the package to carry these names for downstream imports.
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
protocol = _load("mistralai_vibe_local_harness.protocol", PKG_DIR / "protocol.py")
foreign_hooks = _load(
    "mistralai_vibe_local_harness.vibe._foreign_hooks",
    PKG_DIR / "vibe" / "_foreign_hooks.py",
)
hook_runner = _load(
    "mistralai_vibe_local_harness.vibe._hook_runner",
    PKG_DIR / "vibe" / "_hook_runner.py",
)
local_actions = _load(
    "mistralai_vibe_local_harness.vibe._local_actions",
    PKG_DIR / "vibe" / "_local_actions.py",
)
_restore_package(_saved_package)


def test_hook_runner_parses_decision_ask() -> None:
    # v3.2.2 moved the stdout parse from _foreign_hooks._interpret_stdout to
    # _hook_runner._interpret_pre_tool; the ask arm maps to RustPreToolCallAsk
    # in _foreign_hooks.build_pre_tool_call_handler (decision.kind == "ask").
    decision, notice = hook_runner._interpret_pre_tool(
        '{"decision":"ask","reason":"needs a person"}',
        {"command": "ls"},
        strict=False,
        qualified_name="file_system.bash",
        display_name="bash",
    )
    assert decision.kind == "ask"
    assert decision.reason == "needs a person"
    assert notice is not None


def test_hook_runner_ask_default_reason() -> None:
    decision, notice = hook_runner._interpret_pre_tool(
        '{"decision":"ask"}',
        {},
        strict=False,
        qualified_name="file_system.bash",
        display_name="bash",
    )
    assert decision.kind == "ask"
    assert decision.reason == hook_runner._DEFAULT_ASK_REASON
    assert notice is not None


def _tool_call() -> protocol.RustHookToolCall:
    return protocol.RustHookToolCall(
        action_id="a1",
        call_id="c1",
        call=protocol.RustProvidedToolCall(
            group_name="file_system", tool_name="bash", arguments={"command": "ls"}
        ),
    )


def _handler(output) -> object:
    async def handler(hook_input, context):  # type: ignore[no-untyped-def]
        return protocol.RustPreToolCallHookResult(output=output)

    return handler


def _ask() -> protocol.RustPreToolCallAsk:
    return protocol.RustPreToolCallAsk(
        reason=[protocol.RustTextContentBlock(text="ask-reason")]
    )


def _deny() -> protocol.RustHookSkip:
    return protocol.RustHookSkip(
        reason=[protocol.RustTextContentBlock(text="deny-reason")]
    )


def _allow() -> protocol.RustPreToolCallContinue:
    return protocol.RustPreToolCallContinue(effective_arguments={"command": "ls"})


@pytest.mark.asyncio
async def test_local_actions_deny_beats_ask_beats_allow() -> None:
    selected = [("b1", _handler(_ask())), ("b2", _handler(_deny()))]
    outcome = await local_actions.run_pre_tool_call_hooks(selected, _tool_call(), None)  # type: ignore[arg-type]
    assert isinstance(outcome, protocol.RustHookSkip)
    assert outcome.reason == [protocol.RustTextContentBlock(text="deny-reason")]

    selected = [("b1", _handler(_ask())), ("b2", _handler(_allow()))]
    outcome = await local_actions.run_pre_tool_call_hooks(selected, _tool_call(), None)  # type: ignore[arg-type]
    assert isinstance(outcome, protocol.RustPreToolCallAsk)
    assert outcome.reason == [protocol.RustTextContentBlock(text="ask-reason")]

    selected = [("b1", _handler(_allow())), ("b2", _handler(_allow()))]
    outcome = await local_actions.run_pre_tool_call_hooks(selected, _tool_call(), None)  # type: ignore[arg-type]
    assert isinstance(outcome, protocol.RustPreToolCallContinue)
