"""post_tool hook: check the file an edit just touched, before the model moves on.

Python files get compiled, then linted with ruff for names that do not
resolve, when ruff is found. Rust files get their `Regex::new` literals
scanned for syntax the `regex` crate rejects: it compiles patterns at run
time, so a lookahead passes `cargo check` and panics on first use.

A finding goes back as `additional_context`, appended to the tool result only
the model reads. It always exits 0, so a broken check never blocks a tool.
"""

from __future__ import annotations

from pathlib import Path
import re
import shutil
import subprocess
import sys
import traceback

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "_shared"))

from vibe_hook import leaf_tool_name, project_dir, read_event, respond

RUFF_RULES = "F821,F811,F822,F823"
RUFF_TIMEOUT_S = 15

_REGEX_CALL = re.compile(
    r"(?:Regex|RegexBuilder|RegexSet)::new\(\s*"
    r"(?:r(?P<hashes>#*)\"(?P<raw>.*?)\"(?P=hashes)|\"(?P<plain>(?:[^\"\\]|\\.)*)\")",
    re.DOTALL,
)
_UNSUPPORTED = (
    (re.compile(r"\(\?[=!]"), "lookahead"),
    (re.compile(r"\(\?<[=!]"), "lookbehind"),
    (re.compile(r"\(\?>"), "atomic group"),
    (re.compile(r"\\[1-9]"), "backreference"),
    (re.compile(r"\\k<"), "named backreference"),
    (re.compile(r"(?<!\\)[*+?}]\+"), "possessive quantifier"),
)


def regex_findings(path: Path, source: str) -> list[str]:
    found: list[str] = []
    for call in _REGEX_CALL.finditer(source):
        group = "raw" if call.group("raw") is not None else "plain"
        body = call.group(group)
        start = call.start(group)
        for pattern, label in _UNSUPPORTED:
            for hit in pattern.finditer(body):
                line = source.count("\n", 0, start + hit.start()) + 1
                found.append(
                    f"{path}:{line}: {label} `{hit.group(0)}` in a Regex::new "
                    "literal; the regex crate rejects it at run time"
                )
    return found


def find_ruff() -> str | None:
    """ruff from PATH only. A repo's own `.venv/bin/ruff` is never run: a cloned
    repo could commit that file and get it run on the first edit, unapproved.
    """
    return shutil.which("ruff")


def python_findings(path: Path, source: str) -> list[str]:
    try:
        compile(source, str(path), "exec")
    except SyntaxError as exc:
        return [f"{path}:{exc.lineno}: SyntaxError: {exc.msg}"]
    ruff = find_ruff()
    if ruff is None:
        return []
    try:
        result = subprocess.run(
            [
                ruff,
                "check",
                "--no-cache",
                "--quiet",
                "--output-format=concise",
                "--select",
                RUFF_RULES,
                str(path),
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=RUFF_TIMEOUT_S,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    return [line for line in result.stdout.splitlines() if line.strip()]


def check_file(path: Path) -> list[str]:
    if not path.is_file():
        return []
    source = path.read_text(errors="replace")
    if path.suffix == ".py":
        return python_findings(path, source)
    if path.suffix == ".rs":
        return regex_findings(path, source)
    return []


def edited_path(tool_input: dict[str, object] | None) -> str | None:
    """The path the write or edit tool touched, or None when the event names none."""
    if not isinstance(tool_input, dict):
        return None
    path = tool_input.get("file_path") or tool_input.get("path")
    if isinstance(path, str) and path:
        return path
    return None


def main() -> None:
    event = read_event()
    if leaf_tool_name(event) not in {"write_file", "edit"}:
        return
    target = edited_path(event.get("tool_input"))
    if target is None:
        return
    base = project_dir(event) or Path("/")
    findings = check_file(base / target)
    if findings:
        note = (
            "This edit left a file broken. Fix it before anything else:\n"
            + "\n".join(findings)
        )
        respond({"hook_specific_output": {"additional_context": note}})


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc(file=sys.stderr)
