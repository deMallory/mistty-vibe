"""Corpus, retrieval, injection, judge and hook rows. Stdlib only: python3 -m unittest discover tests"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PLUGIN = Path(__file__).resolve().parent.parent
PROMPT_HOOK = PLUGIN / "hooks" / "rules_prompt.py"
FILE_HOOK = PLUGIN / "hooks" / "rules_file.py"
sys.path.insert(0, str(PLUGIN / "lib"))

import corpus as corpus_mod
import injection
import judge
import retrieval


def hook_event(**overrides: object) -> dict[str, object]:
    event: dict[str, object] = {"session_id": "s1", "cwd": str(PLUGIN)}
    event.update(overrides)
    return event


class Corpus(unittest.TestCase):
    def test_the_shipped_corpus_loads_domain_and_methodology_rules(self) -> None:
        rules = corpus_mod.load_corpus()
        ids = {rule.rule_id for rule in rules}
        self.assertGreater(len(rules), 100)
        self.assertIn("ARCH-ASYNC-001", ids)  # a domain rules.md rule
        self.assertIn("ANT-PROC-TDD-001", ids)  # a methodology node

    def test_no_shipped_file_references_the_left_out_nodes(self) -> None:
        left_out = (
            "ELENCHUS",
            "ANIM-DEFAULTS",
            "ANIM-FUNCTIONVALS",
            "ANIM-STAGGER",
            "ANIM-DELAYCHAINING",
            "ANIM-IMMEDIATERENDER",
            "ANIM-LAYOUT",
            "ANT-EDIT-ADHOC",
            "ANT-EDIT-DIAMETER",
            "ANT-EDIT-PHANTOM",
            "ANT-EDIT-RESIDUAL",
            "ANT-EDIT-SYMMETRY",
            "ENF-ROUTE-001",
        )
        for path in (PLUGIN / "corpus").rglob("*"):
            if path.is_file():
                text = path.read_text(encoding="utf-8")
                for marker in left_out:
                    self.assertNotIn(marker, text, f"{path.name} references {marker}")

    def test_abstractions_attach_to_their_rules(self) -> None:
        rules = corpus_mod.load_corpus()
        attached = [rule for rule in rules if rule.abstraction_ids]
        self.assertTrue(attached)


class Retrieval(unittest.TestCase):
    def test_a_prompt_about_a_topic_retrieves_its_rules(self) -> None:
        rules = retrieval.retrieve("calling an async function without awaiting the promise")
        self.assertTrue(rules)
        self.assertIn("ARCH-ASYNC-001", {rule.rule_id for rule in rules})

    def test_a_file_path_selects_that_files_rules(self) -> None:
        block = retrieval.file_rule_context("src/ui/footer_gauge.rs")
        self.assertIsNotNone(block)
        self.assertIn("Rules from the Mistty corpus that match this file.", block)

    def test_gibberish_stays_under_the_floor(self) -> None:
        self.assertEqual(retrieval.retrieve("zzzqqq xxxyyy"), [])

    def test_the_prompt_block_renders_with_the_header(self) -> None:
        block = retrieval.prompt_rule_context("write a SQL migration for the users table")
        self.assertIsNotNone(block)
        self.assertIn(retrieval.PROMPT_HEADER, block)

    def test_always_on_rules_apply_at_the_prompt(self) -> None:
        rules = corpus_mod.load_corpus()
        selected = retrieval.select_always_on(
            [r for r in rules if r.mandatory or r.applicability_scope], at="prompt"
        )
        self.assertTrue(selected)

    def test_the_floor_uses_match_strength_not_rank(self) -> None:
        # the rule grazes the prompt (weak BM25 match) and lands below the floor
        prompt = (
            "Add a password reset endpoint and list endpoints for the reset tokens."
        )
        self.assertNotIn(
            "PERF-QUERY-004", {rule.rule_id for rule in retrieval.retrieve(prompt)}
        )
        # a step that is about the rule still reaches the model
        about_it = "paginate the list endpoints with a bounded page size"
        self.assertIn(
            "PERF-QUERY-004", {rule.rule_id for rule in retrieval.retrieve(about_it)}
        )

    def test_the_block_keeps_the_best_three_matches(self) -> None:
        prompt = (
            "Implement password reset: generate a reset token, email the reset "
            "link, expire old tokens and hash passwords with bcrypt."
        )
        block = retrieval.prompt_rule_context(prompt)
        self.assertIsNotNone(block)
        lines = [line for line in block.splitlines() if line.startswith("- ")]
        self.assertGreaterEqual(len(lines), retrieval.MIN_RENDER_RULES)
        self.assertIn("SEC-AUTH-RESET-001", block)

    def test_the_file_query_ignores_parents_above_the_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            baited = root / "u" / ".claude" / "breaker"
            baited.mkdir(parents=True)
            source = baited / "routes.py"
            source.write_text(
                "from fastapi import FastAPI\n\n"
                "@app.post('/query')\ndef run_query(sql: str):\n"
                "    return db.execute(sql)\n",
                encoding="utf-8",
            )
            block = retrieval.file_rule_context(str(source), root=str(baited))
            self.assertIsNotNone(block)
            self.assertNotIn("ERR-CIRCUIT-001", block)  # the extension never queried
            self.assertNotIn("ENF-PROC-PRIORITY-001", block)  # nor a parent directory
            self.assertEqual(retrieval._relative_name(str(source), None), "routes")

    def test_the_always_on_block_drops_the_editorial_rules(self) -> None:
        block = retrieval.always_on_rule_context()
        self.assertIsNotNone(block)
        for rule_id in (
            "EDIT-ARCH-IDENTIFY-001",
            "EDIT-GRID-LINE-001",
            "EDIT-GRID-MARGIN-002",
            "EDIT-VIZ-LIE-001",
        ):
            self.assertNotIn(rule_id, block)

    def test_a_fastapi_file_gets_no_magento_rule(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "routes.py"
            source.write_text(
                "from fastapi import FastAPI\n\n"
                "@app.post('/query')\ndef run_query(sql: str):\n"
                "    return db.execute(sql)\n",
                encoding="utf-8",
            )
            block = retrieval.file_rule_context(str(source), root=str(root))
            self.assertIsNotNone(block)
            ids = {
                line.split(" (")[0][2:]
                for line in block.splitlines()
                if line.startswith("- ")
            }
            self.assertEqual(
                [rule_id for rule_id in ids if rule_id.startswith("FW-M2-")], []
            )

    def test_a_code_prompt_gets_no_editorial_rule(self) -> None:
        prompt = "paginate the list endpoints with a bounded page size"
        ids = {rule.rule_id for rule in retrieval.retrieve(prompt)}
        self.assertEqual(
            [rule_id for rule_id in ids if rule_id.startswith("EDIT-")], []
        )
        # the guard keys on the query naming the context, not on the rule text
        design = "Set the proportions of this print spread as a named ratio"
        self.assertIn(
            "EDIT-GRID-PROPORTION-001",
            {rule.rule_id for rule in retrieval.retrieve(design)},
        )
        magento = (
            "In Magento 2, write an around plugin that reads quote totals "
            "after collect_totals has run"
        )
        self.assertIn(
            "FW-M2-003", {rule.rule_id for rule in retrieval.retrieve(magento)}
        )


class Injection(unittest.TestCase):
    def test_file_rule_path_reads_the_tool_input(self) -> None:
        self.assertEqual(
            injection.file_rule_path("write_file", {"file_path": "a.py"}), "a.py"
        )
        self.assertEqual(
            injection.file_rule_path("edit", {"path": "b.py"}), "b.py"
        )
        self.assertIsNone(injection.file_rule_path("bash", {"command": "ls"}))
        self.assertIsNone(injection.file_rule_path("edit", {"old_string": "x"}))

    def test_the_state_dedupes_paths_and_spends_always_on_once(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = injection.session_state_path(Path(tmp), "s1")
            state = injection.RuleInjectionState(path)
            self.assertTrue(state.path_pending("a.py"))
            state.mark_path("a.py")
            state.always_on_spent = True
            state.save()
            reloaded = injection.RuleInjectionState(path)
            self.assertFalse(reloaded.path_pending("a.py"))
            self.assertTrue(reloaded.always_on_spent)


class Judge(unittest.TestCase):
    def test_the_shipped_marks_validate(self) -> None:
        marks = judge.judge_rules()
        self.assertTrue(marks)
        for mark in marks:
            self.assertIn(mark.enforcement, judge.ENFORCEMENTS)
            self.assertTrue(mark.policy)
            if mark.enforcement == judge.PRE_TOOL:
                self.assertTrue(mark.pretool_trigger)

    def test_an_unknown_enforcement_is_skipped(self) -> None:
        rule = corpus_mod.CorpusRule(
            rule_id="X-1",
            domain="d",
            severity="high",
            scope="task",
            trigger="t",
            statement="s",
            judge_enforcement="sometimes",
            judge_policy="check it",
        )
        self.assertEqual(judge.judge_rules_from([rule]), [])


class Hooks(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.env = dict(os.environ, VIBE_HOME=str(Path(self.tmp.name) / "home"))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_hook(self, script: Path, event: dict[str, object]) -> str:
        result = subprocess.run(
            [sys.executable, str(script)],
            input=json.dumps(event),
            capture_output=True,
            text=True,
            env=self.env,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def context(self, script: Path, event: dict[str, object]) -> str:
        output = self.run_hook(script, event)
        if not output:
            return ""
        payload = json.loads(output)
        return payload.get("hook_specific_output", {}).get("additional_context", "")

    def corpus_record(self, session_id: str) -> Path:
        store = Path(self.env["VIBE_HOME"]) / "mistty-hub" / "rules"
        return injection.corpus_record_path(store, session_id)

    def test_a_prompt_records_the_corpus_this_session_loaded(self) -> None:
        event = hook_event(hook_event_name="pre_agent", prompt="hello")
        self.run_hook(PROMPT_HOOK, event)

        self.assertEqual(
            self.corpus_record("s1").read_text(encoding="utf-8"), str(PLUGIN / "corpus")
        )

    def test_a_kept_record_is_touched_so_pruning_spares_it(self) -> None:
        event = hook_event(hook_event_name="pre_agent", prompt="hello")
        self.run_hook(PROMPT_HOOK, event)
        record = self.corpus_record("s1")
        os.utime(record, (1, 1))

        self.run_hook(PROMPT_HOOK, event)

        self.assertGreater(record.stat().st_mtime, 1)

    def test_a_subagent_tool_call_records_its_corpus_too(self) -> None:
        self.run_hook(
            FILE_HOOK,
            hook_event(
                hook_event_name="post_tool",
                session_id="sub-1",
                parent_session_id="s1",
                tool_name="file_system.read_file",
                tool_input={"path": "README.md"},
            ),
        )

        self.assertEqual(
            self.corpus_record("sub-1").read_text(encoding="utf-8"),
            str(PLUGIN / "corpus"),
        )

    def test_a_topic_prompt_gets_matching_rules_as_context(self) -> None:
        text = self.context(
            PROMPT_HOOK,
            hook_event(
                hook_event_name="pre_agent",
                prompt="Refactor the async handler: it drops the promise and never awaits the call",
            ),
        )
        self.assertIn("ARCH-ASYNC-001", text)
        self.assertIn(retrieval.ALWAYS_ON_HEADER, text)

    def test_the_always_on_block_rides_once_per_session(self) -> None:
        first = self.context(
            PROMPT_HOOK,
            hook_event(
                hook_event_name="pre_agent", prompt="Add a test for the retry loop"
            ),
        )
        second = self.context(
            PROMPT_HOOK,
            hook_event(
                hook_event_name="pre_agent", prompt="Add a test for the retry loop"
            ),
        )
        self.assertIn(retrieval.ALWAYS_ON_HEADER, first)
        self.assertNotIn(retrieval.ALWAYS_ON_HEADER, second)

    def test_a_subagent_gets_nothing(self) -> None:
        self.assertEqual(
            self.context(
                PROMPT_HOOK,
                hook_event(
                    hook_event_name="pre_agent",
                    prompt="Add a test",
                    parent_session_id="p1",
                ),
            ),
            "",
        )

    def test_editing_a_file_adds_that_files_rules_once(self) -> None:
        event = hook_event(
            hook_event_name="post_tool",
            tool_name="file_system.write_file",
            tool_input={"path": "src/ui/banner/mod.rs"},
        )
        first = self.context(FILE_HOOK, event)
        second = self.context(FILE_HOOK, event)
        self.assertTrue(first)
        self.assertEqual(second, "")

    def test_a_non_file_tool_adds_nothing(self) -> None:
        self.assertEqual(
            self.context(
                FILE_HOOK,
                hook_event(
                    hook_event_name="post_tool",
                    tool_name="bash",
                    tool_input={"command": "ls"},
                ),
            ),
            "",
        )

    def test_broken_input_exits_clean(self) -> None:
        result = subprocess.run(
            [sys.executable, str(PROMPT_HOOK)],
            input="not json",
            capture_output=True,
            text=True,
            env=self.env,
        )
        self.assertEqual((result.returncode, result.stdout), (0, ""))


if __name__ == "__main__":
    unittest.main()
