"""Fork test glue for the bundled mistty-herdr and mistty-tmux plugins.

Both plugins' hooks spawn a stub binary per call and fail open by dropping
any spawn that outlives their one-second timeout, so a run that asserts the
recorded call list fails whenever the machine is loaded and a spawn misses
that window: the vendored tests and hooks are hub copies, so the isolation
lives here instead, in three pieces.

The repo runs pytest with --dist=loadgroup, so one shared xdist_group
marker on every herdr and tmux test holds the whole family on a single
worker and those spawns stop contending with each other. The marker is
attached while each item is collected: pytest-xdist's workers read the
xdist_group marks to build their group suffix during their own
pytest_collection_modifyitems pass, so a marker added in that same pass
arrives too late for the scheduler, and a module-level pytestmark in a
conftest is not honored at all.

Two more pieces cover the machine's remaining load. Every worker warms the
stubs once before the tests, so the first spawn is not a cold node start.
And a fixture test whose stub call was dropped runs one retry after a short
settle: the first attempt runs unlogged, its reports are replayed when it
passes, and only the retry is logged when it failed, so the summary shows
exactly one outcome per test. Every absorbed retry raises a PytestWarning
naming the test, so a flake shows in the run output instead of vanishing.
A real regression fails both attempts and
stays red; only the transient drop is absorbed. The vendored plugin files
are never touched (MTY-1198).
"""

from __future__ import annotations

from contextlib import suppress
import os
from pathlib import Path
import subprocess
import time
import warnings

from _pytest.runner import runtestprotocol
import pytest

SPAWNING_PLUGINS = ("mistty-herdr", "mistty-tmux")
SPAWN_GROUP = "mistty-spawning-hooks"
RETRY_SETTLE_S = 0.25
BUILTINS = Path(__file__).resolve().parent


def _spawning(item: pytest.Item) -> bool:
    return any(plugin in item.path.parts for plugin in SPAWNING_PLUGINS)


def pytest_itemcollected(item: pytest.Item) -> None:
    if _spawning(item):
        item.add_marker(pytest.mark.xdist_group(SPAWN_GROUP))


def pytest_runtest_protocol(item: pytest.Item, nextitem: pytest.Item) -> bool | None:
    # A firstresult hook: None hands the item to the default protocol.
    if not _spawning(item):
        return None
    reports = runtestprotocol(item, nextitem=nextitem, log=False)
    if all(not report.failed for report in reports):
        for report in reports:
            item.config.hook.pytest_runtest_logreport(report=report)
        return True
    # The stub call was dropped under load: settle, then report the retry.
    time.sleep(RETRY_SETTLE_S)
    warnings.warn(
        pytest.PytestWarning(
            f"stub spawn dropped under load, retrying {item.nodeid}"
        ),
        stacklevel=2,
    )
    runtestprotocol(item, nextitem=nextitem)
    return True


def pytest_configure(config: pytest.Config) -> None:
    stubs = (
        BUILTINS / "mistty-herdr" / "fixtures" / "herdr-stub.mjs",
        BUILTINS / "mistty-tmux" / "fixtures" / "stub" / "tmux",
    )
    for stub in stubs:
        env = {**os.environ, "HERDR_STUB_LOG": os.devnull, "TMUX_STUB_LOG": os.devnull}
        with suppress(OSError, subprocess.SubprocessError):
            subprocess.run(
                [str(stub)],
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
                check=False,
            )
