from __future__ import annotations

from vibe.app_server._completion_facts import (
    compile_agent_compaction_threshold,
    compile_agent_route_facts,
    compile_session_model_facts,
)
from vibe.core.config import ModelConfig, ProviderConfig
from vibe.core.config._defaults import AUTO_COMPACT_CONTEXT_WINDOW_FRACTION
from vibe.core.types import Backend


def _provider() -> ProviderConfig:
    return ProviderConfig(
        name="p",
        api_base="https://provider.example/v1",
        backend=Backend.MISTRAL,
        api_style="openai",
        emits_finish_reason=True,
    )


def _model(name: str = "custom-model", **fields: object) -> ModelConfig:
    return ModelConfig.model_validate({
        "name": name,
        "provider": "p",
        "alias": name,
        **fields,
    })


def test_a_threshold_above_eighty_percent_of_the_window_is_capped() -> None:
    window = 262_144
    model = _model(max_context_length=window, auto_compact_threshold=800_000)

    route = compile_agent_route_facts(_provider(), model)

    capped = int(window * AUTO_COMPACT_CONTEXT_WINDOW_FRACTION)
    assert route.compaction_threshold == capped
    # The cap warns, naming the configured threshold, the window and the capped value.
    assert route.threshold_warning is not None
    assert "800000" in route.threshold_warning
    assert str(window) in route.threshold_warning
    assert str(capped) in route.threshold_warning
    assert compile_agent_compaction_threshold(_provider(), model) == capped


def test_a_threshold_at_eighty_percent_of_the_window_is_kept() -> None:
    window = 200_000
    threshold = int(window * AUTO_COMPACT_CONTEXT_WINDOW_FRACTION)
    model = _model(max_context_length=window, auto_compact_threshold=threshold)

    route = compile_agent_route_facts(_provider(), model)

    assert route.compaction_threshold == threshold
    assert route.threshold_warning is None


def test_a_threshold_below_eighty_percent_is_untouched() -> None:
    window = 200_000
    model = _model(max_context_length=window, auto_compact_threshold=150_000)

    route = compile_agent_route_facts(_provider(), model)

    assert route.compaction_threshold == 150_000
    assert route.threshold_warning is None


def test_the_cap_applies_to_the_session_facts_route_too() -> None:
    window = 262_144
    model = _model(max_context_length=window, auto_compact_threshold=800_000)

    facts = compile_session_model_facts(_provider(), model, model)

    assert facts.agent.compaction_threshold == int(
        window * AUTO_COMPACT_CONTEXT_WINDOW_FRACTION
    )


def test_the_cap_uses_the_guessed_window_when_nobody_declares_one() -> None:
    # No max_context_length and an unknown model: the window is the default
    # 262_144, and the cap follows it.
    model = _model(auto_compact_threshold=300_000)

    route = compile_agent_route_facts(_provider(), model)

    assert route.compaction_threshold == int(
        262_144 * AUTO_COMPACT_CONTEXT_WINDOW_FRACTION
    )


def test_a_capped_threshold_can_still_be_fitted_into_the_bounds() -> None:
    # 80 percent of 100_000 is 80_000, still above the 76_000 ceiling, so the
    # existing bounds fit applies after the cap.
    model = _model(max_context_length=100_000, auto_compact_threshold=100_000)

    route = compile_agent_route_facts(_provider(), model)

    assert route.compaction_threshold == 76_000
    assert route.threshold_warning is not None
