#!/usr/bin/env python3
"""Extract reasoning (thinking) blocks from a MISTTy session journal.

Usage:
    UV_CACHE_DIR=$PWD/tmp/uv-cache uv run --no-sync python \
        .agents/skills/session-watch/extract.py <session-id> [--after <id8>] [--chars N]
    UV_CACHE_DIR=$PWD/tmp/uv-cache uv run --no-sync python \
        .agents/skills/session-watch/extract.py <session-id> --timeline

Reads ~/.mistty/logs/session/unified/<session-id>/journal/*.jsonl, pulls the
reasoning parts out of action_result records, dedups on payload.action_id
(the top-level record has no action_id; keying there collapses the run to the
first block), and prints one entry per block: its action id, character count,
whether visible assistant text shipped with it, and a preview.

--after <id8>   print only blocks after the record whose action_id starts with
                <id8> (the polling anchor; first 8 chars are enough).
--chars N       preview length per block, default 240. Use a large N to dump
                whole blocks.
--timeline      print the fleet-health timeline instead of reasoning blocks:
                per-turn tool/gate/ask counts, every steer with its channel,
                and any ask still unresolved at the tail (a parked turn).
"""

from __future__ import annotations

import argparse
from collections.abc import Iterable, Iterator
import datetime
import glob
import json
import os
import sys

JOURNAL_GLOB = "~/.mistty/logs/session/unified/{session_id}/journal/*.jsonl"


def reasoning_text(part: dict) -> str | None:
    if part.get("type") != "reasoning":
        return None
    if isinstance(part.get("text"), str) and part["text"]:
        return part["text"]
    chunks = []
    for item in part.get("content") or []:
        if isinstance(item, dict) and isinstance(item.get("text"), str):
            chunks.append(item["text"])
    return "".join(chunks) or None


def visible_text(parts: Iterable[dict]) -> str:
    lines = []
    for part in parts:
        if part.get("type") == "text" and isinstance(part.get("text"), str):
            lines.append(part["text"])
    return "\n".join(lines).strip()


def journal_records(session_id: str) -> list[dict]:
    paths = sorted(
        glob.glob(os.path.expanduser(JOURNAL_GLOB.format(session_id=session_id)))
    )
    records = []
    for path in paths:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    records.append(json.loads(line))
                except (json.JSONDecodeError, ValueError):
                    continue
    records.sort(key=lambda record: record.get("sequence") or 0)
    return records


def reasoning_times(session_id: str) -> dict[str, int | None]:
    """Map action_id -> createdAt (ms) from projection_delta records.

    The projection_delta entries carry ``createdAt`` for each reasoning block
    (id ``reasoning-<action_id>-0``); the action_result records do not.
    """
    times: dict[str, int | None] = {}
    for record in journal_records(session_id):
        if record.get("type") != "projection_delta":
            continue
        for delta in (record.get("payload") or {}).get("delta") or []:
            if delta.get("op") != "append_entry":
                continue
            entry = delta.get("entry") or {}
            eid = entry.get("id") or ""
            if not eid.startswith("reasoning-"):
                continue
            action_id = eid[len("reasoning-") :]
            if action_id.endswith("-0"):
                action_id = action_id[:-2]
            created_at = entry.get("createdAt")
            if action_id and created_at is not None:
                times[action_id] = created_at
    return times


def blocks_for(session_id: str) -> list[dict]:
    times = reasoning_times(session_id)
    seen: dict[str, dict] = {}
    order: list[str] = []
    for record in journal_records(session_id):
        if record.get("type") != "action_result":
            continue
        payload = record.get("payload") or {}
        action_id = payload.get("action_id")
        result = (payload.get("result") or {}).get("result") or {}
        parts = result.get("parts") or []
        reasoning = "\n".join(filter(None, (reasoning_text(p) for p in parts)))
        visible = visible_text(parts)
        if action_id is None:
            # Streaming continuation without an id: skip rather than
            # collapse everything under one synthetic key.
            continue
        if action_id in seen:
            # Later records for the same action may carry longer text
            # (streaming segments); keep the longest, keep position.
            if len(reasoning) > len(seen[action_id]["reasoning"]):
                seen[action_id]["reasoning"] = reasoning
            if visible and not seen[action_id]["visible"]:
                seen[action_id]["visible"] = visible
            continue
        seen[action_id] = {
            "id": action_id,
            "reasoning": reasoning,
            "visible": visible,
            "time_ms": times.get(action_id),
        }
        order.append(action_id)
    return [seen[aid] for aid in order]


