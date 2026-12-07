"""Watch a folder that may not exist yet, without waking on unrelated writes.

While the target folder is missing, its nearest existing parent is watched
non-recursively, so a write anywhere else under that parent stays silent;
as folders on the target's path appear, the watch re-roots one level deeper,
and once the target exists it is watched recursively, the batch that
announced that final re-root being yielded so the caller re-reads once
(MTY-1258).
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from pathlib import Path

import watchfiles

type ChangeBatch = set[tuple[watchfiles.Change, str]]


def _nearest_existing_ancestor(target: Path) -> Path:
    watched = target
    while not watched.exists() and watched.parent != watched:
        watched = watched.parent
    return watched


async def awatch_rooted(
    target: Path, *, relevant: Callable[[Path], bool]
) -> AsyncIterator[ChangeBatch]:
    """Yield each change batch of ``target`` that touches a relevant path.

    ``relevant`` is re-evaluated on every batch, so a caller can re-resolve
    what it watches while the watch runs (a remap of roots.json, say).
    """
    while True:
        watched = target if target.is_dir() else _nearest_existing_ancestor(target)
        recursive = watched == target
        changes = watchfiles.awatch(watched, recursive=recursive)
        try:
            async for batch in changes:
                paths = [Path(path) for _, path in batch]
                re_root = (
                    not recursive and _nearest_existing_ancestor(target) != watched
                )
                if re_root and target.is_dir():
                    yield batch  # the target appeared; re-root and re-read
                if re_root:
                    break  # re-root one level deeper
                if any(relevant(path) for path in paths):
                    yield batch
        finally:
            await changes.aclose()
