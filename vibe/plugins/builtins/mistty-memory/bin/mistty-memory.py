"""Add, list and forget Mistty memory records. Stdlib only.

    python3 bin/mistty-memory.py add --type rule --subject no-full-suite \
        --statement "Run only the targeted tests." [--why ...] [--how ...] [--scope repo|global]
    python3 bin/mistty-memory.py list [--all] [--json]
    python3 bin/mistty-memory.py forget <key-or-hash>
    python3 bin/mistty-memory.py import <index.md> [--type rule] [--scope repo|global] [--apply]

The repo is the one holding the working directory, or --cwd. A forgotten
record is closed with no successor, and the same key or statement is refused
on a later add. Import reads one record per top-level `- ` line of a markdown
index and only prints what it would do until --apply is given.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

# Vibe digests the installed folder; a __pycache__ written into it breaks the pin.
sys.dont_write_bytecode = True

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

from memory_store import (
    CLOSED,
    CONTESTED,
    RESIGHTING,
    SCOPES,
    TYPES,
    RecordError,
    Store,
    index_lines,
    make_record,
    preview,
    subject_for,
)


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="mistty-memory")
    root.add_argument(
        "--cwd", type=Path, default=Path.cwd(), help="a folder inside the repo"
    )
    commands = root.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add", help="store one record")
    add.add_argument("--type", required=True, choices=TYPES)
    add.add_argument("--subject", required=True, help="kebab-case slug")
    add.add_argument("--statement", required=True)
    add.add_argument("--why", default="")
    add.add_argument("--how", default="", help="how to apply it")
    add.add_argument("--scope", default="repo", choices=SCOPES)
    listing = commands.add_parser("list", help="show live records")
    listing.add_argument(
        "--all", action="store_true", help="include forgotten and superseded records"
    )
    listing.add_argument("--json", action="store_true")
    forget = commands.add_parser("forget", help="close a record by key or hash")
    forget.add_argument("ref")
    importing = commands.add_parser(
        "import", help="one record per `- ` line of a markdown index"
    )
    importing.add_argument("file", type=Path)
    importing.add_argument("--type", default="rule", choices=TYPES)
    importing.add_argument("--scope", default="repo", choices=SCOPES)
    importing.add_argument(
        "--apply", action="store_true", help="write the records; without it, a dry run"
    )
    return root


def run_add(args: argparse.Namespace) -> int:
    try:
        record = make_record(
            type_=args.type,
            scope=args.scope,
            subject=args.subject,
            statement=args.statement,
            why=args.why,
            how_to_apply=args.how,
        )
    except RecordError as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2
    verdict, match = Store.for_scope(args.scope, args.cwd).admit(record)
    if verdict == CLOSED:
        print(f"refused: {match['key'] if match else record['key']} was forgotten")
        return 1
    if verdict == RESIGHTING and match:
        print(f"seen again: {match['key']} ({match.get('seen_count', 1)} times)")
    elif verdict == CONTESTED and match:
        print(
            f"contested: {record['key']} reads close to {match['key']}; both kept, neither recalled as one"
        )
    else:
        print(f"stored: {record['key']} {record['content_hash']}")
    return 0


def run_list(args: argparse.Namespace) -> int:
    records = []
    for scope in SCOPES:
        store = Store.for_scope(scope, args.cwd)
        records += store.records() if args.all else store.live()
    if args.json:
        for record in records:
            print(json.dumps(record, ensure_ascii=False))
        return 0
    for record in records:
        print(
            f"{record['content_hash']}  {record['status']:<10} x{record.get('seen_count', 1):<3} {record['key']}"
        )
        print(f"    {record['statement']}")
    if not records:
        print("no records")
    return 0


def run_forget(args: argparse.Namespace) -> int:
    closed = []
    for scope in SCOPES:
        closed += Store.for_scope(scope, args.cwd).forget(args.ref)
    if not closed:
        print(f"no live record has key or hash {args.ref}")
        return 1
    for record in closed:
        print(f"forgotten: {record['key']} {record['content_hash']}")
    return 0


def run_import(args: argparse.Namespace) -> int:
    try:
        text = args.file.read_text(encoding="utf-8", errors="replace")
    except OSError as error:
        print(f"cannot read {args.file}: {error}", file=sys.stderr)
        return 2
    candidates = [
        make_record(
            type_=args.type,
            scope=args.scope,
            subject=subject_for(s),
            statement=s,
            origin="import",
        )
        for s in index_lines(text)
    ]
    store = Store.for_scope(args.scope, args.cwd)
    if args.apply:
        decisions = [(*store.admit(c), c) for c in candidates]
        rows = [(verdict, c, match) for verdict, match, c in decisions]
    else:
        rows = preview(candidates, store.records())
    counts: dict[str, int] = {}
    for verdict, candidate, match in rows:
        counts[verdict] = counts.get(verdict, 0) + 1
        against = f" (matches {match['key']})" if match and verdict != "new" else ""
        print(f"{verdict:<10} {candidate['key']}{against}")
    summary = (
        ", ".join(f"{n} {v}" for v, n in sorted(counts.items())) or "no `- ` lines"
    )
    print(f"{'imported' if args.apply else 'dry run, nothing written'}: {summary}")
    return 0


def main(argv: list[str]) -> int:
    args = parser().parse_args(argv)
    match args.command:
        case "add":
            return run_add(args)
        case "list":
            return run_list(args)
        case "import":
            return run_import(args)
        case _:
            return run_forget(args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
