"""The deterministic matchers the rules file names.

Every matcher sees the normalized tool leaf, the tool input and the event
context, and answers a plain yes/no. None of them ever returns matched text:
a secret token is reported as its prefix kind only, so no reason string and
no audit line can carry a secret.
"""

from __future__ import annotations

import os
import re
import shlex
from typing import Any

PANE_INDEX = re.compile(r"^%\d+$")
# tmux subcommands that write into a pane or the prefix buffer.
TMUX_WRITE_SUBCOMMANDS = frozenset({
    "send-keys",
    "paste-buffer",
    "send-prefix",
    "load-buffer",
    "set-buffer",
})
# tmux global flags that take a separate value, so the subcommand scan can
# step over them.
TMUX_GLOBAL_FLAGS_WITH_VALUE = frozenset({"-f", "-L", "-S", "-u", "-v"})
# Longest operators first, so "1>>/x" matches "1>>" and not "1>".
REDIRS = ("&>>", "1>>", "2>>", ">>", "&>", "1>", "2>", ">")
WRITE_LAST_ARG = frozenset({"cp", "mv", "install", "rsync", "scp", "ln"})
READER_BASENAMES = frozenset({
    "cat",
    "source",
    ".",
    "grep",
    "less",
    "more",
    "head",
    "tail",
    "zcat",
})
TOKEN_PREFIXES = ("sk-", "ghp_", "github_pat_", "mstrl_", "tvly-")


def shlex_tokens(command: object) -> list[str]:
    """The command split into words, or [] when it is not one clean command."""
    if not isinstance(command, str) or not command.strip():
        return []
    try:
        return shlex.split(command, posix=True)
    except ValueError:
        return []


def resolve_path(raw: object, cwd: str) -> str | None:
    """One tool-input path as an absolute normalized path, or None.

    Expands ~ and $TMPDIR, joins relative paths onto the event's cwd (never
    the process cwd), and normalizes, so ~/../../tmp collapses onto /tmp.
    """
    if not isinstance(raw, str) or not raw:
        return None
    expanded = os.path.expandvars(os.path.expanduser(raw))
    if not os.path.isabs(expanded):
        expanded = os.path.join(cwd or os.sep, expanded)
    return os.path.normpath(expanded)


def under_os_tmp(path: str) -> bool:
    """Whether a normalized absolute path is OS /tmp itself or under it."""
    return path in {"/tmp", "/private/tmp"} or path.startswith((
        "/tmp/",
        "/private/tmp/",
    ))


def pane_index_target(command: object) -> bool:
    """K1 shell half: a tmux write subcommand whose -t target is a pane index."""
    tokens = shlex_tokens(command)
    if not tokens or os.path.basename(tokens[0]) != "tmux":
        return False
    rest = tokens[1:]
    index = 0
    while index < len(rest) and rest[index].startswith("-"):
        flag = rest[index]
        if flag in TMUX_GLOBAL_FLAGS_WITH_VALUE and "=" not in flag:
            index += 2
        else:
            index += 1
    if index >= len(rest):
        return False
    subcommand = rest[index]
    if subcommand not in TMUX_WRITE_SUBCOMMANDS:
        return False
    args = rest[index + 1 :]
    position = 0
    while position < len(args):
        arg = args[position]
        target: str | None = None
        if arg in {"-t", "--target"}:
            if position + 1 < len(args):
                target = args[position + 1]
            position += 2
        elif arg.startswith("--target="):
            target = arg.split("=", 1)[1]
            position += 1
        elif arg.startswith("-t") and len(arg) > 2:  # noqa: PLR2004
            target = arg[2:]
            position += 1
        else:
            position += 1
        if target is not None and PANE_INDEX.match(target):
            return True
    return False


def send_target_is_pane_index(tool_input: dict[str, Any]) -> bool:
    """K1 session half: send_to_session aimed at a %NN id."""
    target = tool_input.get("session_id")
    return isinstance(target, str) and bool(PANE_INDEX.match(target))


def file_write_path(tool_input: dict[str, Any]) -> object:
    """The target path of write_file (`path`) or edit (`file_path`)."""
    return tool_input.get("path", tool_input.get("file_path"))


def file_write_hits_os_tmp(tool_input: dict[str, Any], cwd: str) -> bool:
    """K2 file half: write_file or edit whose path resolves under OS /tmp."""
    path = resolve_path(file_write_path(tool_input), cwd)
    return path is not None and under_os_tmp(path)


