from __future__ import annotations

from collections.abc import Iterable
import os
from pathlib import Path
import tempfile
import tomllib
from typing import Any

from vibe.observability.logging import logger
from vibe.utils.toml_writer import dump_toml

LEGACY_BASE_DISABLED_KEY = "base_disabled"
# The table that used to hold an agent file's model and thinking.
LEGACY_OVERRIDES_KEY = "overrides"


def migrate_agent_profile_config(data: dict[str, Any]) -> bool:
    legacy_disabled = data.get(LEGACY_BASE_DISABLED_KEY)
    if not isinstance(legacy_disabled, list):
        return False

    data.pop(LEGACY_BASE_DISABLED_KEY)
    disabled_tools = data.get("disabled_tools")
    if isinstance(disabled_tools, list):
        data["disabled_tools"] = list(
            dict.fromkeys([*disabled_tools, *legacy_disabled])
        )
    else:
        data["disabled_tools"] = legacy_disabled
    return True


def migrate_agent_profile_overrides(data: dict[str, Any]) -> None:
    """Fold a legacy ``[overrides]`` table into the agent file's own settings.

    An agent file used to name its model and its thinking in an ``[overrides]``
    table. Both settings belong at the top level now: the model is
    ``active_model``, and a thinking level is the model's own, a sparse
    ``models`` entry for the alias. The table is moved there in memory, so the
    file keeps working without being rewritten. A key that cannot map stays
    under its own name, where the config reports it as an unknown setting.
    """
    legacy = data.get(LEGACY_OVERRIDES_KEY)
    if not isinstance(legacy, dict):
        return

    del data[LEGACY_OVERRIDES_KEY]
    legacy = dict(legacy)
    model = legacy.pop("model", None)
    if isinstance(model, str) and model and "active_model" not in data:
        data["active_model"] = model
    thinking = legacy.pop("thinking", None)
    _migrate_override_thinking(data, thinking)
    for key, value in legacy.items():
        data.setdefault(key, value)


def _migrate_override_thinking(data: dict[str, Any], thinking: Any) -> None:
    """Give the agent's model the thinking level a legacy override names."""
    alias = _thinking_alias(data, thinking)
    if alias is None:
        if thinking is not None:
            data.setdefault("thinking", thinking)
        return
    models = data.get("models")
    if models is None:
        data["models"] = {alias: {"thinking": thinking}}
        return
    entry = models.get(alias)
    if entry is None:
        models[alias] = {"thinking": thinking}
    elif isinstance(entry, dict):
        entry.setdefault("thinking", thinking)
    else:
        data.setdefault("thinking", thinking)


def _thinking_alias(data: dict[str, Any], thinking: Any) -> str | None:
    """The model a legacy thinking level can hang on, or ``None`` when it cannot
    map: no level, an agent naming no model, or a file that lists its models,
    which sets a level per entry rather than per alias.
    """
    alias = data.get("active_model")
    if not isinstance(alias, str) or not alias:
        return None
    if not isinstance(thinking, str) or not thinking:
        return None
    models = data.get("models")
    if models is not None and not isinstance(models, dict):
        return None
    return alias


def migrate_agent_profile_files(search_paths: Iterable[Path]) -> None:
    for directory in search_paths:
        try:
            _migrate_agent_profiles_in_dir(directory)
        except Exception as exc:
            logger.warning(
                "Failed to migrate agent profiles in %s", directory, exc_info=exc
            )


def _migrate_agent_profiles_in_dir(directory: Path) -> None:
    if not directory.is_dir():
        return

    for path in directory.glob("*.toml"):
        if not path.is_file():
            continue
        try:
            _migrate_agent_profile_file(path)
        except Exception as exc:
            logger.warning("Failed to migrate agent profile %s", path, exc_info=exc)


def _migrate_agent_profile_file(path: Path) -> None:
    with path.open("rb") as file:
        data = tomllib.load(file)

    if not migrate_agent_profile_config(data):
        return

    _write_agent_profile(path, data)


def _write_agent_profile(path: Path, data: dict[str, Any]) -> None:
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as tmp_file:
            tmp_path = Path(tmp_file.name)
            dump_toml(data, tmp_file)
            tmp_file.flush()
            os.fsync(tmp_file.fileno())

        tmp_path.replace(path)
        tmp_path = None
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
