"""The entity's own model config. Stdlib only.

The endpoint and the model name come from the plugin's own
``<store root>/mistty-entity/config.json``, one table for the entity's jobs. The
``MISTTY_ENTITY_URL`` environment variable overrides url, so the variable alone
turns the plugin on. No url anywhere means the plugin stays off; no default
host is ever assumed, in code, tests or docs. ``api_key_env_var`` names the
variable holding the endpoint's bearer key, for a hosted model: empty or absent
means no ``Authorization`` header at all, which is what a local server needs.

The pin selection job is not built here: it waits on G9b and the projection
mask, so this table carries no key for it.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
from typing import Any

ENV_URL = "MISTTY_ENTITY_URL"

# The model name sent when the table sets no name: MISTTY_ENTITY_URL alone
# turns the plugin on. A name, never a host. The alias follows Mistral's newest
# Small model; on 2026-12-07 GET /v1/models resolved it to mistral-small-2603.
DEFAULT_NAME = "mistral-small-latest"

DEFAULTS: dict[str, Any] = {"request_timeout_s": 30.0}


@dataclass(frozen=True)
class EntityConfig:
    """One resolved config. ``url`` is never defaulted."""

    url: str
    name: str
    request_timeout_s: float
    api_key_env_var: str | None = None


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _number(raw: dict[str, Any], key: str) -> float:
    value = raw.get(key, DEFAULTS[key])
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return float(DEFAULTS[key])
    return float(value) if value > 0 else float(DEFAULTS[key])


def load_config(store: Path) -> EntityConfig | None:
    """The resolved config, or None when no endpoint is configured.

    A missing or unreadable config file is an empty config. The endpoint is
    MISTTY_ENTITY_URL, else the config file's url; with no url the plugin is
    off. The name is the config's, else DEFAULT_NAME, so the environment
    variable alone turns the entity on.
    """
    raw: dict[str, Any] = {}
    try:
        loaded = json.loads((store / "config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        loaded = {}
    if isinstance(loaded, dict):
        raw = loaded
    url = os.environ.get(ENV_URL) or _text(raw.get("url"))
    if not url:
        return None
    return EntityConfig(
        url=url,
        name=_text(raw.get("name")) or DEFAULT_NAME,
        request_timeout_s=_number(raw, "request_timeout_s"),
        api_key_env_var=_text(raw.get("api_key_env_var")) or None,
    )