def shell_writes_to_os_tmp(  # noqa: PLR0911, PLR0912 - one arm per write shape
    command: object, cwd: str
) -> bool:
    """K2 shell half: a redirection, tee, copy-style destination, mkdir or
    bare mktemp that lands under OS /tmp. Reads from /tmp never match.
    """
    tokens = shlex_tokens(command)
    if not tokens:
        return False
    base = os.path.basename(tokens[0])
    for position, token in enumerate(tokens):
        target: str | None = None
        for redir in REDIRS:
            if token == redir and position + 1 < len(tokens):
                target = tokens[position + 1]
                break
            if token.startswith(redir) and len(token) > len(redir):
                target = token[len(redir) :]
                break
        if target is not None:
            resolved = resolve_path(target, cwd)
            if resolved is not None and under_os_tmp(resolved):
                return True
    args = tokens[1:]
    if base == "tee":
        for arg in args:
            if arg.startswith("-"):
                continue
            resolved = resolve_path(arg, cwd)
            if resolved is not None and under_os_tmp(resolved):
                return True
    elif base in WRITE_LAST_ARG:
        if args:
            resolved = resolve_path(args[-1], cwd)
            if resolved is not None and under_os_tmp(resolved):
                return True
    elif base == "mkdir":
        for arg in args:
            if arg.startswith("-"):
                continue
            resolved = resolve_path(arg, cwd)
            if resolved is not None and under_os_tmp(resolved):
                return True
    elif base == "mktemp":
        pinned = False
        position = 0
        while position < len(args):
            arg = args[position]
            if arg in {"-p", "--tmpdir"}:
                if position + 1 < len(args):
                    resolved = resolve_path(args[position + 1], cwd)
                    pinned = resolved is not None and not under_os_tmp(resolved)
                position += 2
                continue
            if arg.startswith("--tmpdir="):
                resolved = resolve_path(arg.split("=", 1)[1], cwd)
                pinned = resolved is not None and not under_os_tmp(resolved)
            position += 1
        if not pinned:
            return True
    return False


def references_secrets_file(command: object, secrets_file: str) -> bool:
    """A shell command that reads or sources the secrets file."""
    tokens = shlex_tokens(command)
    if not tokens:
        return False
    wanted = os.path.basename(os.path.expanduser(secrets_file))
    mentioned = any(
        os.path.basename(os.path.expanduser(tok)) == wanted for tok in tokens
    )
    if not mentioned:
        return False
    return os.path.basename(tokens[0]) in READER_BASENAMES or "source" in tokens


def file_read_hits_secrets_file(
    tool_input: dict[str, Any], cwd: str, secrets_file: str
) -> bool:
    """read_file or grep aimed at the secrets file."""
    wanted = os.path.normpath(os.path.expanduser(secrets_file))
    for key in ("path", "file"):
        resolved = resolve_path(tool_input.get(key), cwd)
        if resolved is not None and os.path.normpath(resolved) == wanted:
            return True
    return False


def secret_token_kind(value: object, prefixes: list[str], body_min: int) -> str | None:
    """The prefix kind when a string carries a token literal, else None.

    Only the kind is returned, never the matched text, so callers cannot leak
    the value into a reason or an audit line.
    """
    if not isinstance(value, str):
        return None
    for prefix in prefixes:
        start = 0
        while True:
            found = value.find(prefix, start)
            if found < 0:
                break
            body = value[found + len(prefix) :]
            run = re.match(r"[A-Za-z0-9_\-]+", body)
            if run is not None and len(run.group(0)) >= body_min:
                return prefix
            start = found + 1
    return None


def scan_tool_input_for_token(
    tool_input: dict[str, Any], prefixes: list[str], body_min: int
) -> str | None:
    """The first token-prefix kind found anywhere in the tool input."""
    stack: list[object] = [tool_input]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
        else:
            kind = secret_token_kind(node, prefixes, body_min)
            if kind is not None:
                return kind
    return None


def banned_model_name(value: object, banned_patterns: list[str]) -> bool:
    """K7: a model string that names a GLM or a local model."""
    if not isinstance(value, str) or not value:
        return False
    lowered = value.lower()
    return any(pattern.lower() in lowered for pattern in banned_patterns)


def model_field_in(tool_input: dict[str, Any]) -> object:
    """The explicit `model` field of a spawn or dispatch, when present."""
    return tool_input.get("model")


def text_has_network_error(text: object, patterns: list[str]) -> bool:
    """K6: the failure text carries a DNS or network error marker."""
    if not isinstance(text, str):
        return False
    return any(pattern in text for pattern in patterns)


def command_runs_gh(command: object) -> bool:
    """Whether a shell command invokes gh."""
    tokens = shlex_tokens(command)
    return any(os.path.basename(tok) == "gh" for tok in tokens)
