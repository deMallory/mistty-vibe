"""Expand `$NAME`/`${NAME}` references in an MCP stdio server's env at spawn.

The harness never imports vibe or vibe.core (ADR 0004), so this is the
harness's own copy of the expander; tests run the same cases through both
copies and assert they match. The reference stays in the descriptor; only the
expanded values reach the child process, so no secret rides the wire config.
"""

from __future__ import annotations

from collections.abc import Mapping
import os
import re

_ENV_VAR_PATTERN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_MCP_ENV_REF = re.compile(
    rf"\$(?:{{({_ENV_VAR_PATTERN.pattern})}}|({_ENV_VAR_PATTERN.pattern}))"
)


def _mcp_env_name(match: re.Match[str]) -> str:
    return match.group(1) or match.group(2)


def unresolved_mcp_stdio_env_var(value: str, environ: Mapping[str, str]) -> str | None:
    """Return the first `$NAME` or `${NAME}` whose value is missing or empty."""
    if "$" not in value:
        return None
    seen: set[str] = set()
    for match in _MCP_ENV_REF.finditer(value):
        name = _mcp_env_name(match)
        if name in seen:
            continue
        seen.add(name)
        resolved = environ.get(name)
        if resolved is None or resolved == "":
            return name
    return None


def mcp_stdio_env_error(server: str, key: str, variable: str) -> str:
    where = f'MCP server "{server}" ' if server else ""
    return f'{where}env key "{key}" references unset or empty variable "{variable}"'


def expand_mcp_stdio_env_value(value: str, environ: Mapping[str, str]) -> str:
    """Expand `$NAME` and `${NAME}` from `environ`. Other text stays literal."""
    if "$" not in value:
        return value
    return _MCP_ENV_REF.sub(lambda match: environ[_mcp_env_name(match)], value)


def expand_mcp_stdio_env_mapping(
    env: Mapping[str, str], *, server: str, environ: Mapping[str, str] | None = None
) -> dict[str, str]:
    """Return child env values. Raises when a referenced variable is missing."""
    source = os.environ if environ is None else environ
    expanded: dict[str, str] = {}
    for key, value in env.items():
        missing = unresolved_mcp_stdio_env_var(value, source)
        if missing is not None:
            raise ValueError(mcp_stdio_env_error(server, key, missing))
        expanded[key] = expand_mcp_stdio_env_value(value, source)
    return expanded
