"""The reply schema the reader checks against, and the checker. Stdlib only.

The schema is the lab spec's wire schema unchanged: strict, every object closed
to properties it names, at most five risks, a risk's evidence naming a card field
and that field's own source. A reply that fails it is discarded whole, so the
checker answers the parsed reply or None and never salvages part of one.
"""

from __future__ import annotations

import json
from typing import Any

SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["schema_version", "risks", "digest"],
    "additionalProperties": False,
    "properties": {
        "schema_version": {"const": "1"},
        "risks": {
            "type": "array",
            "maxItems": 5,
            "items": {
                "type": "object",
                "required": ["text", "evidence"],
                "additionalProperties": False,
                "properties": {
                    "text": {"type": "string", "maxLength": 280},
                    "category": {"type": "string", "maxLength": 40},
                    "evidence": {
                        "type": "array",
                        "minItems": 1,
                        "maxItems": 5,
                        "items": {
                            "type": "object",
                            "required": ["card_field", "source"],
                            "additionalProperties": False,
                            "properties": {
                                "card_field": {"type": "string"},
                                "source": {"type": "string"},
                            },
                        },
                    },
                },
            },
        },
        "digest": {"type": "string", "maxLength": 500},
        "draft_steer": {
            "anyOf": [
                {"type": "null"},
                {
                    "type": "object",
                    "required": ["text", "reason"],
                    "additionalProperties": False,
                    "properties": {
                        "text": {"type": "string", "maxLength": 280},
                        "reason": {"type": "string", "maxLength": 200},
                    },
                },
            ]
        },
    },
}

RESPONSE_FORMAT: dict[str, Any] = {
    "type": "json_schema",
    "json_schema": {"name": "reader_draft", "strict": True, "schema": SCHEMA},
}


def _type_ok(kind: str, value: Any) -> bool:  # noqa: PLR0911
    match kind:
        case "object":
            return isinstance(value, dict)
        case "array":
            return isinstance(value, list)
        case "string":
            return isinstance(value, str)
        case "integer":
            return isinstance(value, int) and not isinstance(value, bool)
        case "number":
            return isinstance(value, (int, float)) and not isinstance(value, bool)
        case "null":
            return value is None
        case _:
            return False


def _ok(schema: dict[str, Any], value: Any) -> bool:  # noqa: PLR0911
    """Whether one value satisfies the subset of JSON Schema SCHEMA uses."""
    if "const" in schema and value != schema["const"]:
        return False
    if "anyOf" in schema:
        return any(_ok(option, value) for option in schema["anyOf"])
    kind = schema.get("type")
    if isinstance(kind, str) and not _type_ok(kind, value):
        return False
    if isinstance(value, str) and "maxLength" in schema:
        if len(value) > schema["maxLength"]:
            return False
    if isinstance(value, list):
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            return False
        if "minItems" in schema and len(value) < schema["minItems"]:
            return False
        items = schema.get("items")
        if isinstance(items, dict):
            return all(_ok(items, item) for item in value)
        return True
    if isinstance(value, dict):
        required = schema.get("required")
        if isinstance(required, list) and any(key not in value for key in required):
            return False
        properties = schema.get("properties")
        if not isinstance(properties, dict):
            return True
        if schema.get("additionalProperties") is False:
            if any(key not in properties for key in value):
                return False
        return all(
            _ok(properties[key], item)
            for key, item in value.items()
            if key in properties
        )
    return True


def validate(text: str) -> dict[str, Any] | None:
    """The reply as an object when it satisfies SCHEMA, else None."""
    try:
        reply = json.loads(text)
    except ValueError:
        return None
    if not isinstance(reply, dict):
        return None
    return reply if _ok(SCHEMA, reply) else None


def _bracket(line: str) -> str:
    """The text inside the last bracketed source of a card line, or ""."""
    start = line.rfind("[")
    end = line.rfind("]")
    if start == -1 or end <= start:
        return ""
    return line[start + 1 : end]


def evidence_holds(reply: dict[str, Any], card: str) -> bool:
    """Whether every risk cites a card field at that field's own source.

    A field is held when some card line names it as the label and that line's
    bracketed source carries the source the risk repeats, which is the card's own
    rule that every field names where it came from.
    """
    lines = card.splitlines()
    for risk in reply.get("risks") or ():
        for item in risk.get("evidence") or ():
            field = item.get("card_field") if isinstance(item, dict) else None
            source = item.get("source") if isinstance(item, dict) else None
            if not isinstance(field, str) or not field.strip():
                return False
            if not isinstance(source, str) or not source.strip():
                return False
            line = next(
                (row for row in lines if field.strip().lower() in row.lower()), None
            )
            if line is None:
                return False
            if source.strip().lower() not in _bracket(line).lower():
                return False
    return True
