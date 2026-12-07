"""Print client-e2e golden SVGs as numbered text rows, to review goldens after a sync.

Usage: uv run python golden_text.py client-e2e/goldens/<dir>/*.svg
"""

from __future__ import annotations

import html
import re
import sys

TEXT = re.compile(
    r'<text class="vibe-r\d+" x="([^"]+)" y="[^"]+"[^>]*clip-path="url\(#vibe-line-(\d+)\)"[^>]*>(.*?)</text>',
    re.S,
)


def render(path: str) -> str:
    rows: dict[int, dict[int, str]] = {}
    for xs, line, content in TEXT.findall(open(path, encoding="utf-8").read()):
        content = html.unescape(content)
        xs = [float(x) for x in xs.split()]
        row = rows.setdefault(int(line), {})
        if len(xs) == len(content) and len(xs) > 1:
            cols = [round(x / 12.2) for x in xs]
        else:
            start = round(xs[0] / 12.2)
            cols = list(range(start, start + len(content)))
        for col, ch in zip(cols, content, strict=False):
            row[col] = ch
    out: list[str] = []
    for r in range(max(rows) + 1 if rows else 0):
        row = rows.get(r, {})
        width = max(row) + 1 if row else 0
        out.append(
            f"{r + 1:2d}|" + "".join(row.get(c, " ") for c in range(width)).rstrip()
        )
    return "\n".join(out)


if __name__ == "__main__":
    for p in sys.argv[1:]:
        print(f"=== {p}")
        print(render(p))
