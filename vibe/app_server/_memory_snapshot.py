"""Process-level memory diagnostics: the app server's own census, served over the wire (MTY-1251)."""

from __future__ import annotations

import gc
import sys
import tracemalloc
from typing import Any

from vibe.app_server.models import (
    CompletedEffectState,
    FailedEffectState,
    PublicEffectEntry,
    PublicHistoryEntry,
    RunningEffectState,
)
from vibe.app_server.protocol import (
    DiagnosticsMemorySnapshotResponse,
    MemoryTypeCensusEntry,
    TracemallocSite,
)

CENSUS_LIMIT = 20
TRACEMALLOC_TOP = 10


def memory_snapshot(
    start_tracemalloc: bool, stop_tracemalloc: bool = False
) -> DiagnosticsMemorySnapshotResponse:
    """Counts this process's objects by type, so a heavy session names its own consumers.

    The sizes are shallow (`sys.getsizeof` of each object, contents counted separately), and
    the census walks every gc-tracked object once, so callers run it off the event loop.
    `start_tracemalloc` turns allocation tracing on when it is not running already and leaves
    it on across calls; `stop_tracemalloc` turns it off. A default snapshot never starts it,
    and start and stop never happen inside one call, or the top would record only that call's
    own allocations.
    """
    if start_tracemalloc and not tracemalloc.is_tracing():
        tracemalloc.start(10)
    counts: dict[str, int] = {}
    sizes: dict[str, int] = {}
    objects = 0
    for obj in gc.get_objects():
        objects += 1
        name = _type_name(obj)
        counts[name] = counts.get(name, 0) + 1
        sizes[name] = sizes.get(name, 0) + _shallow_size(obj)
    census = [
        MemoryTypeCensusEntry(type=name, count=counts[name], bytes=sizes[name])
        for name in sizes
    ]
    census.sort(key=lambda entry: entry.bytes, reverse=True)
    top = _tracemalloc_top()
    running = tracemalloc.is_tracing()
    if stop_tracemalloc and running:
        tracemalloc.stop()
        running = False
    return DiagnosticsMemorySnapshotResponse(
        rss_bytes=_rss_bytes(),
        peak_rss_bytes=_peak_rss_bytes(),
        object_count=objects,
        type_census=census[:CENSUS_LIMIT],
        gc_counts=list(gc.get_count()),
        gc_collections=[stats["collections"] for stats in gc.get_stats()],
        tracemalloc_running=running,
        tracemalloc_top=top,
    )


def session_history_memory(history: list[PublicHistoryEntry] | None) -> tuple[int, int]:
    """The entries a session holds in memory, and the output chars they retain.

    Only effect entries carry output text, and the retention cap already
    sliced it, so the chars are the retained head+tail sizes; the session
    store keeps the full text.
    """
    entries = len(history) if history else 0
    chars = 0
    for entry in history or []:
        if isinstance(entry, PublicEffectEntry) and isinstance(
            entry.state, (CompletedEffectState, FailedEffectState, RunningEffectState)
        ):
            chars += len(entry.state.output_text)
    return entries, chars


def _type_name(obj: Any) -> str:
    kind = type(obj)
    if kind.__module__ == "builtins":
        return kind.__qualname__
    return f"{kind.__module__}.{kind.__qualname__}"


def _shallow_size(obj: Any) -> int:
    try:
        return sys.getsizeof(obj)
    except (TypeError, ValueError):
        return 0


def _rss_bytes() -> int:
    try:
        # Imported here: Windows has no resource module, and this file loads
        # with the harness adapter on every platform.
        import resource

        with open("/proc/self/statm", encoding="utf-8") as statm:
            pages = int(statm.read().split()[1])
        return pages * resource.getpagesize()
    except (ImportError, OSError):
        # macOS keeps no cheap live counter; 0 means unknown, and the peak still bounds it.
        return 0


def _peak_rss_bytes() -> int:
    try:
        import resource
    except ImportError:
        return 0
    return _peak(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


def _peak(ru_maxrss: int) -> int:
    # macOS reports ru_maxrss in bytes, Linux in kilobytes.
    return ru_maxrss if sys.platform == "darwin" else ru_maxrss * 1024


def _tracemalloc_top() -> list[TracemallocSite]:
    if not tracemalloc.is_tracing():
        return []
    statistics = tracemalloc.take_snapshot().statistics("lineno")[:TRACEMALLOC_TOP]
    sites: list[TracemallocSite] = []
    for stat in statistics:
        frame = stat.traceback[0]
        sites.append(
            TracemallocSite(
                file=frame.filename, line=frame.lineno or 0, bytes=stat.size
            )
        )
    return sites


__all__ = ["memory_snapshot", "session_history_memory"]
