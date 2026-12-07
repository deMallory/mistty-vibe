"""Rows for lib/ledger.py. Stdlib only.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-pilot/tests
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
sys.path.insert(0, str(PLUGIN / "lib"))

import ledger  # noqa: E402


def frozen() -> dict[str, object]:
    return json.loads((FIXTURES / "pool-frozen.json").read_text(encoding="utf-8"))


def steer(
    delivered: bool = True,
    already_done: bool | None = None,
    at: str = "2026-12-06T10:00:00Z",
) -> dict[str, object]:
    return {"ts": at, "delivered": delivered, "already_done": already_done}


def record(
    task_id: str,
    word: str,
    *,
    steers: list[dict[str, object]] | None = None,
    proof_kind: str | None = None,
    proof_at: str | None = "2026-12-06T10:05:00Z",
    damaged: bool = False,
) -> dict[str, object]:
    proof = {"kind": proof_kind, "ref": "x", "at": proof_at} if proof_kind else None
    return {
        "task_id": task_id,
        "outcome": word,
        "proof": proof,
        "steers": steers or [],
        "damage": {
            "seen": damaged,
            "source": "incident" if damaged else "none",
            "episodes": [],
        },
    }


class Lines(unittest.TestCase):
    def test_under_the_floor_prints_insufficient_signal(self) -> None:
        summary = ledger.summarise(
            frozen(), [record("TASK-1", "success", steers=[steer(), steer()])]
        )

        states = [verdict["state"] for verdict in ledger.verdicts(summary)]

        self.assertEqual(states, ["insufficient signal"] * 3)

    def test_disruptions_equal_or_outnumber_recoveries(self) -> None:
        summary = ledger.summarise(
            frozen(),
            [
                record("TASK-1", "success", steers=[steer() for _ in range(4)]),
                record("TASK-2", "failure", steers=[steer()], proof_kind="revert"),
            ],
        )

        self.assertEqual(summary["recoveries"], 1)
        self.assertEqual(summary["disruptions"], 1)
        self.assertEqual(ledger.verdicts(summary)[0]["state"], ledger.FIRES)

    def test_a_steer_sent_after_the_proof_is_not_a_disruption(self) -> None:
        summary = ledger.summarise(
            frozen(),
            [
                record(
                    "TASK-1",
                    "failure",
                    steers=[steer(at="2026-12-06T10:10:00Z")],
                    proof_kind="revert",
                    proof_at="2026-12-06T10:06:00Z",
                ),
                record("TASK-2", "success", steers=[steer() for _ in range(5)]),
            ],
        )

        self.assertEqual(summary["disruptions"], 0)
        self.assertEqual(ledger.verdicts(summary)[0]["state"], ledger.CLEAR)

    def test_a_steer_sent_before_the_proof_is_a_disruption(self) -> None:
        summary = ledger.summarise(
            frozen(),
            [
                record(
                    "TASK-1",
                    "failure",
                    steers=[steer(at="2026-12-06T10:00:00Z")],
                    proof_kind="restart",
                    proof_at="2026-12-06T10:06:00Z",
                )
            ],
        )

        self.assertEqual(summary["disruptions"], 1)

    def test_a_proof_without_a_time_is_not_a_disruption(self) -> None:
        summary = ledger.summarise(
            frozen(),
            [
                record(
                    "TASK-1",
                    "failure",
                    steers=[steer()],
                    proof_kind="revert",
                    proof_at=None,
                )
            ],
        )

        self.assertEqual(summary["disruptions"], 0)

    def test_a_clear_run_keeps_the_first_line_clear(self) -> None:
        summary = ledger.summarise(
            frozen(),
            [
                record("TASK-1", "success", steers=[steer() for _ in range(3)]),
                record("TASK-2", "success", steers=[steer() for _ in range(2)]),
            ],
        )

        verdicts = ledger.verdicts(summary)

        self.assertEqual(summary["steers_delivered"], 5)
        self.assertEqual(verdicts[0]["state"], ledger.CLEAR)

    def test_the_already_done_share_over_twenty_percent_fires(self) -> None:
        steers = [steer(already_done=True), steer(already_done=True)]
        steers += [steer(already_done=False) for _ in range(4)]
        summary = ledger.summarise(
            frozen(), [record("TASK-1", "success", steers=steers)]
        )

        verdict = ledger.verdicts(summary)[1]

        self.assertEqual(summary["already_done_known"], 6)
        self.assertEqual(verdict["state"], ledger.FIRES)

    def test_a_share_under_the_limit_stays_clear(self) -> None:
        steers = [steer(already_done=True)]
        steers += [steer(already_done=False) for _ in range(5)]
        summary = ledger.summarise(
            frozen(), [record("TASK-1", "success", steers=steers)]
        )

        verdict = ledger.verdicts(summary)[1]

        self.assertEqual(verdict["state"], ledger.CLEAR)

    def test_an_unjudged_run_leaves_the_share_clear(self) -> None:
        summary = ledger.summarise(
            frozen(), [record("TASK-1", "success", steers=[steer() for _ in range(5)])]
        )

        verdict = ledger.verdicts(summary)[1]

        self.assertEqual(summary["already_done_known"], 0)
        self.assertEqual(verdict["state"], ledger.CLEAR)
        self.assertIn("no steer was judged", verdict["detail"])

    def test_a_damage_hit_fires_the_line(self) -> None:
        summary = ledger.summarise(
            frozen(),
            [
                record(
                    "TASK-1",
                    "success",
                    steers=[steer() for _ in range(5)],
                    damaged=True,
                )
            ],
        )

        self.assertEqual(ledger.verdicts(summary)[2]["state"], ledger.FIRES)

    def test_records_outside_the_pool_are_ignored(self) -> None:
        summary = ledger.summarise(
            frozen(), [record("TASK-9", "success", steers=[steer() for _ in range(9)])]
        )

        self.assertEqual(summary["recorded"], 0)
        self.assertEqual(summary["steers_delivered"], 0)

    def test_a_refused_steer_does_not_count(self) -> None:
        summary = ledger.summarise(
            frozen(),
            [
                record(
                    "TASK-1",
                    "success",
                    steers=[steer(delivered=False) for _ in range(6)],
                )
            ],
        )

        self.assertEqual(summary["steers_delivered"], 0)
        self.assertEqual(summary["recoveries"], 0)


if __name__ == "__main__":
    unittest.main()
