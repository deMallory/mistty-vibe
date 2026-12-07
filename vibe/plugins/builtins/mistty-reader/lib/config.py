"""The reader's config: one url, and no default host anywhere. Stdlib only.

`<store root>/mistty-reader/config.json` holds `url`, `model`, `api_key_env_var`,
`timeout_s`, `max_tokens`, `input_price_per_mtok` and `output_price_per_mtok`.
`MISTTY_READER_URL` overrides `url`. No url anywhere means the reader is off and
makes no call, so no default host is ever assumed, in code, tests or docs. The
model name defaults to the Medium catalogue alias: a name, never a host.

The two price values price one call from its usage block. They are the model
catalogue's recorded dollars per million tokens, kept in config so a different
model can set its own, and the call log keeps the token counts either way.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

PLUGIN_NAME = "mistty-reader"
ENV_URL = "MISTTY_READER_URL"

# The alias for Mistral Medium 3.5 in the model catalogue. A name, never a host.
# The exact hosted id is UNTESTED: one call with the owner's key, or GET the
# endpoint's /models, settles it.
DEFAULT_MODEL = "mistral-medium-3.5"

DEFAULTS: dict[str, Any] = {
    "timeout_s": 20.0,
    "max_tokens": 700,
    "input_price_per_mtok": 1.5,
    "output_price_per_mtok": 7.5,
}

SCHEMES = frozenset({"http", "https"})


@dataclass(frozen=True)
class ReaderConfig:
    """One armed reader. There is no unarmed instance: no url means None."""

    url: str
    model: str
    api_key_env_var: str | None
    timeout_s: float
    max_tokens: int
    input_price_per_mtok: float
    output_price_per_mtok: float


def _number(raw: dict[str, Any], key: str) -> float:
    value = raw.get(key, DEFAULTS[key])
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return float(DEFAULTS[key])
    return float(value)


def _positive(raw: dict[str, Any], key: str) -> int:
    value = int(_number(raw, key))
    return value if value > 0 else int(DEFAULTS[key])


def _positive_float(raw: dict[str, Any], key: str) -> float:
    value = _number(raw, key)
    return value if value > 0 else float(DEFAULTS[key])


def _text(raw: dict[str, Any], key: str) -> str:
    value = raw.get(key)
    return value.strip() if isinstance(value, str) else ""


def valid_url(raw: str) -> bool:
    """Whether an endpoint is an http or https URL with a host."""
    parts = urlsplit(raw)
    return parts.scheme in SCHEMES and bool(parts.hostname)


def _raw(store: Path) -> dict[str, Any]:
    """The config file's object; a missing or unreadable file is empty."""
    try:
        loaded = json.loads((store / "config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def load_config(store: Path) -> ReaderConfig | None:
    """The resolved config, or None when no endpoint is configured.

    The endpoint is MISTTY_READER_URL, else the file's url. An endpoint that is
    not http or https with a host counts as none: the reader stays off rather
    than call somewhere a typo names.
    """
    raw = _raw(store)
    url = (os.environ.get(ENV_URL) or _text(raw, "url")).strip()
    if not url or not valid_url(url):
        return None
    key_env_var = _text(raw, "api_key_env_var")
    return ReaderConfig(
        url=url,
        model=_text(raw, "model") or DEFAULT_MODEL,
        api_key_env_var=key_env_var or None,
        timeout_s=_positive_float(raw, "timeout_s"),
        max_tokens=_positive(raw, "max_tokens"),
        input_price_per_mtok=_number(raw, "input_price_per_mtok"),
        output_price_per_mtok=_number(raw, "output_price_per_mtok"),
    )


def cost_usd(config: ReaderConfig, prompt_tokens: int, completion_tokens: int) -> float:
    """One call's dollars from its usage block and the configured prices."""
    return (
        prompt_tokens / 1_000_000 * config.input_price_per_mtok
        + completion_tokens / 1_000_000 * config.output_price_per_mtok
    )
