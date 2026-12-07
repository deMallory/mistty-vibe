"""Count warnings per lint from `cargo clippy --message-format=json` on stdin.

Prints one JSON object: built, counts (lint, hits) and unknown (lint names rustc
rejected). `--all-targets` reports a shared span once per target, so hits are
deduplicated by lint and primary span.
"""

from __future__ import annotations

import json
import re
import sys

UNKNOWN = re.compile(r"unknown lint: `([^`]+)`")


def main() -> None:
    seen: set[tuple[str, str, int, int]] = set()
    counts: dict[str, int] = {}
    unknown: set[str] = set()
    built = False
    for line in sys.stdin:
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("reason") == "build-finished":
            built = bool(event.get("success"))
        if event.get("reason") != "compiler-message":
            continue
        message = event.get("message") or {}
        code = (message.get("code") or {}).get("code")
        if not code:
            continue
        if code == "unknown_lints":
            unknown.update(UNKNOWN.findall(message.get("message", "")))
            continue
        span = next(
            (span for span in message.get("spans", []) if span.get("is_primary")), {}
        )
        key = (
            code,
            span.get("file_name", ""),
            span.get("line_start", 0),
            span.get("column_start", 0),
        )
        if key in seen:
            continue
        seen.add(key)
        counts[code] = counts.get(code, 0) + 1
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    print(
        json.dumps({
            "built": built,
            "counts": [{"lint": lint, "hits": hits} for lint, hits in ranked],
            "unknown": sorted(unknown),
        })
    )


if __name__ == "__main__":
    main()
