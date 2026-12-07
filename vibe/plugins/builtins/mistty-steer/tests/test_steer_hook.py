"""Rows for hooks/steer.py and bin/mistty-steer. Stdlib only.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-steer/tests
"""

from __future__ import annotations

from collections.abc import Callable
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from typing import Any
import unittest

PLUGIN = Path(__file__).resolve().parent.parent
HOOK = PLUGIN / "hooks" / "steer.py"
BIN = PLUGIN / "bin" / "mistty-steer"
SHARED = PLUGIN / "_shared"
FIXTURES = Path(__file__).resolve().parent / "fixtures"

NOW = 1_000_000_000_000
MINUTE = 60 * 1000
LEAD = "lead-1"
GOV = "gov-1"
TURN = "turn-a"


class HookCase(unittest.TestCase):
    """One Vibe home per test, with a pin on the clock the hook reads."""

    def setUp(self) -> None:
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.home = Path(self.dir.name)
        self.store = self.home / "mistty-hub" / "mistty-steer"

    def run_hook(
        self, event: dict[str, Any], now_ms: int = NOW
    ) -> subprocess.CompletedProcess[str]:
        env = {
            key: value
            for key, value in os.environ.items()
            if key not in {"PLUGIN_DATA", "VIBE_HOME", "MISTTY_STEER_NOW_MS"}
        }
        env["VIBE_HOME"] = str(self.home)
        env["PYTHONPATH"] = str(SHARED)
        env["MISTTY_STEER_NOW_MS"] = str(now_ms)
        return subprocess.run(
            [sys.executable, str(HOOK)],
            input=json.dumps(event),
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )

    def run_bin(self, *argv: str) -> subprocess.CompletedProcess[str]:
        env = {
            key: value
            for key, value in os.environ.items()
            if key not in {"PLUGIN_DATA", "VIBE_HOME"}
        }
        env["VIBE_HOME"] = str(self.home)
        return subprocess.run(
            [sys.executable, str(BIN), *argv],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )

    def write_grant(self, session_id: str, now_ms: int = NOW) -> None:
        self.store.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema": 1,
            "grants": {
                session_id: {
                    "grant_id": "g" * 16,
                    "granted_ms": now_ms - MINUTE,
                    "expires_ms": now_ms + 8 * 60 * MINUTE,
                }
            },
        }
        (self.store / "grants.json").write_text(json.dumps(payload), encoding="utf-8")

    def write_step(
        self, session_id: str, step: int, turn_id: str, now_ms: int = NOW
    ) -> None:
        folder = self.store / "steps"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{session_id}.json").write_text(
            json.dumps({
                "schema": 1,
                "turn_id": turn_id,
                "step": step,
                "updated_ms": now_ms,
            }),
            encoding="utf-8",
        )

    def seed_join(self, at_ms: int, holder: str = GOV) -> None:
        self.seed_steer(at_ms, "joined", holder)

    def seed_steer(self, at_ms: int, outcome: str, holder: str = GOV) -> None:
        line = {
            "ts": stamp(at_ms),
            "kind": "steer",
            "holder_session_id": holder,
            "target_session_id": LEAD,
            "grant_id": "g" * 16,
            "granted": True,
            "step": 2,
            "outcome": outcome,
            "turn_id": TURN,
        }
        self.store.mkdir(parents=True, exist_ok=True)
        with (self.store / "steers.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(line) + "\n")

    def appended(self) -> list[dict[str, Any]]:
        path = self.store / "steers.jsonl"
        if not path.exists():
            return []
        return [
            json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
        ]

    def pre_event(self, **overrides: Any) -> dict[str, Any]:
        event: dict[str, Any] = {
            "hook_event_name": "pre_tool",
            "session_id": GOV,
            "cwd": str(self.home),
            "transcript_path": str(self.home),
            "tool_name": "vibe.send_to_session",
            "tool_input": {"session_id": LEAD, "message": "hold", "delivery": "queue"},
        }
        event.update(overrides)
        return event

    def post_event(
        self,
        status: str = "success",
        tool_output: dict[str, Any] | None = None,
        **overrides: Any,
    ) -> dict[str, Any]:
        event = self.pre_event(**overrides)
        event["hook_event_name"] = "post_tool"
        event["tool_status"] = status
        event["tool_call_id"] = "call-1"
        if tool_output is not None:
            event["tool_output"] = tool_output
        return event


class SteerHook(HookCase):
    def test_a_steer_with_no_grant_is_refused_and_recorded(self) -> None:
        done = self.run_hook(self.pre_event())
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.count("deny"), 1)
        self.assertIn("mistty-steer grant", done.stdout)
        lines = self.appended()
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["outcome"], "recorded_only")
        self.assertFalse(lines[0]["granted"])
        self.assertIsNone(lines[0]["grant_id"])
        self.assertEqual(lines[0]["holder_session_id"], GOV)
        self.assertEqual(lines[0]["target_session_id"], LEAD)

    def test_a_granted_steer_passes_and_lands(self) -> None:
        self.write_grant(LEAD)
        self.write_step(LEAD, 2, TURN)
        before = self.run_hook(self.pre_event())
        self.assertEqual(before.returncode, 0, before.stderr)
        self.assertEqual(before.stdout, "")
        self.assertEqual(self.appended(), [])
        after = self.run_hook(self.post_event(tool_output={"queued": False}))
        self.assertEqual(after.returncode, 0, after.stderr)
        lines = self.appended()
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["outcome"], "joined")
        self.assertTrue(lines[0]["granted"])
        self.assertEqual(lines[0]["grant_id"], "g" * 16)
        self.assertEqual(lines[0]["step"], 2)

    def test_a_word_the_app_server_queued_is_not_recorded_as_a_join(self) -> None:
        self.write_grant(LEAD)
        self.write_step(LEAD, 2, TURN)
        done = self.run_hook(self.post_event(tool_output={"queued": True}))
        self.assertEqual(done.returncode, 0, done.stderr)
        lines = self.appended()
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["outcome"], "queued_only")
        self.assertTrue(lines[0]["granted"])
        self.assertEqual(lines[0]["step"], 2)

    def test_a_queued_word_leaves_the_caps_unspent(self) -> None:
        self.write_grant(LEAD)
        self.seed_steer(NOW - MINUTE, "queued_only")
        done = self.run_hook(self.pre_event())
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout, "")
        self.assertEqual(len(self.appended()), 1)

    def test_a_cap_refuses_a_second_steer_within_five_minutes(self) -> None:
        self.write_grant(LEAD)
        self.seed_join(NOW - MINUTE)
        done = self.run_hook(self.pre_event())
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.count("deny"), 1)
        lines = self.appended()
        self.assertEqual(lines[-1]["outcome"], "rate_limited")
        self.assertTrue(lines[-1]["granted"])

    def test_nine_steers_in_the_hour_hit_the_hourly_cap(self) -> None:
        self.write_grant(LEAD)
        for offset in range(1, 9):
            self.seed_join(NOW - offset * 6 * MINUTE)
        done = self.run_hook(self.pre_event())
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.appended()[-1]["outcome"], "rate_limited")

    def test_a_refusal_by_the_app_server_is_not_written_here(self) -> None:
        self.write_grant(LEAD)
        done = self.run_hook(self.post_event(status="failure"))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout, "")
        self.assertEqual(self.appended(), [])

    def test_a_send_that_starts_a_turn_is_not_a_steer(self) -> None:
        event = self.pre_event()
        event["tool_input"] = {
            "session_id": LEAD,
            "message": "run",
            "delivery": "start_turn",
        }
        done = self.run_hook(event)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout, "")
        self.assertEqual(self.appended(), [])

    def test_another_tool_passes_untouched(self) -> None:
        event = self.pre_event()
        event["tool_name"] = "file_system.bash"
        event["tool_input"] = {"command": "ls"}
        done = self.run_hook(event)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout, "")
        self.assertEqual(self.appended(), [])

    def test_a_subagent_is_left_alone(self) -> None:
        done = self.run_hook(self.pre_event(parent_session_id=GOV))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout, "")
        self.assertEqual(self.appended(), [])

    def test_a_steer_that_names_no_target_is_refused(self) -> None:
        event = self.pre_event()
        event["tool_input"] = {"message": "hold", "delivery": "queue"}
        done = self.run_hook(event)
        self.assertEqual(done.stdout.count("deny"), 1)
        self.assertIn("session_id", done.stdout)
        self.assertEqual(self.appended()[-1]["outcome"], "recorded_only")
        self.assertIsNone(self.appended()[-1]["target_session_id"])

    def test_a_stale_counter_records_a_join_with_no_step(self) -> None:
        self.write_grant(LEAD)
        self.write_step(LEAD, 4, TURN, now_ms=NOW - 2 * 60 * MINUTE)
        self.assertEqual(self.run_hook(self.pre_event()).stdout, "")
        self.run_hook(self.post_event())
        line = self.appended()[-1]
        self.assertEqual(line["outcome"], "joined")
        self.assertIsNone(line["step"])


