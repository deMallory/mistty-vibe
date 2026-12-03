"""Rows for the workflow catalog: scopes, save, start by name, server tools.

The catalog rows cover the three scopes (a project script shadows the
same-name builtin), saving a script that then resolves by name, and the
deep-research builtin validating. The server rows speak JSON-RPC over real
stdio, as Vibe would, with VIBE_HOME pointed at a scratch home so the user
scope never touches the real hub.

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
BUILTIN = PLUGIN / "builtins" / "deep-research.star"
sys.path.insert(0, str(PLUGIN / "lib"))
sys.path.insert(0, str(PLUGIN / "_shared"))

from catalog import (  # noqa: E402
    WorkflowCatalogError,
    list_workflows,
    resolve_workflow_script,
    save_workflow_script,
)
import script  # noqa: E402

DEPLOY_NOTES = """
meta = {
    "name": "deploy-notes",
    "description": "Collect the deploy notes.",
    "phases": [
        {"title": "Collect", "detail": "Read the journal."},
    ],
    "when_to_use": "Use after a deploy.",
}

def collect():
    pass

collect()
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


def call(replies: list[dict], index: int) -> dict:
    return replies[index]["result"]


class Catalog(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.project = self.root / "project"
        (self.project / ".git").mkdir(parents=True)
        self.user = self.root / "user"
        self.user.mkdir()
        (self.user / "deploy-notes.star").write_text(DEPLOY_NOTES, encoding="utf-8")

    def test_list_shows_all_three_scopes_and_project_shadows_builtin(self) -> None:
        catalog = list_workflows(cwd=self.project, user_dir=self.user)
        by_name = {source.name: source for source in catalog.sources}
        self.assertEqual(by_name["deep-research"].scope, "builtin")
        self.assertEqual(by_name["deploy-notes"].scope, "user")

        project_dir = self.project / ".vibe" / "workflows"
        project_dir.mkdir(parents=True)
        (project_dir / "deep-research.star").write_text(
            (BUILTIN).read_text(encoding="utf-8"), encoding="utf-8"
        )
        catalog = list_workflows(cwd=self.project, user_dir=self.user)
        deep_research = [s for s in catalog.sources if s.name == "deep-research"]
        self.assertEqual(len(deep_research), 1)
        self.assertEqual(deep_research[0].scope, "project")
        self.assertEqual(deep_research[0].path.parent.resolve(), project_dir.resolve())
        self.assertEqual(catalog.errors, [])

    def test_saved_script_resolves_by_name(self) -> None:
        target = save_workflow_script(
            script=DEPLOY_NOTES, scope="project", cwd=self.project
        )
        self.assertEqual(target.name, "deploy-notes.star")
        self.assertTrue(target.is_file())
        self.assertEqual(
            resolve_workflow_script(
                name="deploy-notes", cwd=self.project, user_dir=self.user
            ),
            DEPLOY_NOTES,
        )
        with self.assertRaises(WorkflowCatalogError):
            save_workflow_script(script=DEPLOY_NOTES, scope="project", cwd=self.project)
        target = save_workflow_script(
            script=DEPLOY_NOTES, scope="project", cwd=self.project, overwrite=True
        )
        self.assertTrue(target.is_file())

    def test_deep_research_builtin_validates(self) -> None:
        text = BUILTIN.read_text(encoding="utf-8")
        spec = script.parse_workflow(text)
        self.assertEqual(spec.name, "deep-research")
        self.assertTrue(spec.phases)
        self.assertEqual(
            resolve_workflow_script(
                name="deep-research", cwd=self.project, user_dir=self.user
            ),
            text,
        )


class ServerCatalog(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.project = self.root / "project"
        (self.project / ".git").mkdir(parents=True)
        self.env = {"VIBE_HOME": str(self.root / "home")}

    def test_list_and_save_over_stdio(self) -> None:
        replies = ask(
            {"method": "initialize", "id": 1},
            {
                "method": "tools/call",
                "id": 2,
                "params": {
                    "name": "workflows_list",
                    "arguments": {"workdir": str(self.project)},
                },
            },
            {
                "method": "tools/call",
                "id": 3,
                "params": {
                    "name": "workflows_save",
                    "arguments": {
                        "source": DEPLOY_NOTES,
                        "scope": "project",
                        "workdir": str(self.project),
                    },
                },
            },
            {
                "method": "tools/call",
                "id": 4,
                "params": {
                    "name": "workflows_save",
                    "arguments": {
                        "source": DEPLOY_NOTES,
                        "scope": "project",
                        "workdir": str(self.project),
                    },
                },
            },
            {
                "method": "tools/call",
                "id": 5,
                "params": {
                    "name": "workflows_list",
                    "arguments": {"workdir": str(self.project)},
                },
            },
            env=self.env,
        )
        listed = call(replies, 1)["structuredContent"]["workflows"]
        self.assertEqual(
            [entry["name"] for entry in listed if entry["scope"] == "builtin"],
            ["deep-research"],
        )
        saved = call(replies, 2)["structuredContent"]
        self.assertTrue(saved["saved"])
        self.assertEqual(saved["name"], "deploy-notes")
        self.assertTrue(Path(saved["path"]).is_file())
        refused = call(replies, 3)
        self.assertTrue(refused["isError"])
        self.assertIn("already exists", refused["structuredContent"]["error"])
        listed = call(replies, 4)["structuredContent"]["workflows"]
        by_name = {entry["name"]: entry for entry in listed}
        self.assertEqual(by_name["deploy-notes"]["scope"], "project")
        self.assertEqual(by_name["deep-research"]["scope"], "builtin")

    def test_start_by_unknown_name_is_a_structured_error(self) -> None:
        replies = ask(
            {"method": "initialize", "id": 1},
            {
                "method": "tools/call",
                "id": 2,
                "params": {
                    "name": "workflows_start",
                    "arguments": {
                        "name": "no-such-workflow",
                        "workdir": str(self.project),
                    },
                },
            },
            env=self.env,
        )
        result = call(replies, 1)
        self.assertTrue(result["isError"])
        self.assertEqual(
            result["structuredContent"]["error"], "unknown workflow: no-such-workflow"
        )


if __name__ == "__main__":
    unittest.main()
