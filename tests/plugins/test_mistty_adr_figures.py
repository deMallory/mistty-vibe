"""The governor ADR restates no withdrawn figure (ADR 0023, slice G6).

The pattern mirrors the grep in the G6 plan's figures section, so a figure the
corpus withdrew cannot re-enter the ADR through a later edit. The kept figure
is asserted beside it: a file that lost the measured cost fails too.
"""

from __future__ import annotations

from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
ADR = ROOT / "docs" / "adr" / "0023-governor-surviving-rules-and-off-switches.md"

WITHDRAWN = re.compile(
    r"(^|[^0-9])(810|366|1039|1,039|1176|1,176|1560|1,560|1840|1,840)([^0-9]|$)"
    r"|1\.43|1\.71|18\.60|24-hour|20-hour|23 blast|4 of 4|18 of 28|28 jobs",
    re.IGNORECASE,
)


def test_the_adr_exists_with_its_number() -> None:
    assert ADR.read_text(encoding="utf-8").startswith("# 0023 ")


def test_no_withdrawn_figure_appears() -> None:
    text = ADR.read_text(encoding="utf-8")
    assert WITHDRAWN.findall(text) == []


def test_the_measured_cost_is_kept() -> None:
    assert "$1.70" in ADR.read_text(encoding="utf-8")


def test_the_agents_table_registers_the_adr() -> None:
    table = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert "(docs/adr/0023-governor-surviving-rules-and-off-switches.md)" in table
