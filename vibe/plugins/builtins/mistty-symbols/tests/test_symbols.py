"""Rows for the symbols plugin: the index, the tool, and the MCP server over stdio.

The server rows spawn the server as Vibe would and speak JSON-RPC over its
stdin/stdout. The navigation rows pin the no-hang rule: with the prebuilt
vibe-lsp host binary absent (MTY-1193 pins it per platform), a definition
call must answer the fixed ``not_built`` sentence and end the process, so
the missing binary is a clear refusal, never a hang. The env overrides
MISTTY_SYMBOLS_LSP_HOST, MISTTY_SYMBOLS_PYTHON_SERVER and VIBE_HOME keep
those rows off this machine's real daemon and PATH.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-symbols
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from typing import Never
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
SERVER = PLUGIN / "mcp" / "server.py"
sys.path.insert(0, str(PLUGIN / "lib"))
sys.path.insert(0, str(PLUGIN / "_shared"))

# Load this plugin's `store_root` by path under its module name: another
# builtin's test suite (mistty-checks) ships a module of the same name, and
# whichever test file a pytest process collects first keeps the name in
# `sys.modules`.
_store_root_spec = importlib.util.spec_from_file_location(
    "store_root", PLUGIN / "_shared" / "store_root.py"
)
assert _store_root_spec is not None and _store_root_spec.loader is not None
store_root = importlib.util.module_from_spec(_store_root_spec)
sys.modules["store_root"] = store_root
_store_root_spec.loader.exec_module(store_root)

from indexer import PythonIndex  # noqa: E402
from rust_index import RustIndexUnavailable, rust_symbols  # noqa: E402
import sandbox_spawn  # noqa: E402
from symbols import (  # noqa: E402
    DEFAULT_SENSITIVE_PATTERNS,
    SymbolsArgs,
    SymbolsError,
    answer_navigation,
    matches_sensitive_pattern,
    run_symbols,
)

GREETER = '''"""One greeter module."""


def helper(name):
    """Helps greet."""
    return "hi " + name


class Greeter:
    """Greets people."""

    def greet(self, name):
        """Say hi."""
        return helper(name)


def other_helper():
    """Also helps."""
    return helper("x")


GREETING = helper("world")
'''

AGAIN = '''"""A second module."""

MODULE = "again"


def helper():
    return MODULE
'''


def make_workdir() -> tuple[str, str, str]:
    """A temp tree with two modules; returns (workdir, greeter, again) paths."""
    workdir = tempfile.mkdtemp(prefix="mty-1210-")
    pkg = Path(workdir) / "pkg"
    pkg.mkdir()
    greeter = pkg / "greeter.py"
    greeter.write_text(GREETER, encoding="utf-8")
    again = pkg / "again.py"
    again.write_text(AGAIN, encoding="utf-8")
    return workdir, str(greeter), str(again)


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
        timeout=90,
    )
    return [json.loads(line) for line in done.stdout.splitlines()]


def call(name: str, arguments: dict, request_id: int = 1) -> dict:
    return {
        "method": "tools/call",
        "id": request_id,
        "params": {"name": name, "arguments": arguments},
    }


class Index(unittest.TestCase):
    def setUp(self) -> None:
        self.workdir, self.greeter, self.again = make_workdir()
        self.addCleanup(subprocess.run, ["rm", "-rf", self.workdir], check=True)
        self.index = PythonIndex(self.workdir)
        with self.index.lock:
            self.index.refresh()

    def test_find_ranks_exact_before_prefix(self) -> None:
        names = [entry.name for entry in self.index.find("helper")]
        self.assertEqual(names[:2].count("helper"), 2)
        self.assertEqual(names[0], "helper")
        self.assertEqual(names[-1], "other_helper")
        exact = [entry.qualname for entry in self.index.find("helper", exact=True)]
        self.assertEqual(sorted(exact), ["helper", "helper"])

    def test_outline_lists_the_symbols_of_a_file(self) -> None:
        files = self.index.list_api(Path(self.greeter))
        self.assertEqual(len(files), 1)
        qualnames = {entry.qualname for entry in files[0].symbols}
        self.assertEqual(
            qualnames,
            {"helper", "Greeter", "Greeter.greet", "other_helper", "GREETING"},
        )
        kinds = {e.qualname: str(e.kind) for e in files[0].symbols}
        self.assertEqual(kinds["Greeter"], "class")
        self.assertEqual(kinds["helper"], "function")

    def test_call_sites_name_caller_and_callee(self) -> None:
        files = self.index.list_api(Path(self.greeter))
        calls = {(site.caller, site.callee) for site in files[0].calls}
        self.assertIn(("Greeter.greet", "helper"), calls)
        self.assertIn(("other_helper", "helper"), calls)
        self.assertIn(("<module>", "helper"), calls)

    def test_refresh_reports_changed_and_deleted_files(self) -> None:
        generation = self.index.generation
        greeter = Path(self.greeter)
        greeter.write_text(GREETER + "\nEXTRA = 1\n", encoding="utf-8")
        stat = greeter.stat()
        os.utime(greeter, (stat.st_atime, stat.st_mtime + 10))
        Path(self.again).unlink()
        with self.index.lock:
            self.index.refresh()
        events = self.index.events_since(generation)
        kinds = {(e.path, str(e.type)) for e in events.events}
        self.assertEqual(
            kinds, {("pkg/greeter.py", "changed"), ("pkg/again.py", "deleted")}
        )

    def test_run_symbols_search_outline_and_truncation(self) -> None:
        with self.index.lock:
            result = run_symbols(
                self.index,
                SymbolsArgs(action="search", name="helper"),
                sensitive_patterns=list(DEFAULT_SENSITIVE_PATTERNS),
            )
        self.assertEqual(result.status, "ok")
        self.assertEqual(result.row_count, 3)
        self.assertIn("other_helper", result.text)
        with self.index.lock:
            cut = run_symbols(
                self.index,
                SymbolsArgs(action="search", name="helper", max_entries=1),
                sensitive_patterns=list(DEFAULT_SENSITIVE_PATTERNS),
            )
        self.assertTrue(cut.was_truncated)
        self.assertIn("[truncated: 2 more rows", cut.text)
        with self.index.lock:
            byte_capped = run_symbols(
                self.index,
                SymbolsArgs(action="search", name="helper"),
                sensitive_patterns=list(DEFAULT_SENSITIVE_PATTERNS),
                max_output_bytes=60,
            )
        self.assertLessEqual(len(byte_capped.text.encode()), 60)
        self.assertTrue(byte_capped.was_truncated)

    def test_bad_arguments_are_refused_as_symbols_errors(self) -> None:
        for bad in (
            {"action": "nope", "workdir": self.workdir},
            {"action": "search", "name": "helper", "max_entries": 0},
            {"action": "definition", "name": "x", "line": "3"},
            {"action": "search", "name": "helper", "exact": "yes"},
        ):
            with self.assertRaises(SymbolsError):
                SymbolsArgs.from_arguments(bad)

    def test_sensitive_patterns_match_secret_files_not_sources(self) -> None:
        patterns = list(DEFAULT_SENSITIVE_PATTERNS)
        self.assertTrue(matches_sensitive_pattern("/a/b/.env", patterns))
        self.assertTrue(matches_sensitive_pattern("/a/b/.envrc", patterns))
        self.assertTrue(matches_sensitive_pattern("/a/b/.env.local", patterns))
        self.assertFalse(matches_sensitive_pattern("/a/b/greeter.py", patterns))


class Server(unittest.TestCase):
    def setUp(self) -> None:
        self.workdir, self.greeter, self.again = make_workdir()
        self.addCleanup(subprocess.run, ["rm", "-rf", self.workdir], check=True)

    def test_tools_list_offers_one_symbols_tool(self) -> None:
        replies = ask({"method": "tools/list", "id": 1})
        tools = replies[0]["result"]["tools"]
        self.assertEqual(len(tools), 1)
        self.assertEqual(tools[0]["name"], "symbols")
        self.assertIn("Look up Python and Rust symbols", tools[0]["description"])
        self.assertEqual(tools[0]["inputSchema"]["required"], ["action", "workdir"])

    def test_search_answers_rows_over_stdio(self) -> None:
        replies = ask(
            call(
                "symbols",
                {"action": "search", "name": "helper", "workdir": self.workdir},
            )
        )
        structured = replies[0]["result"]["structuredContent"]
        self.assertEqual(structured["status"], "ok")
        self.assertEqual(structured["row_count"], 3)
        self.assertFalse(replies[0]["result"]["isError"])
        self.assertEqual(structured["settled"]["verb"], "Found")
        rows = structured["rows"]
        self.assertEqual({row["name"] for row in rows}, {"helper", "other_helper"})

    def test_outline_of_a_file_over_stdio(self) -> None:
        replies = ask(
            call(
                "symbols",
                {
                    "action": "outline",
                    "path": "pkg/greeter.py",
                    "workdir": self.workdir,
                },
            )
        )
        structured = replies[0]["result"]["structuredContent"]
        self.assertEqual(structured["status"], "ok")
        self.assertEqual(
            {row["qualname"] for row in structured["rows"]},
            {"helper", "Greeter", "Greeter.greet", "other_helper", "GREETING"},
        )

    def test_unknown_name_is_not_found_not_an_error(self) -> None:
        replies = ask(
            call(
                "symbols",
                {"action": "search", "name": "nosuch", "workdir": self.workdir},
            )
        )
        result = replies[0]["result"]
        self.assertFalse(result["isError"])
        self.assertEqual(result["structuredContent"]["status"], "not_found")

    def test_navigation_without_a_host_refuses_before_locating(self) -> None:
        """MTY-1221: with no host installed, references refuses before indexing.

        The two same-name helper symbols stay observable at the lib level
        (EnsureScope.test_references_on_two_same_name_symbols_is_ambiguous);
        through the server the call cannot succeed, so it answers the fixed
        not_built sentence without walking anything.
        """
        replies = ask(
            call(
                "symbols",
                {"action": "references", "name": "helper", "workdir": self.workdir},
            )
        )
        result = replies[0]["result"]
        self.assertTrue(result["isError"])
        structured = result["structuredContent"]
        self.assertEqual(structured["status"], "unavailable")
        self.assertIn("The vibe-lsp host is not installed", structured["text"])

    def test_relative_workdir_is_refused(self) -> None:
        replies = ask(
            call("symbols", {"action": "search", "name": "helper", "workdir": "pkg"})
        )
        structured = replies[0]["result"]["structuredContent"]
        self.assertTrue(replies[0]["result"]["isError"])
        self.assertEqual(structured["error"], "missing workdir")

    def test_definition_without_the_host_binary_refuses_fast(self) -> None:
        """The missing prebuilt host answers not_built; the server never hangs."""
        with tempfile.TemporaryDirectory() as home:
            env = {
                "VIBE_HOME": home,
                "MISTTY_SYMBOLS_LSP_HOST": str(Path(home) / "missing-vibe-lsp"),
                "MISTTY_SYMBOLS_PYTHON_SERVER": "/bin/cat",
            }
            line = GREETER.splitlines().index("        return helper(name)") + 1
            started = time.monotonic()
            replies = ask(
                call(
                    "symbols",
                    {
                        "action": "definition",
                        "name": "helper",
                        "path": "pkg/greeter.py",
                        "line": line,
                        "workdir": self.workdir,
                    },
                ),
                env=env,
            )
        self.assertLess(time.monotonic() - started, 30)
        result = replies[0]["result"]
        self.assertTrue(result["isError"])
        structured = result["structuredContent"]
        self.assertEqual(structured["status"], "unavailable")
        self.assertIn("The vibe-lsp host is not installed", structured["text"])
        self.assertIn("prebuilt", structured["text"])

    def test_unknown_tool_is_a_structured_error(self) -> None:
        replies = ask(call("nope", {}))
        structured = replies[0]["result"]["structuredContent"]
        self.assertEqual(structured["error"], "unknown tool nope")


class EnsureScope(unittest.TestCase):
    """The lazy first answer (MTY-1221): a call indexes only the files it names."""

    def setUp(self) -> None:
        self.workdir, self.greeter, self.again = make_workdir()
        self.addCleanup(subprocess.run, ["rm", "-rf", self.workdir], check=True)
        self.index = PythonIndex(self.workdir)

    def _indexed_files(self) -> set[str]:
        return {fi.file for fi in self.index.list_api(Path(self.workdir))}

    def test_one_file_answers_without_the_rest_of_the_tree(self) -> None:
        with self.index.lock:
            self.index.ensure_scope(Path(self.greeter))
        self.assertEqual(self._indexed_files(), {"pkg/greeter.py"})
        self.assertFalse(self.index.complete)
        # A scoped parse takes no event baseline: nothing is recorded yet.
        self.assertEqual(self.index.generation, 0)

    def test_a_directory_scope_indexes_only_its_files(self) -> None:
        with self.index.lock:
            self.index.ensure_scope(Path(self.greeter).parent)
        self.assertEqual(self._indexed_files(), {"pkg/greeter.py", "pkg/again.py"})
        self.assertFalse(self.index.complete)

    def test_the_workdir_scope_is_the_full_refresh(self) -> None:
        with self.index.lock:
            self.index.ensure_scope(Path(self.workdir))
        self.assertEqual(self._indexed_files(), {"pkg/greeter.py", "pkg/again.py"})
        self.assertTrue(self.index.complete)

    def test_a_scope_outside_the_workdir_indexes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as outside:
            with self.index.lock:
                snapshot = self.index.ensure_scope(Path(outside))
        self.assertEqual(snapshot.files, {})
        self.assertEqual(self._indexed_files(), set())

    def test_a_repeated_scope_is_a_cache_hit(self) -> None:
        with self.index.lock:
            self.index.ensure_scope(Path(self.greeter))
            first = self.index.list_api(Path(self.greeter))[0]
            self.index.ensure_scope(Path(self.greeter))
            second = self.index.list_api(Path(self.greeter))[0]
        self.assertIs(first, second)

    def test_references_on_two_same_name_symbols_is_ambiguous(self) -> None:
        """The ambiguity answer needs no host: the port is never reached."""

        class _UnreachablePort:
            def prepare(self, *_args, **_kwargs) -> Never:  # noqa: ANN001, ANN002, ANN003
                raise AssertionError("an ambiguous call must not reach the port")

            def query(self, *_args, **_kwargs) -> Never:  # noqa: ANN001, ANN002, ANN003
                raise AssertionError("an ambiguous call must not reach the port")

        result = answer_navigation(
            self.index,
            SymbolsArgs(action="references", name="helper"),
            port=_UnreachablePort(),
            sensitive_patterns=list(DEFAULT_SENSITIVE_PATTERNS),
        )
        self.assertEqual(result.status, "ambiguous")
        self.assertIn("greeter.py", result.text)
        self.assertIn("again.py", result.text)
        self.assertEqual(self.index.generation, 0)


class ServerLazy(unittest.TestCase):
    """The cold-index rules (MTY-1221), in-process: fresh module per row."""

    @staticmethod
    def _server_module() -> object:
        spec = importlib.util.spec_from_file_location("symbols_server_lazy", SERVER)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def setUp(self) -> None:
        self.workdir, self.greeter, self.again = make_workdir()
        self.addCleanup(subprocess.run, ["rm", "-rf", self.workdir], check=True)
        self._previous_host = os.environ.get("MISTTY_SYMBOLS_LSP_HOST")
        os.environ["MISTTY_SYMBOLS_LSP_HOST"] = str(Path(self.workdir) / "no-such-host")
        self.addCleanup(self._restore_host)

    def _restore_host(self) -> None:
        if self._previous_host is None:
            os.environ.pop("MISTTY_SYMBOLS_LSP_HOST", None)
        else:
            os.environ["MISTTY_SYMBOLS_LSP_HOST"] = self._previous_host

    def test_definition_without_a_host_answers_before_any_indexing(self) -> None:
        module = self._server_module()
        line = GREETER.splitlines().index("        return helper(name)") + 1
        reply = module.call({
            "name": "symbols",
            "arguments": {
                "action": "definition",
                "name": "helper",
                "path": "pkg/greeter.py",
                "line": line,
                "workdir": self.workdir,
            },
        })
        structured = reply["structuredContent"]
        self.assertEqual(structured["status"], "unavailable")
        self.assertIn("The vibe-lsp host is not installed", structured["text"])
        self.assertTrue(reply["isError"])
        # Nothing was built: the refusal came before any indexing started.
        self.assertEqual(module._INDEXES._by_root, {})

    def test_the_background_full_build_is_reused(self) -> None:
        module = self._server_module()
        index, built = module._INDEXES.get(Path(self.workdir))
        self.assertTrue(built.wait(timeout=10))
        self.assertTrue(index.complete)
        self.assertEqual(len(index.find("helper", exact=True)), 2)

    def test_a_scoped_outline_answers_before_the_build_is_done(self) -> None:
        module = self._server_module()
        index, _built = module._INDEXES.get(Path(self.workdir))
        reply = module.call({
            "name": "symbols",
            "arguments": {
                "action": "outline",
                "path": "pkg/greeter.py",
                "workdir": self.workdir,
            },
        })
        structured = reply["structuredContent"]
        self.assertEqual(structured["status"], "ok")
        self.assertIn("Greeter.greet", structured["text"])
        # The scoped answer indexed its file whether or not the background
        # build has settled; the row proves the answer needs neither.
        with index.lock:
            self.assertEqual(len(index.list_api(Path(self.greeter))), 1)


class Degradations(unittest.TestCase):
    def test_rust_grammar_missing_degrades_never_crashes(self) -> None:
        try:
            import tree_sitter_rust  # noqa: F401
        except ImportError:
            pass
        else:
            self.skipTest("the rust grammar is installed on this machine")
        with self.assertRaises(RustIndexUnavailable):
            rust_symbols("fn main() {}", "main.rs")

    def test_sandbox_profile_denies_network_secrets_and_root_writes(self) -> None:
        with tempfile.TemporaryDirectory() as home:
            root = Path(home) / "project"
            root.mkdir()
            previous = os.environ.get("VIBE_HOME")
            os.environ["VIBE_HOME"] = home
            try:
                profile = sandbox_spawn.code_nav_profile(root)
            finally:
                if previous is None:
                    os.environ.pop("VIBE_HOME", None)
                else:
                    os.environ["VIBE_HOME"] = previous
        self.assertIn("(deny default)", profile)
        self.assertIn("(deny network*)", profile)
        # Rule order is the property: the root write deny sits after every
        # secret deny, and the secret deny covers the Vibe home.
        root_deny = profile.index("(deny file-write*")
        secret_deny = profile.index("(deny file-read* file-write* (subpath")
        self.assertLess(secret_deny, root_deny)
        self.assertIn("(allow process-fork)", profile)

    def test_profile_dev_null_rule_is_rust_only(self) -> None:
        with tempfile.TemporaryDirectory() as home:
            root = Path(home) / "project"
            root.mkdir()
            previous = os.environ.get("VIBE_HOME")
            os.environ["VIBE_HOME"] = home
            try:
                plain = sandbox_spawn.code_nav_profile(root)
                dev_null = sandbox_spawn.code_nav_profile(root, dev_null=True)
            finally:
                if previous is None:
                    os.environ.pop("VIBE_HOME", None)
                else:
                    os.environ["VIBE_HOME"] = previous
        self.assertNotIn("/dev/null", plain)
        self.assertIn('(allow file-write-data (literal "/dev/null"))', dev_null)

    def test_store_root_and_vibe_home_follow_the_home(self) -> None:
        with tempfile.TemporaryDirectory() as home:
            previous = os.environ.get("VIBE_HOME")
            os.environ["VIBE_HOME"] = home
            try:
                self.assertEqual(
                    store_root.store_root("mistty-symbols"),
                    Path(home) / "mistty-hub" / "mistty-symbols",
                )
                self.assertEqual(store_root.vibe_home(), Path(home))
            finally:
                if previous is None:
                    os.environ.pop("VIBE_HOME", None)
                else:
                    os.environ["VIBE_HOME"] = previous


if __name__ == "__main__":
    unittest.main()
