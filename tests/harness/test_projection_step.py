"""Harness Python tests for the step the runtime projects (MTY-1469).

The tracked harness package is loaded from this tree by installing it in
``sys.modules`` with its own ``__path__`` and putting the previous package back
afterwards, for the reason ``tests/harness/test_compaction_failure_reason.py``
gives: a plain pytest run imports the gitignored root copy, which lags these
edits.

Run from the repo root: uv run --no-sync pytest tests/harness/test_projection_step.py
"""

from __future__ import annotations

import importlib
from pathlib import Path
import sys
import types
from typing import Any

REPO = Path(__file__).resolve().parents[2]
PKG_DIR = (
    REPO / "harness" / "runtimes" / "python" / "python" / "mistralai_vibe_local_harness"
)


def _harness_modules() -> dict[str, types.ModuleType]:
    return {
        name: module
        for name, module in sys.modules.items()
        if name.split(".")[0] == "mistralai_vibe_local_harness"
    }


def _serve_the_tracked_package() -> None:
    """Point the package at ``PKG_DIR``, dropping whatever copy was cached."""
    for name in _harness_modules():
        del sys.modules[name]
    package = types.ModuleType("mistralai_vibe_local_harness")
    package.__path__ = [str(PKG_DIR)]
    # ``_storage`` imports this name from the package root. The real ``__init__``
    # pulls the native extension, a build artifact the tracked tree does not
    # carry; the paths under test never call it.
    package.HarnessSession = type("HarnessSession", (), {})  # type: ignore[attr-defined]
    sys.modules["mistralai_vibe_local_harness"] = package
    vibe = types.ModuleType("mistralai_vibe_local_harness.vibe")
    vibe.__path__ = [str(PKG_DIR / "vibe")]
    sys.modules["mistralai_vibe_local_harness.vibe"] = vibe


def _restore_package(saved: dict[str, types.ModuleType]) -> None:
    for name in _harness_modules():
        del sys.modules[name]
    sys.modules.update(saved)


_saved_package = _harness_modules()
_serve_the_tracked_package()
protocol = importlib.import_module("mistralai_vibe_local_harness.protocol")
session_protocol = importlib.import_module(
    "mistralai_vibe_local_harness.session_protocol"
)
facts = importlib.import_module("mistralai_vibe_local_harness.vibe._fact_recorder")
projection = importlib.import_module("mistralai_vibe_local_harness.vibe._projection")
_restore_package(_saved_package)

_SESSION_ID = "019ffb1e-741d-7f90-84df-ef66011876ca"


def _projector(*, turn_id: str, step: int) -> Any:
    """A projector whose snapshot is showing ``turn_id`` at ``step``."""
    return projection.SessionProjector(
        projection.ProjectionStateV1(
            session_id=_SESSION_ID,
            snapshot_sequence=0,
            watermark=0,
            snapshot=session_protocol.PublicSessionState(
                session=session_protocol.PublicSession(
                    id=_SESSION_ID,
                    status=session_protocol.RunningSessionStatus(
                        active_turn_id=turn_id
                    ),
                    created_at=1,
                    updated_at=1,
                ),
                latest_turn=session_protocol.InProgressPublicTurn(
                    id=turn_id, session_id=_SESSION_ID, started_at=1, step=step
                ),
                turn_queue=session_protocol.TurnQueue(
                    items=[],
                    paused=False,
                    max_items=session_protocol.TURN_QUEUE_MAX_ITEMS,
                ),
            ),
        ),
        facts.NO_FACTS,
    )


def _running(*, turn_id: str, step: int) -> object:
    """A running transition for ``turn_id``: a running turn carries an action."""
    action = protocol.RustLLMCallAction(
        action_id=f"action-{turn_id}",
        turn_id=turn_id,
        iteration=0,
        max_iterations=1,
        model_input=protocol.RustModelInputUpdate(
            messages=protocol.RustModelMessageReplace(
                revision=1,
                messages=[
                    protocol.RustUserMessage(
                        content=[protocol.RustTextContentBlock(text="a word")]
                    )
                ],
            ),
            tool_catalog=protocol.RustModelToolCatalogKeep(revision=0),
        ),
    )
    return protocol.RustSessionTransition(
        protocol_version=1,
        input_id=1,
        next=protocol.RustActionsNextAction(
            directives=[protocol.RustDispatchActionDirective(action=action)]
        ),
        observations=[],
        turn=protocol.RustRunningTurn(turn_id=turn_id, step=step),
    )


def test_the_step_lands_on_the_turn_the_snapshot_shows() -> None:
    """N2: the running turn the snapshot is showing takes its step."""
    projector = _projector(turn_id="turn-1", step=0)

    latest = projector.apply(
        _running(turn_id="turn-1", step=3), observed_at=2
    ).projection.snapshot.latest_turn

    assert latest is not None
    assert latest.id == "turn-1"
    assert latest.step == 3


def test_a_running_turn_of_another_id_leaves_the_step_alone() -> None:
    """N2: a running turn of another id is a defect, so its step is not written."""
    projector = _projector(turn_id="turn-1", step=2)

    latest = projector.apply(
        _running(turn_id="turn-9", step=7), observed_at=2
    ).projection.snapshot.latest_turn

    assert latest is not None
    assert latest.id == "turn-1"
    assert latest.step == 2