# --- timeline mode ---------------------------------------------------------


def command_stream(session_id: str) -> Iterator[tuple[int, int | None, dict]]:
    """Yield (sequence, time_ms_or_None, command_dict) from core_input records.

    payload.input holds the command object under "command" with the
    determinism block (time_unix_ms) beside it; the input itself may be a
    JSON string rather than a dict.
    """
    for record in journal_records(session_id):
        if record.get("type") != "core_input":
            continue
        raw = (record.get("payload") or {}).get("input")
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except (json.JSONDecodeError, ValueError):
                continue
        if not isinstance(raw, dict):
            continue
        command = raw.get("command") or {}
        determinism = raw.get("determinism") or {}
        yield record.get("sequence") or 0, determinism.get("time_unix_ms"), command


def _fmt_time(time_ms: int | None) -> str:
    if not time_ms:
        return "--:--:--"
    return datetime.datetime.fromtimestamp(time_ms / 1000, datetime.UTC).strftime(
        "%H:%M:%S"
    )


def _permission_head(permission: object) -> str:
    if isinstance(permission, dict):
        pattern = permission.get("invocationPattern") or ""
    else:
        pattern = str(permission)
    return " ".join(str(pattern).strip().splitlines()[0:1])[:72]


def _new_turn(time_ms: int | None) -> dict:
    return {
        "start": time_ms,
        "tools": 0,
        "fails": 0,
        "gate_facts": 0,
        "asks": 0,
        "asks_with_grants": 0,
        "settled": None,
    }


def collect_turns(
    commands: Iterable[tuple[int, int | None, dict]],
) -> tuple[list[dict], tuple[int, int | None, str] | None]:
    """Fold the command stream into per-turn stats, and keep the last ask.

    Returns (turns, last_ask) where last_ask is (sequence, time_ms, pattern)
    when the journal tail ends on an unanswered ask — a parked turn.
    """
    turns: list[dict] = []
    current: dict | None = None
    last_ask: tuple[int, int | None, str] | None = None
    for seq, time_ms, command in commands:
        ctype = command.get("type")
        if ctype == "turn_queue_promote":
            if current:
                turns.append(current)
            # started_at is the turn's own clock, more precise than determinism.
            current = _new_turn(command.get("started_at") or time_ms)
            continue
        if current is None:
            continue
        if ctype in {"tool_succeeded", "tool_failed"}:
            key = "tools" if ctype == "tool_succeeded" else "fails"
            current[key] += 1
            last_ask = None
        elif ctype == "tool_gate_facts_reported":
            current["gate_facts"] += 1
        elif ctype == "tool_gate_resolved" and command.get("decision") == "ask":
            current["asks"] += 1
            if command.get("grants"):
                current["asks_with_grants"] += 1
            permissions = command.get("required_permissions") or []
            head = _permission_head(permissions[0]) if permissions else ""
            last_ask = (seq, time_ms, head)
        elif ctype == "turn_queue_terminal_settled" and current["settled"] is None:
            current["settled"] = time_ms
    if current:
        turns.append(current)
    return turns, last_ask


