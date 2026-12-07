"""MTY-1217: the turn settings carry the reasoning guard and the provider
outage wait, default on with the 2.x limits.

Loads the tracked harness tree by file path: the installed package's __init__
imports the unbuilt native extension, so PYTHONPATH alone cannot reach the
tracked sources. Fails without the protocol.py change: the two settings
classes do not exist there.

Scoped run: uv run --no-sync pytest tests/harness/test_provider_outage.py
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys
import types

REPO = Path(__file__).resolve().parents[2]
PKG = REPO / "harness/runtimes/python/python/mistralai_vibe_local_harness"

# Stub the package so protocol.py loads from the tracked tree, not the
# gitignored root copy, without executing the package __init__ (native ext).
_saved_package = {
    name: module
    for name, module in sys.modules.items()
    if name.split(".")[0] == "mistralai_vibe_local_harness"
}
_pkg = types.ModuleType("mistralai_vibe_local_harness")
_pkg.__path__ = [str(PKG)]
sys.modules.setdefault("mistralai_vibe_local_harness", _pkg)
_spec = importlib.util.spec_from_file_location(
    "mistralai_vibe_local_harness.protocol", PKG / "protocol.py"
)
assert _spec is not None and _spec.loader is not None
protocol = importlib.util.module_from_spec(_spec)
sys.modules["mistralai_vibe_local_harness.protocol"] = protocol
_spec.loader.exec_module(protocol)
for _name in [
    n for n in sys.modules if n.split(".")[0] == "mistralai_vibe_local_harness"
]:
    del sys.modules[_name]
sys.modules.update(_saved_package)

RustProviderRetrySettings = protocol.RustProviderRetrySettings
RustReasoningGuardSettings = protocol.RustReasoningGuardSettings
RustTurnSettings = protocol.RustTurnSettings

# The 2.x limits the runtime sends by default (MTY-1217).
DEFAULT_MAX_WAIT_MS = 3_600_000
DEFAULT_GUARD = {
    "min_line_chars": 40,
    "repeat_limit": 6,
    "window_chars": 60_000,
    "max_reasoning_chars": 300_000,
    "max_reasoning_ms": 900_000,
}


def test_unset_guards_are_omitted_like_core() -> None:
    dumped = json.loads(RustTurnSettings().model_dump_json())
    assert "provider_retry" not in dumped
    assert "reasoning_guard" not in dumped


def test_turn_settings_carry_both_guards_with_2x_limits() -> None:
    turn = RustTurnSettings(
        provider_retry=RustProviderRetrySettings(max_wait_ms=DEFAULT_MAX_WAIT_MS),
        reasoning_guard=RustReasoningGuardSettings(**DEFAULT_GUARD),
    )
    dumped = json.loads(turn.model_dump_json())
    assert dumped["provider_retry"] == {"max_wait_ms": DEFAULT_MAX_WAIT_MS}
    assert dumped["reasoning_guard"] == DEFAULT_GUARD
