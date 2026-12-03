"""The slash-command registry the app server serves to every client.

The app server serializes ``COMMAND_SPECS`` and ``STATIC_VALUE_LISTS`` into
``input/resources/read`` so no client keeps its own display copy (,
). Each spec carries the command's aliases, its help text and the fixed
value set its first argument slot completes from. Clients still dispatch the
commands themselves; this module owns what they are called and how they read.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

__all__ = [
    "COMMAND_SPECS",
    "STATIC_VALUE_LISTS",
    "CommandArgument",
    "CommandSpec",
    "ValueListName",
]


class ValueListName(StrEnum):
    MCP_SUBCOMMANDS = "mcpSubcommands"
    RAW_MODES = "rawModes"
    GOAL_ACTIONS = "goalActions"


@dataclass(frozen=True)
class CommandArgument:
    name: str
    values: ValueListName
    description: str


@dataclass(frozen=True)
class CommandSpec:
    aliases: frozenset[str]
    description: str
    arguments: tuple[CommandArgument, ...] = field(default=())


def _spec(aliases: list[str], description: str) -> CommandSpec:
    return CommandSpec(aliases=frozenset(aliases), description=description)


COMMAND_SPECS: dict[str, CommandSpec] = {
    "help": _spec(["/help"], "Show help message"),
    "config": _spec(["/config"], "Edit config settings"),
    "model": _spec(["/model"], "Select active model"),
    "thinking": _spec(["/thinking"], "Select thinking level"),
    "reload": _spec(
        ["/reload"], "Reload configuration, agent instructions, and skills from disk"
    ),
    "clear": _spec(
        ["/clear", "/new"],
        "Start a new conversation. Optionally pass a prompt to seed it.",
    ),
    "copy": _spec(["/copy"], "Copy the last agent message to the clipboard"),
    "raw": CommandSpec(
        aliases=frozenset(["/raw"]),
        description="Show agent messages as raw Markdown for easier copying",
        arguments=(
            CommandArgument(
                name="mode", values=ValueListName.RAW_MODES, description="on or off"
            ),
        ),
    ),
    "log": _spec(["/log"], "Show path to current interaction log file"),
    "log-level": _spec(
        ["/log-level"],
        "Change the log level for this session or persist it to config.toml.",
    ),
    "debug": _spec(["/debug"], "Toggle debug console"),
    "stress": _spec(
        ["/stress"],
        "Repeat renderable history entries to load-test rendering. Optional arg: entries (default 100).",
    ),
    "compact": _spec(
        ["/compact"],
        "Compact conversation history by summarizing. Optionally pass instructions to guide the summary",
    ),
    "exit": _spec(["/exit", ":q", ":quit", "exit", "quit"], "Exit the application"),
    "status": _spec(
        ["/status"], "Display agent statistics and model and provider details"
    ),
    "context": _spec(
        ["/context"],
        "Show what fills the context window (system prompt, skills, conversation)",
    ),
    "whoami": _spec(
        ["/whoami"], "Display the Mistral signed-in user, workspace, and plan"
    ),
    "proxy-setup": _spec(
        ["/proxy-setup"], "Configure proxy and SSL certificate settings"
    ),
    "cd": _spec(
        ["/cd"], "Move this session to another folder, keeping the conversation"
    ),
    "resume": _spec(
        ["/resume", "/continue"], "Open the Sessions page to resume a saved session"
    ),
    "sessions": _spec(
        ["/sessions"],
        "Open the Sessions page: every session, grouped by project (or press ← on an empty prompt)",
    ),
    "storage": _spec(
        ["/storage"], "See how much disk Vibe uses and archive or delete old sessions"
    ),
    "rename": _spec(["/rename"], "Rename the current session"),
    "goal": CommandSpec(
        aliases=frozenset(["/goal"]),
        description="Set or view a goal Vibe keeps working on",
        arguments=(
            CommandArgument(
                name="action",
                values=ValueListName.GOAL_ACTIONS,
                description="edit, pause, resume, clear, or a free-text objective",
            ),
        ),
    ),
    "pr": _spec(["/pr"], "Show this session's pull requests and merge requests"),
    "mcp": CommandSpec(
        aliases=frozenset(["/mcp", "/connectors"]),
        description="Display available MCP servers and connectors. Pass a name to list tools; subcommands: add <url> [--transport http|streamable-http], status, login <alias>, logout <alias>",
        arguments=(
            CommandArgument(
                name="subcommand",
                values=ValueListName.MCP_SUBCOMMANDS,
                description="add <url>, status, login <alias>, logout <alias>",
            ),
        ),
    ),
    "plugins": _spec(["/plugins"], "Display the plugins this session is running"),
    "reload-plugins": _spec(
        ["/reload-plugins"], "Re-pin this session's plugins and report what changed"
    ),
    "skills": _spec(["/skills"], "Browse and manage skills"),
    "trusted-folders": _spec(
        ["/trusted-folders"],
        "Browse trusted and untrusted folders, toggle or forget one",
    ),
    "voice": _spec(["/voice"], "Configure voice settings"),
    "agent": _spec(["/agent"], "List agents, or switch the session to one"),
    "leanstall": _spec(["/leanstall"], "Install the Lean 4 agent (leanstral)"),
    "unleanstall": _spec(["/unleanstall"], "Uninstall the Lean 4 agent"),
    "rewind": _spec(["/rewind"], "Rewind to a previous message (or press Esc twice)"),
    "branch": _spec(
        ["/branch", "/fork"],
        "Fork the current conversation into a new resumable session, leaving this session unchanged. Resume the copy with `vibe --resume <id>`.",
    ),
    "retry": _spec(
        ["/retry"],
        "Retry a failed or interrupted response; optionally pass additional instructions",
    ),
    "talk": _spec(
        ["/talk"],
        "Hold the running turn at its next tool boundary and talk to it; resume releases the hold",
    ),
    "loop": _spec(
        ["/loop"], "Manage scheduled loops, or schedule one: /loop [schedule] [prompt]"
    ),
    "data-retention": _spec(["/data-retention"], "Show data retention information"),
    "release-notes": _spec(
        ["/release-notes", "/whatsnew"],
        "Browse the release notes of every Vibe version",
    ),
    "theme": _spec(["/theme"], "Select theme"),
    "paste-image": _spec(
        ["/paste-image"], "Paste an image from the OS clipboard into the prompt"
    ),
}

STATIC_VALUE_LISTS: dict[ValueListName, tuple[str, ...]] = {
    ValueListName.MCP_SUBCOMMANDS: ("add", "status", "login", "logout"),
    ValueListName.RAW_MODES: ("on", "off"),
    ValueListName.GOAL_ACTIONS: ("edit", "pause", "resume", "clear"),
}
