from __future__ import annotations

from typing import Any

import pytest

from tests.conftest import build_test_vibe_config
from vibe.app_server import _narration as narration_module
from vibe.app_server._narration import NarrationContext, NarrationService
from vibe.app_server.protocol import NarrationExplainParams
from vibe.core.prompts import UtilityPrompt
from vibe.core.types import Role


class FakeCompleteOnce:
    """Stands in for ``complete_once``: records the call, replies or raises."""

    def __init__(self, text: str = "Ran the tests.", error: Exception | None = None):
        self._text = text
        self._error = error
        self.calls: list[dict[str, Any]] = []

    async def __call__(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if self._error is not None:
            raise self._error
        return type("Reply", (), {"text": self._text})()


def _service(
    monkeypatch: pytest.MonkeyPatch, fake: FakeCompleteOnce, *, config: Any = None
) -> NarrationService:
    monkeypatch.setattr(narration_module, "complete_once", fake)
    context = NarrationContext(
        config=config if config is not None else build_test_vibe_config(),
        launch_context=None,
        parent_session_id=None,
        user_plan=None,
    )
    return NarrationService(lambda: context)


def _params(**kwargs: Any) -> NarrationExplainParams:
    defaults: dict[str, Any] = {
        "session_id": "session-1",
        "kind": "bash",
        "input": '{"command": "ls"}',
        "output": None,
    }
    defaults.update(kwargs)
    return NarrationExplainParams(**defaults)


@pytest.mark.asyncio
async def test_explain_returns_model_text_and_sends_capped_sections(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeCompleteOnce("Lists the directory.")
    service = _service(monkeypatch, fake)
    params = _params(input="i" * 3000, output="o" * 5000)

    explanation = await service.explain(params)

    assert explanation == "Lists the directory."
    call = fake.calls[0]
    assert call["model"].name == "mistral-vibe-cli-fast"
    assert call["max_tokens"] == 120
    assert call["temperature"] == 0.0
    system, user = call["messages"]
    assert system.role is Role.system
    assert system.content == UtilityPrompt.TOOL_USAGE_EXPLAIN.read()
    assert user.role is Role.user
    assert "## Tool kind\nbash" in user.content
    assert f"## Call input\n{'i' * 2000}" in user.content
    assert "i" * 2001 not in user.content
    assert f"## Output excerpt\n{'o' * 4000}" in user.content
    assert "o" * 4001 not in user.content
    assert call["metadata"]["session_id"] == "session-1"


@pytest.mark.asyncio
async def test_explain_omits_output_section_when_output_is_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeCompleteOnce()
    service = _service(monkeypatch, fake)

    await service.explain(_params())

    user = fake.calls[0]["messages"][1]
    assert "## Output excerpt" not in user.content


@pytest.mark.asyncio
async def test_explain_returns_none_when_model_call_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeCompleteOnce(error=RuntimeError("provider down"))
    service = _service(monkeypatch, fake)

    assert await service.explain(_params()) is None


@pytest.mark.asyncio
async def test_explain_returns_none_without_mistral_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = FakeCompleteOnce()
    config = build_test_vibe_config().model_copy(update={"providers": []})
    service = _service(monkeypatch, fake, config=config)

    assert await service.explain(_params()) is None
    assert fake.calls == []
