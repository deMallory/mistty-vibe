"""The phone seam: an argv list from config, run with a timeout, fail-open.

No channel ships: `phone_command` is empty until someone names one, and then
the notice line is appended to that argv list and run without a shell. The
outcome is a value the incident line records, so a failed push never changes a
turn and never raises.
"""

from __future__ import annotations

from dataclasses import dataclass
import subprocess

HOUR_MS = 3_600_000
REASON_CHARS = 80


@dataclass(frozen=True)
class Outcome:
    state: str
    reason: str = ""


OFF = Outcome("off")
SENT = Outcome("sent")


def text(outcome: Outcome) -> str:
    """The incident line's `phone` value: off, sent, or failed with its reason."""
    return f"failed: {outcome.reason}" if outcome.state == "failed" else outcome.state


def send(command: tuple[str, ...], line: str, timeout_s: float) -> Outcome:
    """Push one line through the configured argv list; never raises."""
    if not command:
        return OFF
    try:
        done = subprocess.run(
            [*command, line],
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
    except subprocess.TimeoutExpired:
        return Outcome("failed", "timeout")
    except OSError as error:
        return Outcome("failed", type(error).__name__)
    if done.returncode != 0:
        detail = done.stderr.strip().splitlines()[:1]
        reason = detail[0] if detail else f"exit {done.returncode}"
        return Outcome("failed", reason[:REASON_CHARS])
    return SENT


def prune(stamps: list[int], now_ms: int) -> list[int]:
    """The stamps inside the last hour, so the budget is a length check."""
    return [stamp for stamp in stamps if now_ms - stamp < HOUR_MS]
