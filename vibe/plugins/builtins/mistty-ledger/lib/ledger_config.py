"""The ledger's own model config. Stdlib only.

The model and the endpoint come from the person's config.toml `[ledger_model]`
table, which this plugin owns as MISTTy 2.x did, and from the plugin's own
<store root>/mistty-ledger/config.json, which stays the fallback for a config
that sets no table. The table names the model: `name`, else `alias`, is its
name, and `context_window` its window; the endpoint is the table's own `url`
when it sets one. The MISTTY_LEDGER_URL environment variable overrides url. No
url anywhere means the plugin stays off; no default host is ever assumed, in
code, tests or docs. The table's `api_key_env_var` names the variable holding
the endpoint's bearer key, for a hosted model.

The table's own `[ledger_model.fallback]` table names a second endpoint, used
only when the first one does not answer: its `url`, its model (`name`, else
`alias`) and `api_key_env_var`, the environment variable holding its bearer
key. The window stays the first endpoint's.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import sys
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_shared"))

from config_tables import config_table  # noqa: E402

PLUGIN_NAME = "mistty-ledger"
LEDGER_MODEL_TABLE = "ledger_model"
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
class Endpoint:
    """A second endpoint; the key is read at call time, from the environment
    first, then from Vibe's keyring.
    """

    url: str
    model: str
    api_key_env_var: str | None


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
    fallback: Endpoint | None = None
    api_key_env_var: str | None = None


def _number(raw: dict[str, Any], key: str) -> Any:
    value = raw.get(key, DEFAULTS[key])
    return (
        value
        if isinstance(value, (int, float)) and not isinstance(value, bool)
        else DEFAULTS[key]
    )


def load_config(store: Path) -> LedgerConfig | None:
    """The resolved config, or None when no ledger endpoint is configured.

    A missing or unreadable config file is an empty config. The endpoint is
    MISTTY_LEDGER_URL, else the [ledger_model] table's url, else the config
    file's url; with no url the plugin is off. The model is the table's
    `name`, else its `alias`, else the config file's model, else DEFAULT_MODEL,
    so the env var alone turns the ledger on. Its window is the table's
    `context_window` when it sets one.
    """
    raw: dict[str, Any] = {}
    try:
        loaded = json.loads((store / "config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        loaded = {}
    if isinstance(loaded, dict):
        raw = loaded
    table = config_table(PLUGIN_NAME, LEDGER_MODEL_TABLE)
    url = os.environ.get(ENV_URL)
    if not isinstance(url, str) or not url.strip():
        url = table.get("url")
    if not isinstance(url, str) or not url.strip():
        url = raw.get("url")
    if not isinstance(url, str) or not url.strip():
        return None
    model = _named(table) or raw.get("model")
    if not isinstance(model, str) or not model.strip():
        model = DEFAULT_MODEL
    window = table.get("context_window")
    return LedgerConfig(
        url=url.strip(),
        model=model.strip(),
        threshold_tokens=int(_number(raw, "threshold_tokens")),
        context_window_fraction=float(_number(raw, "context_window_fraction")),
        model_context_window=int(window)
        if isinstance(window, int) and not isinstance(window, bool) and window > 0
        else int(_number(raw, "model_context_window")),
        injection_budget_chars=int(_number(raw, "injection_budget_chars")),
        request_timeout_s=float(_number(raw, "request_timeout_s")),
        fallback=_fallback(table.get("fallback")),
        api_key_env_var=_key_var(table.get("api_key_env_var"))
        or _key_var(raw.get("api_key_env_var")),
    )


def _fallback(table: Any) -> Endpoint | None:
    """The `[ledger_model.fallback]` endpoint, or None when it names no url or model."""
    if not isinstance(table, dict):
        return None
    url = table.get("url")
    model = _named(table)
    if not isinstance(url, str) or not url.strip() or model is None:
        return None
    return Endpoint(
        url=url.strip(),
        model=model.strip(),
        api_key_env_var=_key_var(table.get("api_key_env_var")),
    )


def _key_var(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _named(table: dict[str, Any]) -> str | None:
    """The model a [ledger_model] table names: `name`, else `alias`."""
    for key in ("name", "alias"):
        value = table.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return None
