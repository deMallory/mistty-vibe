"""The stdlib schema subset against the schemas a real builtin ships.

deep-research.star builds three output schemas in Starlark (plan, research,
verdict) and hands each to agent() or parallel(). The rows here execute the
real script with stub host builtins, capture every output_schema the script
passes, and run each through parse_output_schema and conform_output: the
subset validator must accept the annotations deep-research uses and judge
the array length bounds, not merely ignore them.

Run from the repo root: uv run --no-sync pytest vibe/plugins/builtins/mistty-workflows
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
BUILTINS = PLUGIN / "builtins"
sys.path.insert(0, str(PLUGIN / "lib"))

from schema import conform_output, parse_output_schema  # noqa: E402
from signals import WorkflowScriptError  # noqa: E402
from starlark import BuiltinFunction, exec_file, to_value  # noqa: E402
from values import as_json  # noqa: E402


def _run_deep_research() -> tuple[list[dict], object]:
    """Execute the builtin script with stub builtins; return its schemas and result.

    The eval lib wraps any exception a builtin raises into EvalError, so the
    stub complete() records and returns instead of raising; deep-research.star
    calls complete() as its last statement, so execution ends right after.
    """
    schemas: list[dict] = []
    seen: set[str] = set()
    state = {"parallel_calls": 0, "result": None}

    def capture(schema: object) -> None:
        if schema is None:
            return
        encoded = json.dumps(as_json(schema), sort_keys=True)
        if encoded not in seen:
            seen.add(encoded)
            schemas.append(as_json(schema))

    def agent(prompt, opts=None, **_ignored) -> Any:  # noqa: ANN001, ANN002, ANN003
        options = as_json(opts) or {}
        capture(options.get("output_schema"))
        return to_value({"success": True, "output": {"questions": ["first", "second"]}})

    def parallel(jobs) -> Any:  # noqa: ANN001
        state["parallel_calls"] += 1
        results = []
        for job in as_json(jobs):
            capture(job.get("output_schema"))
            if state["parallel_calls"] == 1:  # the researchers
                output = {
                    "claims": [
                        {
                            "claim": "a claim",
                            "evidence": "quoted evidence",
                            "source_title": "the source",
                            "source_locator": "https://example.invalid/a",
                            "confidence": "high",
                        }
                    ],
                    "uncertainties": [],
                }
            else:  # the verifiers
                output = {
                    "verdicts": [
                        {
                            "claim_id": "claim-0",
                            "supported": True,
                            "reason": "reopened and confirmed",
                            "evidence": "quoted evidence",
                            "source_title": "the source",
                            "source_locator": "https://example.invalid/a",
                        }
                    ]
                }
            results.append({"success": True, "output": output})
        return to_value(results)

    def complete(value) -> None:  # noqa: ANN001
        state["result"] = as_json(value)

    def json_encode(value) -> str:  # noqa: ANN001
        return json.dumps(as_json(value))

    bindings = {
        "agent": BuiltinFunction("agent", agent),
        "parallel": BuiltinFunction("parallel", parallel),
        "phase": BuiltinFunction("phase", lambda *_: None),
        "log": BuiltinFunction("log", lambda *_: None),
        "complete": BuiltinFunction("complete", complete),
        "json_encode": BuiltinFunction("json_encode", json_encode),
        "args": to_value({"query": "what do the tests cover"}),
    }
    source = (BUILTINS / "deep-research.star").read_text(encoding="utf-8")
    exec_file(source, filename="deep-research.star", predeclared=bindings)
    assert state["result"] is not None, "deep-research.star ended without complete()"
    return schemas, state["result"]


class BuiltinSchemas(unittest.TestCase):
    """The validator must read what deep-research.star actually writes."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.schemas, cls.result = _run_deep_research()

    def test_the_script_ran_and_handed_over_three_schemas(self) -> None:
        self.assertEqual(len(self.schemas), 3)
        self.assertIsInstance(self.result, dict)
        self.assertIn("report", self.result)

    def test_every_builtin_schema_parses(self) -> None:
        for schema in self.schemas:
            self.assertIs(parse_output_schema(schema), schema)

    def test_maxItems_and_minItems_are_judged_not_ignored(self) -> None:
        probes = 0
        for schema in self.schemas:
            for name, sub in schema.get("properties", {}).items():
                matched, _ = conform_output(
                    {**_stub_value(schema), name: ["x"] * 99}, schema
                )
                self.assertFalse(
                    matched, f"a 99-row {name} must fail every schema it is in"
                )
                if "maxItems" in sub:
                    probes += 1
                    _, detail = conform_output(
                        {**_stub_value(schema), name: ["x"] * (sub["maxItems"] + 1)},
                        schema,
                    )
                    self.assertIn("maxItems", detail)
                if "minItems" in sub:
                    probes += 1
                    _, detail = conform_output(
                        {**_stub_value(schema), name: []}, schema
                    )
                    self.assertIn("minItems", detail)
        self.assertGreater(probes, 0)


def _stub_value(schema: dict) -> object:
    """A minimal value that satisfies every part of ``schema`` except length bounds."""
    kind = schema.get("type")
    if kind == "object":
        properties = schema.get("properties", {})
        base = {name: _stub_value(sub) for name, sub in properties.items()}
        for name in schema.get("required", []):
            if name not in base:
                base[name] = _stub_value(properties.get(name, {"type": "string"}))
        return base
    if kind == "array":
        return []
    if kind in {"integer", "number"}:
        return 0
    if kind == "boolean":
        return False
    if kind == "null":
        return None
    return ""


class SubsetValidator(unittest.TestCase):
    """The subset rules themselves, on both sides of the fix."""

    def test_description_and_title_are_ignored_annotations(self) -> None:
        schema = {
            "type": "object",
            "title": "a report",
            "description": "what the object holds",
            "properties": {
                "items": {
                    "type": "array",
                    "description": "the rows",
                    "items": {"type": "string"},
                }
            },
        }
        self.assertIs(parse_output_schema(schema), schema)
        matched, value = conform_output({"items": ["a"]}, schema)
        self.assertTrue(matched)
        self.assertEqual(value, {"items": ["a"]})

    def test_array_length_bounds_are_refused_as_a_schema_error(self) -> None:
        with self.assertRaises(WorkflowScriptError):
            parse_output_schema({"type": "array", "maxItems": True})
        with self.assertRaises(WorkflowScriptError):
            parse_output_schema({"type": "array", "minItems": -1})

    def test_a_conforming_output_passes_and_a_too_long_one_fails(self) -> None:
        schema = {
            "type": "object",
            "properties": {
                "questions": {"type": "array", "maxItems": 2, "minItems": 1}
            },
            "required": ["questions"],
        }
        matched, _ = conform_output({"questions": ["a", "b"]}, schema)
        self.assertTrue(matched)
        matched, detail = conform_output({"questions": ["a", "b", "c"]}, schema)
        self.assertFalse(matched)
        self.assertIn("maxItems", detail)
        matched, detail = conform_output({"questions": []}, schema)
        self.assertFalse(matched)
        self.assertIn("minItems", detail)

    def test_unknown_keywords_still_fail_closed(self) -> None:
        with self.assertRaises(WorkflowScriptError):
            parse_output_schema({"type": "object", "patternProperties": {}})


if __name__ == "__main__":
    unittest.main()
