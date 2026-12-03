"""Parses the meta block out of a workflow script, ported from 2.x _script.py.

The starlark internals import resolves against the plugin's vendored
starlark 0.6.0, never an installed copy.
"""

from __future__ import annotations

import re
from typing import Any

from models import PhaseSpec, WorkflowSpec
from signals import WorkflowScriptError
from starlark import StarlarkSyntaxException
from starlark.syntax.ast import (
    AssignmentStatement,
    DictExpression,
    FloatLiteral,
    Identifier,
    IntLiteral,
    ListExpression,
    StringLiteral,
)

_NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_CONSTANTS = {"True": True, "False": False, "None": None}
_MAX_NAME = 64
_MAX_DESCRIPTION = 2_000
_MAX_TITLE = 120
_MAX_DETAIL = 500


def parse_workflow(source: str) -> WorkflowSpec:
    file = _parsed(source)
    if file.errors:
        raise WorkflowScriptError(str(file.errors[0]))
    if not file.statements:
        raise WorkflowScriptError("workflow must assign meta first")
    statement = file.statements[0]
    if not isinstance(statement, AssignmentStatement):
        raise WorkflowScriptError("the first statement must assign meta")
    if statement.op is not None:
        raise WorkflowScriptError("meta must be assigned with =")
    lhs = statement.lhs
    if not isinstance(lhs, Identifier) or lhs.name != "meta":
        raise WorkflowScriptError("the first statement must assign meta")
    value = _literal(statement.rhs)
    return _spec(value)


def _parsed(source: str) -> Any:
    import starlark

    try:
        return starlark.parse(source, "workflow.star")
    except StarlarkSyntaxException as exc:
        raise WorkflowScriptError(str(exc)) from exc
    except TypeError:
        return starlark.parse(source)


def _literal(expr: object) -> object:
    if isinstance(expr, StringLiteral):
        return expr.value
    if isinstance(expr, IntLiteral):
        return expr.value
    if isinstance(expr, FloatLiteral):
        return expr.value
    if isinstance(expr, Identifier):
        if expr.name in _CONSTANTS:
            return _CONSTANTS[expr.name]
        raise WorkflowScriptError(f"meta must be a literal, found name {expr.name}")
    if isinstance(expr, ListExpression):
        if expr.is_tuple:
            raise WorkflowScriptError("meta must be a pure literal")
        return [_literal(element) for element in expr.elements]
    if isinstance(expr, DictExpression):
        return _dict_literal(expr)
    raise WorkflowScriptError("meta must be a pure literal")


def _dict_literal(expr: DictExpression) -> dict[str, object]:
    converted: dict[str, object] = {}
    for entry in expr.entries:
        key = _literal(entry.key)
        if not isinstance(key, str):
            raise WorkflowScriptError("meta keys must be strings")
        if key in converted:
            raise WorkflowScriptError(f"duplicate meta key {key}")
        converted[key] = _literal(entry.value)
    return converted


def _spec(value: object) -> WorkflowSpec:
    if not isinstance(value, dict):
        raise WorkflowScriptError("meta must be a dict")
    unknown = set(value) - {"name", "description", "phases", "when_to_use"}
    if unknown:
        name = sorted(unknown)[0]
        raise WorkflowScriptError(f"unknown meta key {name}")
    workflow_name = value.get("name")
    description = value.get("description")
    if not isinstance(workflow_name, str) or _NAME.fullmatch(workflow_name) is None:
        raise WorkflowScriptError(
            "meta.name must be lowercase words separated by hyphens"
        )
    if len(workflow_name) > _MAX_NAME:
        raise WorkflowScriptError(f"meta.name must be at most {_MAX_NAME} characters")
    if not isinstance(description, str) or not description.strip():
        raise WorkflowScriptError("meta.description must be a non-empty string")
    if len(description) > _MAX_DESCRIPTION:
        raise WorkflowScriptError(
            f"meta.description must be at most {_MAX_DESCRIPTION} characters"
        )
    return WorkflowSpec(
        name=workflow_name,
        description=description,
        phases=_phases(value.get("phases", [])),
        when_to_use=_when_to_use(value),
    )


def _when_to_use(value: dict[str, object]) -> str | None:
    if "when_to_use" not in value:
        return None
    text = value["when_to_use"]
    if not isinstance(text, str) or not text.strip():
        raise WorkflowScriptError("meta.when_to_use must be a non-empty string")
    if len(text) > _MAX_DESCRIPTION:
        raise WorkflowScriptError(
            f"meta.when_to_use must be at most {_MAX_DESCRIPTION} characters"
        )
    return text


def _phases(value: object) -> list[PhaseSpec]:
    if not isinstance(value, list):
        raise WorkflowScriptError("meta.phases must be a list")
    phases: list[PhaseSpec] = []
    for item in value:
        if not isinstance(item, dict):
            raise WorkflowScriptError("a phase must be a dict")
        unknown = set(item) - {"title", "detail"}
        if unknown:
            raise WorkflowScriptError(f"unknown phase key {sorted(unknown)[0]}")
        title = item.get("title")
        detail = item.get("detail")
        if not isinstance(title, str) or not title.strip():
            raise WorkflowScriptError("phase title must be a non-empty string")
        if len(title) > _MAX_TITLE:
            raise WorkflowScriptError(
                f"phase title must be at most {_MAX_TITLE} characters"
            )
        if detail is not None and not isinstance(detail, str):
            raise WorkflowScriptError("phase detail must be a string")
        if isinstance(detail, str) and len(detail) > _MAX_DETAIL:
            raise WorkflowScriptError(
                f"phase detail must be at most {_MAX_DETAIL} characters"
            )
        phases.append(PhaseSpec(title=title, detail=detail))
    return phases
