from __future__ import annotations

from typing import Any

from signals import WorkflowScriptError


def as_json(value: Any) -> Any:
    if value is None or isinstance(value, str | bool | int | float):
        return value
    if isinstance(value, list | tuple):
        return [as_json(item) for item in value]
    if isinstance(value, dict):
        return _json_dict(value.items())
    return _starlark_json(value)


def _starlark_json(value: Any) -> Any:
    type_name = type(value).__name__
    if type_name == "StarlarkList":
        return [as_json(item) for item in value]
    if type_name == "Dict":
        return _json_dict(value.items())
    raise WorkflowScriptError(f"unsupported workflow value {type_name}")


def _json_dict(items: Any) -> dict[str, Any]:
    converted: dict[str, Any] = {}
    for key, item in items:
        if not isinstance(key, str):
            raise WorkflowScriptError("workflow values must use string keys")
        if key in converted:
            raise WorkflowScriptError(f"duplicate key {key}")
        converted[key] = as_json(item)
    return converted
