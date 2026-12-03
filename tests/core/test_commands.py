"""vibe/core/commands.py: the fixed slash-command argument value lists."""

from __future__ import annotations

from pathlib import Path
import re

from vibe.core.commands import COMMAND_SPECS, STATIC_VALUE_LISTS, ValueListName

_REPO_ROOT = Path(__file__).resolve().parents[2]
_COMMANDS_RS = _REPO_ROOT / "vibe" / "cli-rust" / "src" / "commands" / "commands.rs"

# The body is tempered so a cmd(...) without .args cannot borrow the next
# command's .args(...) slot.
_CMD_WITH_ARGS = re.compile(
    r'cmd\(\s*&\[(?P<aliases>[^\]]*)\](?P<body>(?:(?!cmd\().)*?)\.args\("(?P<args>[^"]*)"\)',
    re.DOTALL,
)
_CMD_ALIASES = re.compile(r"cmd\(\s*&\[(?P<aliases>[^\]]*)\]")


def _aliases(raw: str) -> list[str]:
    return re.findall(r'"([^"]+)"', raw)


def _fixed_argument_set(args: str) -> set[str] | None:
    """The fixed value set of an ``.args("...")`` slot, when it is one.

    Optional free-text slots (``[name]``) and ``<placeholder>`` spans drop out;
    what remains is a fixed set when it is pipe-separated single words, as in
    ``[on|off]`` or ``add | status | login | logout``.
    """
    without_placeholders = re.sub(r"<[^>]*>", "", args)
    without_free_text = re.sub(r"\[[^\]|]*\]", "", without_placeholders)
    if "|" not in without_free_text:
        return None
    words = {part.strip(" []") for part in without_free_text.split("|")}
    words.discard("")
    if len(words) >= 2 and all(
        re.fullmatch(r"[a-z][a-z0-9-]*", word) for word in words
    ):
        return words
    return None


def test_static_value_lists_hold_the_fixed_sets() -> None:
    assert STATIC_VALUE_LISTS[ValueListName.MCP_SUBCOMMANDS] == (
        "add",
        "status",
        "login",
        "logout",
    )
    assert STATIC_VALUE_LISTS[ValueListName.RAW_MODES] == ("on", "off")
    assert STATIC_VALUE_LISTS[ValueListName.GOAL_ACTIONS] == (
        "edit",
        "pause",
        "resume",
        "clear",
    )


def test_every_spec_argument_names_a_declared_value_list() -> None:
    assert COMMAND_SPECS
    for spec in COMMAND_SPECS.values():
        assert spec.aliases
        for argument in spec.arguments:
            assert argument.values in STATIC_VALUE_LISTS


def test_every_command_spec_carries_a_description() -> None:
    assert COMMAND_SPECS
    for name, spec in COMMAND_SPECS.items():
        assert spec.description.strip(), f"{name} carries no description"


def test_input_command_spec_serializes_its_description() -> None:
    from vibe.app_server.protocol import InputCommandSpec

    spec = InputCommandSpec(aliases=["/help"], description="Show help message")
    payload = spec.model_dump()
    assert payload["aliases"] == ["/help"]
    assert payload["description"] == "Show help message"
    legacy = InputCommandSpec.model_validate({"aliases": ["/help"]})
    assert legacy.description == ""


def test_rust_command_table_and_core_specs_do_not_drift() -> None:
    """The Rust table owns dispatch; vibe/core owns what clients display.

    Every fixed-set ``.args(...)`` slot in ``commands.rs`` must have a matching
    spec here, and every spec alias must be a command the Rust table declares.
    """
    source = _COMMANDS_RS.read_text(encoding="utf-8")
    rust_sets: dict[str, set[str]] = {}
    for match in _CMD_WITH_ARGS.finditer(source):
        aliases = _aliases(match.group("aliases"))
        fixed = _fixed_argument_set(match.group("args"))
        if aliases and fixed is not None:
            rust_sets[aliases[0]] = fixed
    assert rust_sets == {
        "/mcp": {"add", "status", "login", "logout"},
        "/raw": {"on", "off"},
        "/goal": {"edit", "pause", "resume", "clear"},
    }
    spec_by_alias = {
        alias: spec for spec in COMMAND_SPECS.values() for alias in spec.aliases
    }
    for command, values in rust_sets.items():
        assert command in spec_by_alias, (
            f"{command} has a fixed argument set in commands.rs "
            "but no spec in vibe/core/commands.py"
        )
        listed = {
            value
            for argument in spec_by_alias[command].arguments
            for value in STATIC_VALUE_LISTS[argument.values]
        }
        assert listed == values, (
            f"{command}: commands.rs offers {sorted(values)}, "
            f"the spec lists {sorted(listed)}"
        )
    rust_aliases = {
        alias
        for match in _CMD_ALIASES.finditer(source)
        for alias in _aliases(match.group("aliases"))
    }
    for alias in spec_by_alias:
        assert alias in rust_aliases, (
            f"the spec names {alias}, which commands.rs does not declare"
        )
