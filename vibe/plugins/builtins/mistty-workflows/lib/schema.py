"""Output-schema judging, ported from 2.x with a stdlib subset validator.

`jsonschema` is not vendorable here (it needs the compiled rpds-py), so
validation is a small 2020-12 subset: type, properties, required, enum,
const, items, additionalProperties, the number bounds and the array length
bounds (minItems, maxItems). `title` and `description` are accepted as
ignored annotations, the way 2020-12 reads them. A schema using anything
else is refused at parse time: the validator fails CLOSED on unsupported
keywords rather than judging loosely.
"""

from __future__ import annotations

import json
import math
from typing import Any

from signals import WorkflowScriptError

_MAX_SCHEMA_CHARS = 16_384
_MAX_ERROR_CHARS = 400
_MIN_FENCE_LINES = 2
_INVALID = object()
_DECODER = json.JSONDecoder()

_TYPE_NAMES = {
    "object": dict,
    "array": list,
    "string": str,
    "integer": int,
    "number": (int, float),
    "boolean": bool,
    "null": type(None),
}
_ANNOTATION_KEYWORDS = frozenset({"title", "description"})
_SUBSET_KEYWORDS = {
    "type",
    "properties",
    "required",
    "enum",
    "const",
    "items",
    "additionalProperties",
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "minItems",
    "maxItems",
} | _ANNOTATION_KEYWORDS