def collect_messages(
    commands: Iterable[tuple[int, int | None, dict]],
) -> list[tuple[int, int | None, str, str]]:
    """Collect user messages and steer lifecycle events, in order.

    Peer steers leave no record in the sender's journal — the recipient's
    stream is the only complete source.
    """
    events: list[tuple[int, int | None, str, str]] = []
    for seq, time_ms, command in commands:
        ctype = command.get("type")
        if ctype == "user_message":
            for part in command.get("content") or []:
                meta = part.get("_meta") or {}
                who = "user"
                if meta.get("vibe.origin") == "peer":
                    who = f"peer {str(meta.get('vibe.authorSessionId'))[:8]}"
                text = " ".join(str(part.get("text") or "").split())[:90]
                events.append((seq, time_ms, f"{command.get('mode')} {who}", text))
        elif ctype in {"turn_queue_steer_admit", "turn_queue_retire_steered"}:
            events.append((
                seq,
                time_ms,
                "queue-phase " + ctype.removeprefix("turn_queue_"),
                "",
            ))
    return events


def print_timeline(session_id: str) -> int:
    commands = list(command_stream(session_id))
    turns, last_ask = collect_turns(commands)
    messages = collect_messages(commands)

    # Interleave reasoning blocks by time.
    for block in blocks_for(session_id):
        if block["reasoning"]:
            preview = " ".join(block["reasoning"].split())[:80]
            messages.append((0, block.get("time_ms"), "reasoning", preview))
    messages.sort(key=lambda m: m[1] or 0)

    print(f"session {session_id}: {len(turns)} turns, {len(messages)} messages/steers")
    print("turns:")
    for index, turn in enumerate(turns, start=1):
        settled = _fmt_time(turn["settled"]) if turn["settled"] else "open"
        print(
            f"  [{index:>2}] {_fmt_time(turn['start'])} tools={turn['tools']} fails={turn['fails']}"
            f" gate_facts={turn['gate_facts']} asks={turn['asks']}"
            f" (with prior grant: {turn['asks_with_grants']}) settled={settled}"
        )
    if messages:
        print("messages/steers:")
        for _seq, time_ms, kind, text in messages:
            line = f"  {_fmt_time(time_ms)} {kind}"
            if text:
                line += f" | {text}"
            print(line)
    if last_ask:
        seq, time_ms, head = last_ask
        print(f"PARKED: unresolved ask since {_fmt_time(time_ms)} (seq {seq}): {head}")
    else:
        print("no unresolved ask at the tail")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("session_id", help="full session id")
    parser.add_argument(
        "--after",
        metavar="ID8",
        help="print only blocks after this action_id anchor (first 8 chars)",
    )
    parser.add_argument(
        "--chars", type=int, default=240, help="preview length per block (default 240)"
    )
    parser.add_argument(
        "--timeline",
        action="store_true",
        help="print turns, steers, and parked-ask state instead of reasoning blocks",
    )
    args = parser.parse_args()

    if args.timeline:
        return print_timeline(args.session_id)

    blocks = [block for block in blocks_for(args.session_id) if block["reasoning"]]
    if not blocks:
        journal_dir = os.path.expanduser(
            os.path.dirname(JOURNAL_GLOB.format(session_id=args.session_id))
        )
        print(
            f"no action_result reasoning blocks found for {args.session_id}",
            file=sys.stderr,
        )
        print(f"looked in {journal_dir}", file=sys.stderr)
        return 1

    anchor_index = -1
    if args.after:
        for index, block in enumerate(blocks):
            if block["id"].startswith(args.after):
                anchor_index = index
                break
        if anchor_index < 0:
            print(
                f"warning: anchor {args.after} not found in current journal segments "
                "(it may have compacted away); printing all blocks",
                file=sys.stderr,
            )
        blocks = blocks[anchor_index + 1 :] if anchor_index >= 0 else blocks

    total_chars = sum(len(block["reasoning"]) for block in blocks)
    print(
        f"session {args.session_id}: {len(blocks)} reasoning blocks, {total_chars} chars"
    )
    for index, block in enumerate(blocks, start=1):
        time_str = _fmt_time(block.get("time_ms"))
        print(
            f"[{index:>3}] {time_str} {block['id'][:16]}  chars={len(block['reasoning'])}"
        )
        preview = " ".join(block["reasoning"].split())
        if preview:
            print(f"      {preview[: args.chars]}")
        if block["visible"]:
            shown = " ".join(block["visible"].split())
            print(f"      visible: {shown[:120]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
