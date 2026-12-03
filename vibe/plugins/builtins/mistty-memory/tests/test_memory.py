"""Rows for the memory store, recall hook and CLI. Stdlib only: python3 -m unittest discover tests"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Any, ClassVar
import unittest

PLUGIN = Path(__file__).resolve().parent.parent
HOOK = PLUGIN / "hooks" / "memory_recall.py"
CLI = PLUGIN / "bin" / "mistty-memory.py"
SHARED = PLUGIN.parents[2] / "shared" / "python"
sys.path.insert(0, str(PLUGIN / "lib"))

import memory_store as ms

# 33 distinct words: one word swapped lands at 32/34, three at 30/36.
LONG = (
    "run only the targeted tests for each change, never the whole suite, "
    "because a complete pass takes ten minutes on this machine and blocks "
    "every next step of the batch while nobody reads its output"
)


def record(
    subject: str, statement: str, *, type_: str = "rule", scope: str = "repo"
) -> dict:
    return ms.make_record(
        type_=type_, scope=scope, subject=subject, statement=statement
    )


class Isolated(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "home"
        self.repo = Path(self.tmp.name) / "repo"
        (self.repo / ".git").mkdir(parents=True)
        self.old_home = os.environ.get("VIBE_HOME")
        os.environ["VIBE_HOME"] = str(self.home)
        self.addCleanup(self.restore_home)

    def restore_home(self) -> None:
        if self.old_home is None:
            os.environ.pop("VIBE_HOME", None)
        else:
            os.environ["VIBE_HOME"] = self.old_home

    def store(self, scope: str = "repo") -> ms.Store:
        return ms.Store.for_scope(scope, self.repo)


class Ladder(unittest.TestCase):
    def test_normalize_folds_case_punctuation_and_whitespace(self) -> None:
        self.assertEqual(
            ms.normalize("Tables,  NOT lists!\n(Said twice.)"),
            "tables not lists said twice",
        )
        self.assertEqual(
            ms.fingerprint("Tables, not lists."), ms.fingerprint("tables NOT   lists")
        )
        self.assertNotEqual(
            ms.fingerprint("tables not lists"), ms.fingerprint("tables and lists")
        )

    def test_tier_one_same_key_is_a_resighting_whatever_the_statement(self) -> None:
        verdict, match = ms.decide(
            record("no-full-suite", "Something else entirely."),
            [record("no-full-suite", LONG)],
        )
        self.assertEqual(verdict, ms.RESIGHTING)
        self.assertEqual(match["subject"], "no-full-suite")

    def test_tier_two_same_words_under_another_key_or_scope_is_a_resighting(
        self,
    ) -> None:
        reworded = LONG.upper().replace(",", " ;") + "."
        candidate = record("full-suite", reworded, type_="preference", scope="global")
        self.assertEqual(
            ms.decide(candidate, [record("no-full-suite", LONG)])[0], ms.RESIGHTING
        )

    def test_tier_three_splits_resighting_contested_and_new_on_jaccard(self) -> None:
        live = [record("no-full-suite", LONG)]
        close = LONG.replace("this machine", "this laptop")
        near = LONG.replace("takes ten minutes", "needs twelve seconds")
        self.assertGreaterEqual(ms.jaccard(ms.words(close), ms.words(LONG)), 0.9)
        self.assertEqual(ms.decide(record("a", close), live)[0], ms.RESIGHTING)
        self.assertEqual(ms.decide(record("b", near), live)[0], ms.CONTESTED)
        self.assertEqual(
            ms.decide(record("c", "Push with four golden workers, not ten."), live),
            (ms.NEW, None),
        )

    def test_tier_three_skips_statements_with_too_few_words(self) -> None:
        live = [record("short", "Use tables always.")]
        self.assertEqual(
            ms.decide(record("short-too", "Use tables always!"), live)[0], ms.RESIGHTING
        )
        self.assertEqual(
            ms.decide(record("short-four", "Use tables always please."), live)[0],
            ms.NEW,
        )

    def test_tier_three_holds_a_negation_or_number_flip_however_close(self) -> None:
        live = [record("no-full-suite", LONG)]
        for statement in (
            LONG.replace("never the whole suite", "not the whole suite"),
            LONG.replace("ten minutes", "twelve minutes"),
            LONG.replace("ten minutes", "10 minutes"),
        ):
            self.assertEqual(
                ms.decide(record("flip", statement), live)[0], ms.CONTESTED, statement
            )
        self.assertTrue(ms.flips("run it always", "run it never"))
        self.assertFalse(ms.flips("run it on this machine", "run it on this laptop"))

    def test_a_current_record_outranks_a_contested_one_on_the_same_key(self) -> None:
        contested = {**record("rule", LONG), "status": ms.CONTESTED}
        current = record("rule", LONG + " Twice.")
        for live in ([contested, current], [current, contested]):
            self.assertIs(ms.decide(record("rule", "x"), live)[1], current)

    def test_a_bad_subject_or_type_is_refused(self) -> None:
        with self.assertRaises(ms.RecordError):
            record("Not A Slug", "x")
        with self.assertRaises(ms.RecordError):
            record("ok", "x", type_="opinion")


class StoreRows(Isolated):
    def test_admit_stores_new_bumps_resightings_and_holds_contested(self) -> None:
        store = self.store()
        self.assertEqual(store.admit(record("no-full-suite", LONG))[0], ms.NEW)
        self.assertEqual(
            store.admit(
                record("suite-again", LONG.replace("this machine", "this laptop"))
            )[0],
            ms.RESIGHTING,
        )
        self.assertEqual(
            store.admit(
                record("suite-flip", LONG.replace("ten minutes", "12 minutes"))
            )[0],
            ms.CONTESTED,
        )
        by_status = {r["status"]: r for r in store.records()}
        self.assertEqual(by_status[ms.CURRENT]["seen_count"], 2)
        self.assertEqual(
            by_status[ms.CONTESTED]["contested_with"],
            by_status[ms.CURRENT]["content_hash"],
        )
        self.assertEqual(len(store.path.read_text(encoding="utf-8").splitlines()), 3)

    def test_forget_closes_the_record_and_refuses_it_again(self) -> None:
        store = self.store()
        store.admit(
            record("tables", "Answer with tables, not lists, for several items.")
        )
        closed = store.forget("rule/repo/tables")
        self.assertEqual([r["status"] for r in closed], [ms.SUPERSEDED])
        self.assertEqual(store.live(), [])
        verdict, _ = store.admit(
            record("tables", "Answer with tables, not lists, for several items.")
        )
        self.assertEqual(verdict, ms.CLOSED)
        self.assertEqual(store.live(), [])

    def test_a_corrupt_line_is_skipped(self) -> None:
        store = self.store()
        store.admit(record("tables", "Answer with tables."))
        with store.path.open("a", encoding="utf-8") as handle:
            handle.write("{not json\n")
        self.assertEqual(len(store.current()), 1)

    def test_a_linked_worktree_shares_the_main_checkout_store(self) -> None:
        worktree = Path(self.tmp.name) / "wt"
        gitdir = self.repo / ".git" / "worktrees" / "wt"
        gitdir.mkdir(parents=True)
        worktree.mkdir()
        (worktree / ".git").write_text(f"gitdir: {gitdir}\n", encoding="utf-8")
        self.assertEqual(ms.repo_hash(worktree), ms.repo_hash(self.repo))
        self.assertEqual(ms.repo_hash(self.repo / "src"), ms.repo_hash(self.repo))


class Recall(unittest.TestCase):
    RECORDS: ClassVar[list[dict[str, Any]]] = [
        record("no-full-suite", "Run only the targeted tests, never the full suite."),
        record("tables", "Answer with tables, not bullet lists."),
        record("commit-format", "Commit subjects are one line in the imperative."),
    ]

    def test_the_record_sharing_the_prompt_words_ranks_first(self) -> None:
        ranked = ms.rank("Can you run the tests for the parser?", self.RECORDS)
        self.assertEqual(ranked[0][1]["subject"], "no-full-suite")

    def test_a_prompt_sharing_no_content_word_recalls_nothing(self) -> None:
        self.assertEqual(ms.rank("What is the weather like?", self.RECORDS), [])
        self.assertEqual(ms.recall_text("Hello there", self.RECORDS, set()), (None, []))

    def test_a_rare_term_outranks_a_common_one(self) -> None:
        records = [
            record("a", "Write the commit and the tests."),
            record("b", "Write the docs."),
            record("c", "Write the changelog for each release."),
        ]
        ranked = ms.rank("write the changelog", records)
        self.assertEqual(ranked[0][1]["subject"], "c")

    def test_recall_skips_records_already_sent_and_keeps_the_cap(self) -> None:
        sent = {self.RECORDS[0]["content_hash"]}
        text, hashes = ms.recall_text("tests and tables", self.RECORDS, sent)
        self.assertNotIn(self.RECORDS[0]["content_hash"], hashes)
        self.assertIn("bullet lists", text or "")
        many = [record(f"r-{i}", f"Rule number {i} about deploys.") for i in range(20)]
        self.assertEqual(len(ms.recall_text("deploys", many, set())[1]), ms.RECALL_CAP)

    def test_how_to_apply_rides_under_the_statement(self) -> None:
        rec = ms.make_record(
            type_="rule",
            scope="repo",
            subject="s",
            statement="Run the linter.",
            how_to_apply="Pass the changed paths.",
        )
        self.assertEqual(
            ms.entry(rec), "- Run the linter.\n  How to apply: Pass the changed paths."
        )


class EndToEnd(Isolated):
    def env(self) -> dict[str, str]:
        return {**os.environ, "VIBE_HOME": str(self.home), "PYTHONPATH": str(SHARED)}

    def cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(CLI), "--cwd", str(self.repo), *args],
            capture_output=True,
            text=True,
            env=self.env(),
        )

    def hook(self, prompt: str, **extra: object) -> str:
        event = {
            "hook_event_name": "pre_agent",
            "session_id": "s1",
            "cwd": str(self.repo),
            "prompt": prompt,
            **extra,
        }
        result = subprocess.run(
            [sys.executable, str(HOOK)],
            input=json.dumps(event),
            capture_output=True,
            text=True,
            env=self.env(),
            check=True,
        )
        return result.stdout

    def test_a_record_added_by_the_cli_comes_back_once_per_session(self) -> None:
        added = self.cli(
            "add",
            "--type",
            "rule",
            "--subject",
            "release-notes",
            "--statement",
            "Every release note names the migration step.",
            "--how",
            "Add a Migration line.",
        )
        self.assertIn("stored: rule/repo/release-notes", added.stdout)
        reply = json.loads(self.hook("Draft the release note for 2.1"))
        context = reply["hook_specific_output"]["additional_context"]
        self.assertIn("names the migration step", context)
        self.assertIn("How to apply: Add a Migration line.", context)
        self.assertEqual(self.hook("Draft the release note again"), "")
        self.assertNotEqual(self.hook("Draft the release note", session_id="s2"), "")

    def test_session_files_older_than_30_days_go_on_the_next_write(self) -> None:
        self.cli(
            "add",
            "--type",
            "rule",
            "--subject",
            "release-notes",
            "--statement",
            "Every release note names the migration step.",
        )
        folder = self.home / "mistty-hub" / "memory" / "sessions"
        folder.mkdir(parents=True)
        old, recent = folder / "old.json", folder / "recent.json"
        for path in (old, recent):
            path.write_text("[]")
        os.utime(old, (0, 0))
        self.assertNotEqual(self.hook("Draft the release note"), "")
        self.assertEqual(
            sorted(p.name for p in folder.glob("*.json")), ["recent.json", "s1.json"]
        )

    def test_cli_resighting_contested_forget_and_refusal(self) -> None:
        self.cli(
            "add", "--type", "rule", "--subject", "no-full-suite", "--statement", LONG
        )
        self.assertIn(
            "seen again",
            self.cli(
                "add",
                "--type",
                "rule",
                "--subject",
                "no-full-suite",
                "--statement",
                LONG,
            ).stdout,
        )
        self.assertIn(
            "contested",
            self.cli(
                "add",
                "--type",
                "rule",
                "--subject",
                "flip",
                "--statement",
                LONG.replace("ten", "twelve"),
            ).stdout,
        )
        self.assertIn(
            "forgotten: rule/repo/no-full-suite",
            self.cli("forget", "rule/repo/no-full-suite").stdout,
        )
        again = self.cli(
            "add", "--type", "rule", "--subject", "no-full-suite", "--statement", LONG
        )
        self.assertEqual(again.returncode, 1)
        self.assertIn("refused", again.stdout)
        listing = self.cli("list").stdout
        self.assertNotIn("no-full-suite", listing)
        self.assertIn("rule/repo/flip", listing)

    def test_a_global_record_reaches_another_repo(self) -> None:
        self.cli(
            "add",
            "--scope",
            "global",
            "--type",
            "preference",
            "--subject",
            "tables",
            "--statement",
            "Answer with tables, not bullet lists.",
        )
        other = Path(self.tmp.name) / "other"
        (other / ".git").mkdir(parents=True)
        self.assertIn("bullet lists", self.hook("Compare these tables", cwd=str(other)))

    def test_a_child_session_and_bad_input_get_nothing(self) -> None:
        self.cli(
            "add",
            "--type",
            "rule",
            "--subject",
            "tables",
            "--statement",
            "Answer with tables.",
        )
        self.assertEqual(self.hook("tables please", parent_session_id="p1"), "")
        result = subprocess.run(
            [sys.executable, str(HOOK)],
            input="not json",
            capture_output=True,
            text=True,
            env=self.env(),
        )
        self.assertEqual((result.returncode, result.stdout), (0, ""))


INDEX = "\n".join([
    "# Made-up index",
    "",
    "- [Tables over lists](tables.md) \u2014 answer several items as a table",
    "- [Short commits](commits.md) - one line, imperative",
    "- Run the linter on changed paths only.",
    "  - an indented line is not a record",
    "```",
    "- a fenced line is not a record",
    "```",
    "- [Tables over lists](tables.md) \u2014 answer several items as a table",
])


class Import(Isolated):
    def test_index_lines_reads_links_hooks_and_plain_lines(self) -> None:
        self.assertEqual(
            ms.index_lines(INDEX),
            [
                "Tables over lists: answer several items as a table",
                "Short commits: one line, imperative",
                "Run the linter on changed paths only.",
                "Tables over lists: answer several items as a table",
            ],
        )

    def test_subject_is_a_slug_with_the_statement_fingerprint(self) -> None:
        subject = ms.subject_for("Tables over lists: answer several items as a table")
        self.assertTrue(subject.startswith("tables-over-lists-"))
        self.assertNotEqual(subject, ms.subject_for("Tables over lists: never"))
        ms.make_record(type_="rule", scope="repo", subject=subject, statement="s")

    def write_index(self) -> Path:
        path = Path(self.tmp.name) / "index.md"
        path.write_text(INDEX, encoding="utf-8")
        return path

    def run_cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(CLI), "--cwd", str(self.repo), *args],
            capture_output=True,
            text=True,
            env={**os.environ, "VIBE_HOME": str(self.home)},
        )

    def test_import_is_a_dry_run_until_apply(self) -> None:
        index = self.write_index()
        dry = self.run_cli("import", str(index))
        self.assertIn("dry run, nothing written: 3 new, 1 resighting", dry.stdout)
        self.assertEqual(self.store().records(), [])
        applied = self.run_cli("import", str(index), "--apply")
        self.assertIn("imported: 3 new, 1 resighting", applied.stdout)
        tables = [
            r for r in self.store().current() if r["subject"].startswith("tables")
        ]
        self.assertEqual([r["seen_count"] for r in tables], [2])
        self.assertEqual(
            {r["source"]["origin"] for r in self.store().current()}, {"import"}
        )

    def test_a_second_import_only_resights_and_a_forgotten_line_is_refused(
        self,
    ) -> None:
        index = self.write_index()
        self.run_cli("import", str(index), "--apply")
        linter = next(
            r
            for r in self.store().current()
            if r["subject"].startswith("run-the-linter")
        )
        self.run_cli("forget", linter["key"])
        again = self.run_cli("import", str(index))
        self.assertIn("1 closed", again.stdout)
        self.assertIn("3 resighting", again.stdout)


if __name__ == "__main__":
    unittest.main()