def parse_output_schema(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise WorkflowScriptError("output_schema must be an object")
    try:
        encoded = json.dumps(value, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise WorkflowScriptError("output_schema must be JSON") from exc
    if len(encoded) > _MAX_SCHEMA_CHARS:
        raise WorkflowScriptError(
            f"output_schema must be at most {_MAX_SCHEMA_CHARS} characters"
        )
    if _has_remote_ref(value):
        raise WorkflowScriptError("output_schema cannot use a remote $ref")
    _check_schema(value)
    return value


def conform_output(output: Any, schema: dict[str, Any]) -> tuple[bool, Any]:
    value = _decode_output(output)
    if value is _INVALID:
        return False, "output is not JSON"
    error = _first_error(value, schema, "$")
    if error is None:
        return True, value
    detail = f"output does not match schema: {error}"
    if len(detail) > _MAX_ERROR_CHARS:
        detail = detail[:_MAX_ERROR_CHARS]
    return False, detail


def _check_schema(node: Any) -> None:
    """Fail closed: every keyword must be one the subset validator judges."""
    if not isinstance(node, dict):
        return
    unsupported = set(node) - _SUBSET_KEYWORDS
    if unsupported:
        raise WorkflowScriptError(
            f"output_schema uses an unsupported keyword: {sorted(unsupported)[0]}"
        )
    if "type" in node and node["type"] not in _TYPE_NAMES:
        raise WorkflowScriptError(f"output_schema has an unknown type {node['type']!r}")
    properties = node.get("properties")
    if properties is not None and not isinstance(properties, dict):
        raise WorkflowScriptError("output_schema properties must be an object")
    required = node.get("required")
    if required is not None and (
        not isinstance(required, list) or not all(isinstance(k, str) for k in required)
    ):
        raise WorkflowScriptError("output_schema required must be a string list")
    enum = node.get("enum")
    if enum is not None and not isinstance(enum, list):
        raise WorkflowScriptError("output_schema enum must be a list")
    for keyword in ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum"):
        if keyword in node and not isinstance(node[keyword], int | float):
            raise WorkflowScriptError(f"output_schema {keyword} must be a number")
    for keyword in ("minItems", "maxItems"):
        if keyword in node and (
            isinstance(node[keyword], bool)
            or not isinstance(node[keyword], int)
            or node[keyword] < 0
        ):
            raise WorkflowScriptError(f"output_schema {keyword} must be a count")
    child = node.get("items")
    if child is not None:
        _check_schema(child)
    for sub in (properties or {}).values():
        _check_schema(sub)


def _first_error(value: Any, schema: dict[str, Any], path: str) -> str | None:
    scalar = _scalar_error(value, schema, path)
    if scalar is not None:
        return scalar
    if isinstance(value, dict):
        return _object_error(value, schema, path)
    if isinstance(value, list):
        return _array_error(value, schema, path)
    return None


def _scalar_error(value: Any, schema: dict[str, Any], path: str) -> str | None:
    expected = schema.get("type")
    if expected is not None and not _has_type(value, expected):
        return f"{path} must be {expected}"
    if "const" in schema and value != schema["const"]:
        return f"{path} must equal {json.dumps(schema['const'])}"
    if "enum" in schema and value not in schema["enum"]:
        return f"{path} must be one of {json.dumps(schema['enum'])}"
    if isinstance(value, int | float) and not isinstance(value, bool):
        return _bounds_error(value, schema, path)
    return None


def _bounds_error(value: int | float, schema: dict[str, Any], path: str) -> str | None:
    if "minimum" in schema and value < schema["minimum"]:
        return f"{path} violates minimum {schema['minimum']}"
    if "maximum" in schema and value > schema["maximum"]:
        return f"{path} violates maximum {schema['maximum']}"
    if "exclusiveMinimum" in schema and value <= schema["exclusiveMinimum"]:
        return f"{path} violates exclusiveMinimum {schema['exclusiveMinimum']}"
    if "exclusiveMaximum" in schema and value >= schema["exclusiveMaximum"]:
        return f"{path} violates exclusiveMaximum {schema['exclusiveMaximum']}"
    return None


def _object_error(
    value: dict[str, Any], schema: dict[str, Any], path: str
) -> str | None:
    for key in schema.get("required", []):
        if key not in value:
            return f"{path} misses required {key}"
    properties = schema.get("properties", {})
    for name, sub in properties.items():
        if name in value:
            error = _first_error(value[name], sub, f"{path}.{name}")
            if error is not None:
                return error
    if "additionalProperties" in schema:
        return _extra_error(value, properties, schema["additionalProperties"], path)
    return None


def _extra_error(
    value: dict[str, Any], properties: dict[str, Any], extra: Any, path: str
) -> str | None:
    for name in value:
        if name in properties:
            continue
        if extra is False:
            return f"{path} has an unexpected property {name}"
        error = _first_error(value[name], extra, f"{path}.{name}")
        if error is not None:
            return error
    return None


def _array_error(value: list[Any], schema: dict[str, Any], path: str) -> str | None:
    if "minItems" in schema and len(value) < schema["minItems"]:
        return f"{path} has fewer than minItems {schema['minItems']}"
    if "maxItems" in schema and len(value) > schema["maxItems"]:
        return f"{path} has more than maxItems {schema['maxItems']}"
    items = schema.get("items")
    if items is None:
        return None
    for index, item in enumerate(value):
        error = _first_error(item, items, f"{path}[{index}]")
        if error is not None:
            return error
    return None


def _has_type(value: Any, name: str) -> bool:
    if name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if name == "number":
        return isinstance(value, int | float) and not isinstance(value, bool)
    if name == "boolean":
        return isinstance(value, bool)
    return isinstance(value, _TYPE_NAMES[name])


def _decode_output(output: Any) -> Any:
    if isinstance(output, str):
        try:
            return json.loads(_strip_fence(output))
        except json.JSONDecodeError:
            return _after_preamble(output)
    if isinstance(output, float) and not math.isfinite(output):
        return _INVALID
    if output is None or isinstance(output, dict | list | int | float | bool):
        return output
    return _INVALID


def _strip_fence(text: str) -> str:
    stripped = text.strip()
    if not stripped.startswith("```"):
        return stripped
    lines = stripped.splitlines()
    if len(lines) < _MIN_FENCE_LINES or not lines[-1].strip().startswith("```"):
        return stripped
    return "\n".join(lines[1:-1]).strip()


def _after_preamble(text: str) -> Any:
    """Decode the JSON answer that closes a reply after a prose preamble.

    The answer starts at the first code fence or the first ``{``, whichever
    comes first, and must run to the end of the reply. A second object, a
    trailing remark, or a truncated object therefore stays invalid, and a
    preamble holding a brace is not prose.
    """
    stripped = text.strip()
    fence = stripped.find("```")
    brace = stripped.find("{")
    if fence != -1 and (brace == -1 or fence < brace):
        try:
            return json.loads(_strip_fence(stripped[fence:]))
        except json.JSONDecodeError:
            return _INVALID
    if brace == -1:
        return _INVALID
    try:
        value, end = _DECODER.raw_decode(stripped, brace)
    except json.JSONDecodeError:
        return _INVALID
    return value if end == len(stripped) else _INVALID


def _has_remote_ref(node: Any) -> bool:
    if isinstance(node, dict):
        ref = node.get("$ref")
        if isinstance(ref, str) and not ref.startswith("#"):
            return True
        return any(_has_remote_ref(item) for item in node.values())
    if isinstance(node, list):
        return any(_has_remote_ref(item) for item in node)
    return False
