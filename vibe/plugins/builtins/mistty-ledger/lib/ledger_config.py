"""The ledger's own model config. Stdlib only.

The endpoint and model come from plugin config only: <store root>/mistty-ledger/
config.json holds {"url": ..., "model": ...} plus optional tuning keys. The
MISTTY_LEDGER_URL environment variable overrides url. No url and no env var
means the plugin stays off; no default host is ever assumed, in code, tests
or docs.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
from typing import Any

ENV_URL = "MISTTY_LEDGER_URL"

# The model name used when config.json sets no model: MISTTY_LEDGER_URL alone
# turns the ledger on. A name, never a host.
DEFAULT_MODEL = "ministral-small-latest"

DEFAULTS: dict[str, Any] = {
    "threshold_tokens": 50_000,
    "context_window_fraction": 0.5,
    "model_context_window": 128_000,
    "injection_budget_chars": 4_000,
    "request_timeout_s": 30.0,
}


@dataclass(frozen=True)
class LedgerConfig:
    """One resolved config. ``url`` and ``model`` are never defaulted."""

    url: str
    model: str
    threshold_tokens: int
    context_window_fraction: float
    model_context_window: int
    injection_budget_chars: int
    request_timeout_s: float


def _number(raw: dict[str, Any], key: str) -> Any:
    value = raw.get(key, DEFAULTS[key])
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else DEFAULTS[key]


def load_config(store: Path) -> LedgerConfig | None:
    """The resolved config, or None when no ledger endpoint is configured.

    A missing or unreadable config file is an empty config. The endpoint is
    MISTTY_LEDGER_URL or the config's url; with no url the plugin is off. The
    model is the config's model, or DEFAULT_MODEL when it sets none, so the
    env var alone turns the ledger on.
    """
    raw: dict[str, Any] = {}
    try:
        loaded = json.loads((store / "config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        loaded = {}
    if isinstance(loaded, dict):
        raw = loaded
    url = os.environ.get(ENV_URL)
    if not isinstance(url, str) or not url.strip():
        url = raw.get("url")
    if not isinstance(url, str) or not url.strip():
        return None
    model = raw.get("model")
    if not isinstance(model, str) or not model.strip():
        model = DEFAULT_MODEL
    return LedgerConfig(
        url=url.strip(),
        model=model.strip(),
        threshold_tokens=int(_number(raw, "threshold_tokens")),
        context_window_fraction=float(_number(raw, "context_window_fraction")),
        model_context_window=int(_number(raw, "model_context_window")),
        injection_budget_chars=int(_number(raw, "injection_budget_chars")),
        request_timeout_s=float(_number(raw, "request_timeout_s")),
    )
