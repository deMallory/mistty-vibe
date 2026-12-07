"""The `[output_retention]` table (MTY-1251)."""

from __future__ import annotations

from pydantic import ValidationError
import pytest

from tests.conftest import ConfigBuilder
from vibe.core.config.models import OutputRetentionConfig


def test_the_caps_default_to_the_2x_values(build_config: ConfigBuilder) -> None:
    config = build_config()
    assert config.output_retention == OutputRetentionConfig(
        retained_output_chars=100_000,
        retained_head_chars=65_536,
        retained_tail_chars=32_768,
    )


def test_a_partial_table_keeps_the_other_defaults(build_config: ConfigBuilder) -> None:
    config = build_config(output_retention={"retained_tail_chars": 10_000})
    assert config.output_retention.retained_tail_chars == 10_000
    assert config.output_retention.retained_output_chars == 100_000


def test_head_plus_tail_must_fit_the_cap() -> None:
    with pytest.raises(ValidationError):
        OutputRetentionConfig(
            retained_output_chars=100, retained_head_chars=80, retained_tail_chars=40
        )
