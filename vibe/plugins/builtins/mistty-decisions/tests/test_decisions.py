"""Rows for the decision log, its MCP server, hook and CLI. Stdlib only: python3 -m unittest discover tests"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PLUGIN = Path(__file__).resolve().parent.parent
SERVER = PLUGIN / "mcp" / "server.py"
HOOK = PLUGIN / "hooks" / "decisions_turn.py"
CLI = PLUGIN / "bin" / "decisions.py"
sys.path.insert(0, str(PLUGIN / "lib"))

import decision_store as ds

ARGS = {"kind": "direction", "summary": "Keep the parser in one module."}


class Isolated(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        previous = os.environ.get("VIBE_HOME")
        os.environ["VIBE_HOME"] = str(self.home)
        self.addCleanup(
            lambda: (
                os.environ.pop("VIBE_HOME")
                if previous is None
                else os.environ.update(VIBE_HOME=previous)
            )
        )

    def env(self, session: str | None = None) -> dict[str, str]:
        env = {**os.environ, "VIBE_HOME": str(self.home)}
        if session:
            env["PLUGIN_DATA"] = str(
                self.home / "logs" / "data" / session / "mistty-decisions"
            )
        return env

    def mcp(self, session: str | None, *requests: dict) -> list[dict]:
        lines = "".join(json.dumps({"jsonrpc": "2.0", **r}) + "\n" for r in requests)
        out = subprocess.run(
            [sys.executable, str(SERVER)],
            input=lines,
            capture_output=True,
            text=True,
            env=self.env(session),
            check=True,
        ).stdout
        return [json.loads(line) for line in out.splitlines()]

    def call(self, session: str, arguments: dict) -> dict:
        return self.mcp(
            session,
            {
                "id": 1,
                "method": "tools/call",
                "params": {"name": "decision_log", "arguments": arguments},
            },
        )[0]["result"]

    def hook(self, session: str, parent: str | None = None) -> str:
        event = {
            "hook_event_name": "pre_agent",
            "session_id": session,
            "parent_session_id": parent,
            "prompt": "go",
        }
        return subprocess.run(
            [sys.executable, str(HOOK)],
            input=json.dumps(event),
            capture_output=True,
            text=True,
            env=self.env(),
            check=True,
        ).stdout

    def cli(self, *args: str) -> str:
        return subprocess.run(
            [sys.executable, str(CLI), *args],
            capture_output=True,
            text=True,
            env=self.env(),
        ).stdout.strip()


class Store(Isolated):
    def test_a_write_stores_d1_in_the_root_store(self) -> None:
        self.assertEqual(ds.write("root", ARGS), {"id": "D1", "open": 1})
        store, _ = ds.load_store(ds.store_path("root"))
        self.assertEqual(
            [(line.id, line.session_id, line.author) for line in store.lines],
            [("D1", "root", "model")],
        )

    def test_ids_are_never_reused_after_a_trim(self) -> None:
        store = ds.DecisionStore()
        for n in range(ds.MAX_LINES):
            line = ds.DecisionLine(
                id=f"D{n + 1}",
                session_id="s",
                kind="direction",
                summary="x",
                created_at="t",
                verdict=ds.RATIFIED,
            )
            ds.append_line(store, line)
        ds.save_store(ds.store_path("root"), store)
        self.assertEqual(ds.write("root", ARGS)["id"], f"D{ds.MAX_LINES + 1}")
        self.assertEqual(
            len(ds.load_store(ds.store_path("root"))[0].lines), ds.MAX_LINES
        )

    def test_open_lines_survive_the_trim(self) -> None:
        store = ds.DecisionStore()
        for n in range(ds.MAX_LINES + 5):
            verdict = ds.OPEN if n % 2 == 0 else ds.RATIFIED
            ds.append_line(
                store,
                ds.DecisionLine(
                    id=f"D{n + 1}",
                    session_id="s",
                    kind="direction",
                    summary="x",
                    created_at="t",
                    verdict=verdict,
                ),
            )
        self.assertEqual(len(store.lines), ds.MAX_LINES)
        self.assertEqual(store.open_count, (ds.MAX_LINES + 5 + 1) // 2)
        self.assertEqual(store.lines[0].id, "D1")

    def test_a_corrupt_store_loads_empty_keeps_the_bad_file_and_writes_on(self) -> None:
        path = ds.store_path("root")
        path.parent.mkdir(parents=True)
        path.write_text("{not json", encoding="utf-8")
        self.assertEqual(ds.load_store(path), (ds.DecisionStore(), True))
        self.assertEqual(ds.write("root", ARGS)["id"], "D1")
        self.assertEqual(
            path.with_name("decisions.json.bad").read_text(encoding="utf-8"),
            "{not json",
        )
        self.assertEqual([line.id for line in ds.load_store(path)[0].lines], ["D1"])

    def test_over_long_fields_are_cut_with_an_ellipsis(self) -> None:
        ds.write(
            "root",
            {
                **ARGS,
                "summary": "s" * 300,
                "rejected": "r" * 300,
                "evidence": ["e" * 300] * 5,
            },
        )
        line = ds.load_store(ds.store_path("root"))[0].lines[0]
        self.assertEqual(len(line.summary), ds.SUMMARY_MAX)
        self.assertTrue(line.summary.endswith("…"))
        self.assertEqual(len(line.rejected), ds.FIELD_MAX)
        self.assertEqual(
            [len(e) for e in line.evidence], [ds.FIELD_MAX] * ds.EVIDENCE_MAX
        )

    def test_unknown_keys_in_a_stored_line_are_ignored(self) -> None:
        path = ds.store_path("root")
        path.parent.mkdir(parents=True)
        raw = {
            "next_id": 2,
            "lines": [
                {
                    "id": "D1",
                    "session_id": "s",
                    "kind": "direction",
                    "summary": "x",
                    "created_at": "t",
                    "author": "harness",
                    "harness_key": "k",
                    "hits": 3,
                }
            ],
        }
        path.write_text(json.dumps(raw), encoding="utf-8")
        self.assertEqual(ds.load_store(path)[0].lines[0].author, "harness")

    def test_a_view_holds_the_newest_50_open_then_the_newest_20_settled(self) -> None:
        store = ds.DecisionStore()
        for n in range(60):
            ds.append_line(
                store,
                ds.DecisionLine(
                    id=f"O{n}",
                    session_id="s",
                    kind="direction",
                    summary="x",
                    created_at="t",
                ),
            )
            ds.append_line(
                store,
                ds.DecisionLine(
                    id=f"S{n}",
                    session_id="s",
                    kind="direction",
                    summary="x",
                    created_at="t",
                    verdict=ds.RATIFIED,
                ),
            )
        ids = [line.id for line in ds.view(store)]
        self.assertEqual(ids[:1] + ids[49:51] + ids[-1:], ["O10", "O59", "S40", "S59"])
        self.assertEqual(len(ids), 70)


class Server(Isolated):
    def test_tools_list_carries_the_2x_description(self) -> None:
        replies = self.mcp(
            "root",
            {
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2025-06-18"},
            },
            {"method": "notifications/initialized"},
            {"id": 2, "method": "tools/list"},
        )
        self.assertEqual([r["id"] for r in replies], [1, 2])
        tool = replies[1]["result"]["tools"][0]
        self.assertEqual(tool["name"], "decision_log")
        self.assertIn("A standing grant is not an answer", tool["description"])
        self.assertIn("Never put secrets in evidence.", tool["description"])

    def test_a_call_returns_the_id_and_open_count(self) -> None:
        result = self.call("root", ARGS)
        self.assertEqual(
            json.loads(result["content"][0]["text"]), {"id": "D1", "open": 1}
        )
        self.assertNotIn("isError", result)

    def test_an_empty_summary_names_the_field(self) -> None:
        result = self.call("root", {**ARGS, "summary": "  "})
        self.assertTrue(result["isError"])
        self.assertEqual(
            result["content"][0]["text"],
            "The decision was not saved: summary is empty.",
        )

    def test_an_unknown_kind_is_refused(self) -> None:
        result = self.call("root", {**ARGS, "kind": "opinion"})
        self.assertTrue(result["isError"])
        self.assertIn(
            "kind must be irreversible or direction", result["content"][0]["text"]
        )

    def test_no_plugin_data_means_no_session_id(self) -> None:
        result = self.mcp(
            None,
            {
                "id": 1,
                "method": "tools/call",
                "params": {"name": "decision_log", "arguments": ARGS},
            },
        )[0]["result"]
        self.assertIn("the call has no session id", result["content"][0]["text"])

    def test_root_and_children_write_the_root_store(self) -> None:
        self.assertEqual(self.hook("child-1", parent="root"), "")
        self.hook("child-2", parent="child-1")
        self.call("root", ARGS)
        self.call("child-1", ARGS)
        self.call("child-2", ARGS)
        store, _ = ds.load_store(ds.store_path("root"))
        self.assertEqual(
            [(line.id, line.session_id) for line in store.lines],
            [("D1", "root"), ("D2", "child-1"), ("D3", "child-2")],
        )
        self.assertFalse(ds.store_path("child-1").exists())


class Verdicts(Isolated):
    def test_reverse_sets_pending_and_the_next_root_turn_gets_the_undo_once(
        self,
    ) -> None:
        self.call("root", ARGS)
        self.call("root", {**ARGS, "summary": "Push the branch."})
        self.assertIn(
            "D2 reversed",
            self.cli("--session", "root", "reverse", "d2", "wrong", "branch"),
        )
        reply = json.loads(self.hook("root"))
        self.assertEqual(
            reply["hook_specific_output"]["additional_context"],
            "The user reversed D2 (Push the branch.): wrong branch. Undo it, or name what blocks the undo.",
        )
        self.assertEqual(self.hook("root"), "")
        self.assertEqual(
            ds.load_store(ds.store_path("root"))[0].find("D2").undo_state, ds.UNDO_ASKED
        )

    def test_a_child_turn_never_takes_the_undo(self) -> None:
        self.call("root", ARGS)
        self.cli("--session", "root", "reverse", "D1")
        self.assertEqual(self.hook("child-1", parent="root"), "")
        self.assertIn("reversed D1", self.hook("root"))

    def test_ratify_one_all_and_list(self) -> None:
        for summary in ("One.", "Two.", "Three."):
            self.call("root", {**ARGS, "summary": summary})
        self.assertEqual(self.cli("ratify", "D1"), "D1 ratified.")
        self.assertEqual(self.cli("ratify", "D1"), "No open decision D1.")
        listing = self.cli("list")
        self.assertNotIn("D1", listing)
        self.assertIn("D2 [direction] Two. (model,", listing)
        self.assertEqual(self.cli("ratify", "all", "fine"), "2 decisions ratified.")
        self.assertEqual(self.cli("list"), "No open decisions.")
        self.assertIn("D3 [direction] Three.", self.cli("list", "all"))
        self.assertTrue(self.cli("list", "all").endswith("ratified"))

    def test_a_child_id_resolves_to_its_root_in_the_cli(self) -> None:
        self.hook("child-1", parent="root")
        self.call("child-1", ARGS)
        self.assertEqual(
            self.cli("--session", "child-1", "ratify", "D1"), "D1 ratified."
        )

    def test_bad_hook_input_passes_silently(self) -> None:
        result = subprocess.run(
            [sys.executable, str(HOOK)],
            input="not json",
            capture_output=True,
            text=True,
            env=self.env(),
        )
        self.assertEqual((result.returncode, result.stdout), (0, ""))


if __name__ == "__main__":
    unittest.main()
