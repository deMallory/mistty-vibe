"""Rows for lib/script.py, the MCP server over real stdio, and the store root.

The server rows spawn the server as Vibe would and speak JSON-RPC over its
stdin/stdout. The last row records the server process's cwd (lsof) and env
key names (the server's own startup write) into tmp/demo-1204-cwd-probe.log
and tmp/demo-1204-env-probe.log: the in-repo half of the plan question 5
answer (whether the server inherits the session cwd).

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-workflows
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
SERVER = PLUGIN / "mcp" / "server.py"
WORKTREE_ROOT = PLUGIN.parents[3]
sys.path.insert(0, str(PLUGIN / "lib"))
sys.path.insert(0, str(PLUGIN / "_shared"))

import script  # noqa: E402
import store_root  # noqa: E402

TWO_STEP = """
meta = {
    "name": "two-step",
    "description": "Two steps, one after the other.",
    "phases": [
        {"title": "Research", "detail": "Gather the facts."},
        {"title": "Write", "detail": "Land the summary."},
    ],
    "when_to_use": "Use for a two-step task.",
}

def research():
    pass

research()
"""


def ask(*requests: dict, env: dict[str, str] | None = None) -> list[dict]:
    """One server run over real stdio: every request in, every reply out."""
    lines = "".join(json.dumps({"jsonrpc": "2.0", **r}) + "\n" for r in requests)
    done = subprocess.run(
        [sys.executable, str(SERVER)],
        input=lines,
        capture_output=True,
        text=True,
        env={**os.environ, **(env or {})},
        check=True,
    )
    return [json.loads(line) for line in done.stdout.splitlines()]


class Script(unittest.TestCase):
    def test_two_step_script_parses_to_a_spec(self) -> None:
        spec = script.parse_workflow(TWO_STEP)
        self.assertEqual(spec.name, "two-step")
        self.assertEqual(spec.description, "Two steps, one after the other.")
        self.assertEqual([p.title for p in spec.phases], ["Research", "Write"])
        self.assertEqual(spec.phases[0].detail, "Gather the facts.")
        self.assertEqual(spec.when_to_use, "Use for a two-step task.")

    def test_broken_syntax_raises_a_readable_error(self) -> None:
        with self.assertRaises(script.WorkflowScriptError) as raised:
            script.parse_workflow("meta = {")
        self.assertNotIn("Traceback", str(raised.exception))

    def test_meta_must_be_assigned_first(self) -> None:
        with self.assertRaises(script.WorkflowScriptError):
            script.parse_workflow("x = 1")

    def test_unknown_meta_key_is_rejected(self) -> None:
        with self.assertRaises(script.WorkflowScriptError):
            script.parse_workflow('meta = {"name": "a", "description": "d", "no": 1}')


class StoreRoot(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self._saved = {
            name: os.environ.get(name) for name in ("VIBE_HOME", "PLUGIN_DATA")
        }
        self.addCleanup(self._restore)

    def _restore(self) -> None:
        for name, value in self._saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value

    def test_store_root_follows_vibe_home(self) -> None:
        os.environ["VIBE_HOME"] = str(self.home)
        self.assertEqual(
            store_root.store_root("mistty-workflows"),
            self.home / "mistty-hub" / "mistty-workflows",
        )

    def test_store_root_recovers_the_home_from_plugin_data(self) -> None:
        os.environ.pop("VIBE_HOME", None)
        os.environ["PLUGIN_DATA"] = str(
            self.home / "logs" / "data" / "s" / "mistty-workflows"
        )
        self.assertEqual(
            store_root.store_root("mistty-workflows"),
            self.home / "mistty-hub" / "mistty-workflows",
        )


class Server(unittest.TestCase):
    def test_tools_list_offers_the_six_workflow_tools(self) -> None:
        replies = ask(
            {"method": "initialize", "id": 1}, {"method": "tools/list", "id": 2}
        )
        tools = replies[1]["result"]["tools"]
        self.assertEqual(
            [tool["name"] for tool in tools],
            [
                "workflows_validate",
                "workflows_start",
                "workflows_report",
                "workflows_control",
                "workflows_list",
                "workflows_save",
            ],
        )

    def test_validate_returns_the_parsed_meta_of_a_two_step_script(self) -> None:
        replies = ask(
            {"method": "initialize", "id": 1},
            {
                "method": "tools/call",
                "id": 2,
                "params": {
                    "name": "workflows_validate",
                    "arguments": {"source": TWO_STEP},
                },
            },
        )
        result = replies[1]["result"]
        meta = result["structuredContent"]["meta"]
        self.assertTrue(result["structuredContent"]["valid"])
        self.assertEqual(meta["name"], "two-step")
        self.assertEqual([p["title"] for p in meta["phases"]], ["Research", "Write"])
        self.assertEqual(json.loads(result["content"][0]["text"])["name"], "two-step")

    def test_validate_accepts_a_catalog_name_like_start(self) -> None:
        """The doc's rule: start and validate take exactly one of source or name."""
        with tempfile.TemporaryDirectory() as workdir:
            replies = ask(
                {"method": "initialize", "id": 1},
                {
                    "method": "tools/call",
                    "id": 2,
                    "params": {
                        "name": "workflows_validate",
                        "arguments": {"name": "deep-research", "workdir": workdir},
                    },
                },
            )
        result = replies[1]["result"]
        structured = result["structuredContent"]
        self.assertTrue(structured["valid"])
        self.assertEqual(structured["meta"]["name"], "deep-research")

    def test_validate_refuses_source_and_name_together(self) -> None:
        replies = ask({
            "method": "tools/call",
            "id": 1,
            "params": {
                "name": "workflows_validate",
                "arguments": {"source": TWO_STEP, "name": "deep-research"},
            },
        })
        structured = replies[0]["result"]["structuredContent"]
        self.assertFalse(structured["valid"])
        self.assertEqual(structured["error"], "source and name both given")

    def test_broken_script_is_a_readable_error_not_a_transport_failure(self) -> None:
        """A broken script answers as a tool error; the server stays up."""
        replies = ask(
            {"method": "initialize", "id": 1},
            {
                "method": "tools/call",
                "id": 2,
                "params": {
                    "name": "workflows_validate",
                    "arguments": {
                        "source": 'meta = {"name": "Bad Name", "description": "d"}'
                    },
                },
            },
            {
                "method": "tools/call",
                "id": 3,
                "params": {
                    "name": "workflows_validate",
                    "arguments": {"source": TWO_STEP},
                },
            },
        )
        broken = replies[1]["result"]
        self.assertTrue(broken["isError"])
        self.assertIn("does not validate", broken["content"][0]["text"])
        self.assertFalse(broken["structuredContent"]["valid"])
        self.assertIn("hyphens", broken["structuredContent"]["error"])
        after = replies[2]["result"]
        self.assertTrue(after["structuredContent"]["valid"])

    def test_structured_content_is_an_object_for_every_tool_result(self) -> None:
        """MCP requires structuredContent to be an object, never an array."""
        replies = ask(
            {"method": "initialize", "id": 1},
            {
                "method": "tools/call",
                "id": 2,
                "params": {
                    "name": "workflows_validate",
                    "arguments": {"source": TWO_STEP},
                },
            },
            {
                "method": "tools/call",
                "id": 3,
                "params": {
                    "name": "workflows_validate",
                    "arguments": {"source": "meta = {"},
                },
            },
            {
                "method": "tools/call",
                "id": 4,
                "params": {"name": "workflows_validate", "arguments": {}},
            },
            {
                "method": "tools/call",
                "id": 5,
                "params": {"name": "nope", "arguments": {}},
            },
        )
        for reply in replies[1:]:
            self.assertIsInstance(reply["result"]["structuredContent"], dict)

    def test_unknown_method_is_an_error_and_notifications_get_no_reply(self) -> None:
        replies = ask(
            {"method": "notifications/initialized"}, {"method": "bogus", "id": 9}
        )
        self.assertEqual(len(replies), 1)
        self.assertEqual(replies[0]["error"]["code"], -32601)


