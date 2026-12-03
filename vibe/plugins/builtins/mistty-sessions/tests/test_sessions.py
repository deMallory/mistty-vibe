"""Rows for lib/session_store.py and the MCP server over synthetic stores.

The fixtures mirror the Vibe 3.1.5 session store on disk: meta.json, CURRENT,
the generation manifest and the projection chunk it names.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-sessions
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
SERVER = PLUGIN / "mcp" / "server.py"
sys.path.insert(0, str(PLUGIN / "lib"))

import session_store  # noqa: E402

GENERATION = "0000000000000001"


def write_session(
    home: Path,
    session_id: str,
    *,
    title: str,
    bumped_at: str,
    entries: list[dict],
    start_time: str = "2026-11-20T10:00:00+00:00",
    archived_at: str | None = None,
    with_projection: bool = True,
) -> None:
    """One 3.1.5-format session dir: meta.json, CURRENT, manifest, chunk."""
    session = home / "logs" / "session" / "unified" / session_id
    chunks = session / "chunks"
    chunks.mkdir(parents=True)
    manifest = {"generation": GENERATION, "manifest_version": 1}
    if with_projection:
        payload = json.dumps(entries).encode("utf-8")
        digest = hashlib.sha256(payload).hexdigest()
        (chunks / f"{digest}.json").write_bytes(payload)
        manifest["projection_state"] = {
            "chunks": [digest],
            "path": "projection-state.json",
        }
    generation_dir = session / "generations" / GENERATION
    generation_dir.mkdir(parents=True)
    manifest_text = json.dumps(manifest)
    (generation_dir / "manifest.json").write_text(manifest_text, encoding="utf-8")
    (session / "CURRENT").write_text(
        json.dumps({
            "generation": GENERATION,
            "manifest_sha256": hashlib.sha256(
                manifest_text.encode("utf-8")
            ).hexdigest(),
            "session_id": session_id,
            "store_format": "mistral.vibe.unified-session-store/v1",
            "store_format_minor": 10,
        }),
        encoding="utf-8",
    )
    meta = {
        "session_id": session_id,
        "title": title,
        "start_time": start_time,
        "end_time": None,
        "bumped_at": bumped_at,
        "environment": {"working_directory": "/repo"},
        "config": {"model_name": "mistral-large-4-0"},
        "archived_at": archived_at,
    }
    (session / "meta.json").write_text(json.dumps(meta), encoding="utf-8")


def entry(entry_id: str, at: str, role: str, text: str) -> dict:
    return {
        "id": entry_id,
        "createdAt": at,
        "role": role,
        "content": [{"type": "text", "text": text}],
    }


class Isolated(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self._saved = {
            name: os.environ.get(name) for name in ("VIBE_HOME", "PLUGIN_DATA")
        }
        os.environ["VIBE_HOME"] = str(self.home)
        self.addCleanup(self._restore)

    def _restore(self) -> None:
        for name, value in self._saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value

    def store(self) -> None:
        """Three sessions plus noise: newest first they are s1, s2, s3."""
        write_session(
            self.home,
            "s1",
            title="Deploy fix",
            bumped_at="2026-11-27T10:00:00+00:00",
            entries=[
                entry("e1", "1000", "user", "the deploy failed on friday"),
                entry("e2", "2000", "assistant", "rolled it back"),
            ],
        )
        write_session(
            self.home,
            "s2",
            title="Scratch notes",
            bumped_at="2026-11-26T09:00:00+00:00",
            entries=[entry("e1", "1000", "user", "hello sessions world")],
        )
        write_session(
            self.home,
            "s3",
            title="Broken projection",
            bumped_at="2026-11-25T09:00:00+00:00",
            entries=[entry("e1", "1000", "user", "never read")],
            with_projection=False,
        )
        (self.home / "logs" / "session" / "unified" / "not-a-session").write_text(
            "stray file", encoding="utf-8"
        )


class Store(Isolated):
    def setUp(self) -> None:
        super().setUp()
        self.store()

    def test_sessions_root_follows_vibe_home(self) -> None:
        """The store hangs off the home, at logs/session/unified."""
        self.assertEqual(
            session_store.sessions_root(), self.home / "logs" / "session" / "unified"
        )

    def test_sessions_root_recovers_the_home_from_plugin_data(self) -> None:
        """An MCP server sees only PLUGIN_DATA and still finds the home."""
        os.environ.pop("VIBE_HOME")
        os.environ["PLUGIN_DATA"] = str(
            self.home / "logs" / "data" / "s" / "mistty-sessions"
        )
        self.assertEqual(
            session_store.sessions_root(), self.home / "logs" / "session" / "unified"
        )

    def test_list_orders_by_newest_activity(self) -> None:
        """Sessions come newest first; stray files are skipped."""
        rows = session_store.list_sessions()
        self.assertEqual([row["session_id"] for row in rows], ["s1", "s2", "s3"])

    def test_list_respects_the_limit(self) -> None:
        self.assertEqual(len(session_store.list_sessions(2)), 2)

    def test_list_rows_carry_the_record(self) -> None:
        row = session_store.list_sessions()[0]
        self.assertEqual(row["title"], "Deploy fix")
        self.assertEqual(row["working_directory"], "/repo")
        self.assertEqual(row["model"], "mistral-large-4-0")
        self.assertFalse(row["archived"])

    def test_search_matches_a_title_word(self) -> None:
        rows = session_store.search_sessions("deploy")
        self.assertEqual([row["session_id"] for row in rows], ["s1"])
        self.assertIn("Deploy", rows[0]["matched"])

    def test_search_matches_transcript_text_case_insensitively(self) -> None:
        rows = session_store.search_sessions("FRIDAY")
        self.assertEqual([row["session_id"] for row in rows], ["s1"])
        self.assertIn("friday", rows[0]["matched"].lower())

    def test_search_without_a_query_is_empty(self) -> None:
        self.assertEqual(session_store.search_sessions("  "), [])

    def test_search_skips_archived_sessions(self) -> None:
        write_session(
            self.home,
            "s4",
            title="Archived deploy",
            bumped_at="2026-11-28T10:00:00+00:00",
            entries=[entry("e1", "1000", "user", "deploy again")],
            archived_at="2026-11-28T12:00:00+00:00",
        )
        rows = session_store.search_sessions("deploy")
        self.assertEqual([row["session_id"] for row in rows], ["s1"])

    def test_read_returns_the_transcript_oldest_first(self) -> None:
        result = session_store.read_session("s1")
        assert result is not None
        self.assertEqual(
            [row["role"] for row in result["entries"]], ["user", "assistant"]
        )
        self.assertEqual(result["entries"][0]["text"], "the deploy failed on friday")
        self.assertEqual(result["entries_total"], 2)
        self.assertFalse(result["truncated"])

    def test_read_limit_keeps_the_newest_entries(self) -> None:
        result = session_store.read_session("s1", 1)
        assert result is not None
        self.assertEqual([row["text"] for row in result["entries"]], ["rolled it back"])
        self.assertEqual(result["entries_read"], 1)
        self.assertEqual(result["entries_total"], 2)

    def test_read_of_an_unknown_session_is_none(self) -> None:
        self.assertIsNone(session_store.read_session("missing"))

    def test_read_without_a_projection_gives_no_entries(self) -> None:
        result = session_store.read_session("s3")
        assert result is not None
        self.assertEqual(result["entries"], [])


class Server(Isolated):
    def setUp(self) -> None:
        super().setUp()
        self.store()

    def ask(self, *requests: dict) -> list[dict]:
        lines = "".join(json.dumps({"jsonrpc": "2.0", **r}) + "\n" for r in requests)
        done = subprocess.run(
            [sys.executable, str(SERVER)],
            input=lines,
            capture_output=True,
            text=True,
            env={**os.environ, "VIBE_HOME": str(self.home)},
            check=True,
        )
        return [json.loads(line) for line in done.stdout.splitlines()]

    def test_tools_list_offers_the_three_tools(self) -> None:
        replies = self.ask(
            {"method": "initialize", "id": 1}, {"method": "tools/list", "id": 2}
        )
        tools = replies[1]["result"]["tools"]
        self.assertEqual(
            [tool["name"] for tool in tools],
            ["sessions_list", "sessions_search", "sessions_read"],
        )

    def test_call_lists_and_searches_and_reads(self) -> None:
        replies = self.ask(
            {"method": "initialize", "id": 1},
            {
                "method": "tools/call",
                "id": 2,
                "params": {"name": "sessions_list", "arguments": {}},
            },
            {
                "method": "tools/call",
                "id": 3,
                "params": {"name": "sessions_search", "arguments": {"query": "friday"}},
            },
            {
                "method": "tools/call",
                "id": 4,
                "params": {"name": "sessions_read", "arguments": {"session_id": "s2"}},
            },
        )
        listed = json.loads(replies[1]["result"]["content"][0]["text"])
        self.assertEqual([row["session_id"] for row in listed], ["s1", "s2", "s3"])
        searched = replies[2]["result"]["structuredContent"]
        self.assertEqual([row["session_id"] for row in searched["hits"]], ["s1"])
        read = replies[3]["result"]["structuredContent"]
        self.assertEqual(read["entries"][0]["text"], "hello sessions world")

    def test_structured_content_is_an_object_for_every_tool(self) -> None:
        """MCP requires structuredContent to be an object, never an array."""
        replies = self.ask(
            {"method": "initialize", "id": 1},
            {
                "method": "tools/call",
                "id": 2,
                "params": {"name": "sessions_list", "arguments": {}},
            },
            {
                "method": "tools/call",
                "id": 3,
                "params": {"name": "sessions_search", "arguments": {"query": "friday"}},
            },
            {
                "method": "tools/call",
                "id": 4,
                "params": {"name": "sessions_read", "arguments": {"session_id": "s2"}},
            },
        )
        for reply in replies[1:]:
            self.assertIsInstance(reply["result"]["structuredContent"], dict)

    def test_call_of_an_unknown_session_is_an_error(self) -> None:
        replies = self.ask({
            "method": "tools/call",
            "id": 1,
            "params": {"name": "sessions_read", "arguments": {"session_id": "x"}},
        })
        self.assertTrue(replies[0]["result"]["isError"])

    def test_call_of_an_unknown_tool_is_an_error(self) -> None:
        replies = self.ask({
            "method": "tools/call",
            "id": 1,
            "params": {"name": "nope"},
        })
        self.assertTrue(replies[0]["result"]["isError"])

    def test_unknown_method_is_an_error_and_notifications_get_no_reply(self) -> None:
        replies = self.ask(
            {"method": "notifications/initialized"}, {"method": "bogus", "id": 9}
        )
        self.assertEqual(len(replies), 1)
        self.assertEqual(replies[0]["error"]["code"], -32601)


if __name__ == "__main__":
    unittest.main()