class StepCounter(HookCase):
    def write_journal(self, turn_id: str) -> None:
        journal = self.home / "journal"
        journal.mkdir(parents=True, exist_ok=True)
        (journal / "0000000000000001.jsonl").write_text(
            json.dumps({"type": "turn/start", "payload": {"turn_id": turn_id}}) + "\n",
            encoding="utf-8",
        )

    def read_step(self) -> dict[str, Any]:
        return json.loads(
            (self.store / "steps" / f"{GOV}.json").read_text(encoding="utf-8")
        )

    def test_the_counter_advances_inside_one_turn(self) -> None:
        self.write_journal(TURN)
        for _ in range(2):
            self.assertEqual(self.run_hook(self.post_event()).returncode, 0)
        self.assertEqual(self.read_step()["step"], 2)
        self.assertEqual(self.read_step()["turn_id"], TURN)

    def test_the_counter_restarts_on_a_new_turn(self) -> None:
        self.write_journal(TURN)
        self.run_hook(self.post_event())
        self.write_journal("turn-b")
        self.run_hook(self.post_event())
        self.assertEqual(self.read_step()["step"], 1)
        self.assertEqual(self.read_step()["turn_id"], "turn-b")

    def test_no_journal_writes_no_counter(self) -> None:
        self.run_hook(self.post_event())
        self.assertFalse((self.store / "steps").exists())