class ServerProcessProbe(unittest.TestCase):
    """The in-repo half of the plan question 5 answer, logged to tmp/.

    Vibe always spawns a stdio MCP server with an explicit cwd
    (vibe/core/plugins/_native.py: _resolve_plugin_cwd defaults to the plugin
    root), so the server process never inherits the session cwd. This row
    proves the mechanism over real stdio: the cwd is observed live via lsof,
    and the env is observed through the server's own startup write
    (MISTTY_WORKFLOWS_ENV_LOG), which records env KEY NAMES only.
    """

    def test_server_cwd_and_env_are_recorded(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        spawn_cwd = home / "spawn-cwd"
        spawn_cwd.mkdir()
        plugin_data = home / "logs" / "data" / "s" / "mistty-workflows"
        env_log = WORKTREE_ROOT / "tmp" / "demo-1204-env-probe.log"
        env_log.parent.mkdir(parents=True, exist_ok=True)
        env_log.unlink(missing_ok=True)
        env = {
            "PATH": os.environ.get("PATH", ""),
            "PLUGIN_ROOT": str(PLUGIN),
            "PLUGIN_DATA": str(plugin_data),
            "MISTTY_WORKFLOWS_ENV_LOG": str(env_log),
        }
        assert "VIBE_HOME" not in env
        server = subprocess.Popen(
            [sys.executable, str(SERVER)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            cwd=str(spawn_cwd),
            env=env,
        )
        stdin, stdout = server.stdin, server.stdout
        assert stdin is not None and stdout is not None
        try:
            requests = "".join(
                json.dumps(r) + "\n"
                for r in (
                    {"jsonrpc": "2.0", "method": "initialize", "id": 1},
                    {"jsonrpc": "2.0", "method": "tools/list", "id": 2},
                )
            )
            stdin.write(requests)
            stdin.flush()
            replies = [stdout.readline() for _ in range(2)]
            self.assertIn("workflows_validate", replies[1])
            observed_cwd = self._observed_cwd(server.pid)
        finally:
            server.terminate()
            server.wait(timeout=10)
        self.assertEqual(Path(observed_cwd).resolve(), spawn_cwd.resolve())
        observed_keys = env_log.read_text(encoding="utf-8").splitlines()
        self.assertIn("PLUGIN_DATA", observed_keys)
        self.assertIn("MISTTY_WORKFLOWS_ENV_LOG", observed_keys)
        self.assertNotIn("VIBE_HOME", observed_keys)
        log = WORKTREE_ROOT / "tmp" / "demo-1204-cwd-probe.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(
            "workflows MCP server process probe (pytest over real stdio)\n"
            f"spawn cwd: {spawn_cwd}\n"
            f"observed cwd (lsof): {observed_cwd}\n"
            f"observed env key names (server startup write): {observed_keys}\n"
            "finding: the server runs in the cwd the spawner passes, and its env\n"
            "is exactly the spawner's dict (VIBE_HOME absent, PLUGIN_DATA\n"
            "present); Vibe always passes the plugin root\n"
            "(vibe/core/plugins/_native.py _resolve_plugin_cwd, default\n"
            "plugin.root), never the session cwd, so workflows_list and\n"
            "workflows_start need an explicit workdir parameter for\n"
            "project-scope catalog discovery.\n",
            encoding="utf-8",
        )

    def _observed_cwd(self, pid: int) -> str:
        """The live process's cwd: /proc on Linux, lsof on macOS."""
        proc_cwd = Path(f"/proc/{pid}/cwd")
        if proc_cwd.exists():
            return os.readlink(proc_cwd)
        done = subprocess.run(
            ["lsof", "-a", "-p", str(pid), "-d", "cwd", "-Fn"],
            capture_output=True,
            text=True,
            check=False,
        )
        for line in done.stdout.splitlines():
            if line.startswith("n"):
                return line[1:]
        self.skipTest("no way to observe the server process cwd on this platform")


if __name__ == "__main__":
    unittest.main()
