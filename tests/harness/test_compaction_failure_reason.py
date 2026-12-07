"""Harness Python tests for the compaction failure reason (MTY-1244).

The tracked harness modules are loaded by path with importlib: a plain
pytest run imports the gitignored root copy, which lacks these edits, and
PYTHONPATH does not work because the native extension is not built there.

Run from the repo root: uv run --no-sync pytest tests/harness/test_compaction_failure_reason.py
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
import types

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
projection = _load(
    "mistralai_vibe_local_harness.vibe._projection", PKG_DIR / "vibe" / "_projection.py"
)
_restore_package(_saved_package)


def _observation(reason: str | None) -> object:
    return protocol.RustContextCompactionFailedObservation(
        turn_id=None,
        action_id="action-1",
        compaction_id="compaction-1",
        attempt=1,
        trigger="automatic",
        error=protocol.RustProtocolError(
            code="invalid_compaction_summary",
            message="compaction response emitted tool calls",
            retryable=False,
        ),
        reason=reason,
    )


def test_a_failed_compaction_checkpoint_carries_the_core_reason() -> None:
    entry = projection._failed_compaction_entry(
        "session-1", [], _observation("tool_call"), 1, input_entry_id=None
    )
    assert entry["kind"] == "compaction"
    assert entry["details"]["reason"] == "tool_call"
    assert entry["details"]["error"] == {"code": "invalid_compaction_summary"}


def test_a_failure_without_a_reason_stays_none() -> None:
    entry = projection._failed_compaction_entry(
        "session-1", [], _observation(None), 1, input_entry_id=None
    )
    assert entry["details"]["reason"] is None


def test_an_older_core_without_the_field_parses_as_none() -> None:
    payload = _observation("empty_summary").model_dump(mode="json")
    del payload["reason"]
    parsed = protocol.RustContextCompactionFailedObservation.model_validate(payload)
    assert parsed.reason is None