class Fixtures(HookCase):
    """One row per fixture: the event, the seeded state, the expected records."""

    def run_fixture(self, path: Path) -> None:
        fixture: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        now = fixture.get("now_ms", NOW)
        for seeded in fixture.get("grants") or []:
            self.write_grant(seeded["session_id"], now)
        for seeded in fixture.get("steps") or []:
            self.write_step(
                seeded["session_id"],
                seeded["step"],
                seeded["turn_id"],
                now_ms=now + seeded.get("age_ms", 0),
            )
        for offset in fixture.get("joins") or []:
            self.seed_join(now + offset)
        seeded = len(self.appended())
        done = self.run_hook(fixture["event"], now_ms=now)
        expect = fixture["expect"]
        self.assertEqual(
            expect.get("exit_code", 0), done.returncode, f"{path.name}: {done.stderr}"
        )
        self.assertEqual(expect["stdout"], done.stdout, path.name)
        self.assertEqual(
            expect["records"], projections(self.appended()[seeded:]), path.name
        )


def projections(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The fields a fixture asserts, so a seeded line's ts does not matter."""
    return [
        {
            "kind": line.get("kind"),
            "outcome": line.get("outcome"),
            "granted": line.get("granted"),
            "step": line.get("step"),
        }
        for line in lines
    ]


def stamp(now_ms: int) -> str:
    """The record's own stamp format, so a seeded line counts as a join."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now_ms / 1000))


class Cli(HookCase):
    def test_grant_status_tail_and_revoke(self) -> None:
        granted = self.run_bin("grant", LEAD)
        self.assertEqual(granted.returncode, 0, granted.stderr)
        self.assertIn(f"to {LEAD}", granted.stdout)
        status = self.run_bin("status")
        self.assertIn(LEAD, status.stdout)
        tail = self.run_bin("tail")
        self.assertIn("grant granted", tail.stdout)
        revoked = self.run_bin("revoke", LEAD)
        self.assertIn("revoked", revoked.stdout)
        self.assertEqual(self.run_bin("status").stdout, "no live grant\n")
        self.assertIn("no grant for", self.run_bin("revoke", LEAD).stdout)

    def test_tail_reads_a_steer_line(self) -> None:
        self.write_grant(LEAD)
        self.seed_join(NOW)
        tail = self.run_bin("tail", "-n", "1")
        self.assertIn(f"{GOV} -> {LEAD} joined step=2", tail.stdout)


def _make_fixture_test(path: Path) -> Callable[[Fixtures], None]:
    def test(self: Fixtures) -> None:
        self.run_fixture(path)

    test.__name__ = f"test_{path.stem.replace('-', '_')}"
    return test


for _path in sorted(FIXTURES.glob("*.json")):
    setattr(Fixtures, f"test_{_path.stem.replace('-', '_')}", _make_fixture_test(_path))


if __name__ == "__main__":
    unittest.main()
