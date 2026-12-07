"""Decide whether a Vibe tool call edits files, touches a secret, or commits conflict markers.

Ported from the governance gate of the Mistral Vibe 2.x fork (Apache 2.0). That
version parsed shell text with tree-sitter-bash. This one uses a small stdlib
lexer instead, and it fails closed: any syntax it cannot read counts as an edit.
The cost is a few false edits on reads, for example a `$` inside double quotes
or a quoted `==`. The 2.x parser refused those too, so the behavior matches.

A call through a tool this module does not know is never an edit: an MCP tool
or another plugin's tool that writes files passes unseen.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from shell_policy import analyze_shell_command_policy, git_repository_identity

# Qualified 3.1.4 names, plus the names the model calls them by, so a replayed or
# translated call still classifies.
_FILE_WRITERS = frozenset({
    "file_system.write_file",
    "file_system.edit",
    "write_file",
    "edit",
})
_SHELLS = frozenset({"file_system.bash", "bash", "process.start", "process_start"})
# Text written to a live process's stdin: no command the gate can read.
_ALWAYS_MUTATING = frozenset({"process.write", "process_write"})

_SECRET_NAMES = frozenset({
    ".env",
    ".envrc",
    "id_rsa",
    "id_ed25519",
    "id_ecdsa",
    "credentials.json",
})
_SECRET_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".kdbx")
_SECRET_NAME_OK = frozenset({".env.example", ".env.sample", ".env.template"})
_SECRET_IN_COMMAND = re.compile(
    r"(?:^|[\s/\\\"'=])(\.env(?:\.[\w-]+)?|id_rsa|id_ed25519|id_ecdsa|credentials\.json"
    r"|[\w.-]+\.(?:pem|key|p12|pfx|kdbx))(?=$|[\s/\\\"'])",
    re.IGNORECASE,
)

_READ_ONLY = frozenset({
    "ls",
    "cat",
    "pwd",
    "rg",
    "grep",
    "find",
    "head",
    "tail",
    "wc",
    "echo",
    "which",
    "whoami",
    "date",
    "true",
    "false",
    "cd",
    "tree",
    "stat",
    "file",
    "git",
    # Their writing variants (sed -i, sort -o, uniq's output operand) are caught
    # by the option rules, which run for every program here.
    "sed",
    "sort",
    "uniq",
    "tr",
    "cut",
    "jq",
})
_READ_ONLY_GIT = frozenset({"status", "diff", "log", "show", "blame", "rev-parse"})
# git show takes log's options and blame --textconv runs diff drivers.
_GIT_CHECKED_AS = {"show": "log", "blame": "diff"}

# A call that reaches past the session's own worktree. Each name is what a
# refusal names and what one `yes` releases: the remote branch, a commit another
# session may hold, the pull or merge request, the shared stash stack, a live
# worktree, another session's files, and the working tree itself.
SHARED_CLASSES = ("push", "amend", "merge", "stash", "worktree", "checkout", "reset")
_FORCE_PUSH_FLAGS = frozenset({
    "-f",
    "--force",
    "--force-with-lease",
    "--force-if-includes",
})
_SHARED_PUSH_FLAGS = frozenset({
    "--delete",
    "-d",
    "--all",
    "--mirror",
    "--prune",
    "--tags",
})
_PROTECTED_BRANCHES = frozenset({"main", "master"})
_PROTECTED_PREFIXES = ("release/",)
_WORKTREE_SUBCOMMANDS = frozenset({"remove", "rm", "prune", "move"})
# A subcommand that reads the stack shares nothing with another session.
_STASH_READS = frozenset({"list", "show"})
# Programs that run another one, so the class is the command after them.
_COMMAND_WRAPPERS = frozenset({
    "command",
    "env",
    "exec",
    "nohup",
    "sudo",
    "time",
    "xargs",
})
_GIT_OPTIONS_WITH_VALUE = frozenset({
    "-C",
    "-c",
    "--git-dir",
    "--work-tree",
    "--namespace",
})
_RG_EXEC_OPTIONS = frozenset({"--pre", "--hostname-bin"})
_TEST_DIR_NAMES = frozenset({"test", "tests", "__tests__"})

_COMPOUND_WORDS = frozenset({
    "if",
    "then",
    "elif",
    "else",
    "fi",
    "for",
    "while",
    "until",
    "do",
    "done",
    "case",
    "esac",
    "function",
    "select",
    "[[",
    "]]",
    "[",
    "coproc",
})
_CD_COMMANDS = frozenset({"cd", "pushd", "chdir"})
_CD_ARGUMENT_TOKENS = 2
_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*\+?=")
_DISCARD_TARGET = "/dev/null"

_GIT_GLOBAL_OPTS = (
    r"(?:\s+-C\s*\S+|\s+--git-dir[=\s]\S+|\s+--work-tree[=\s]\S+|\s+-c\s+\S+=\S+)*"
)
_COMMIT = re.compile(r"\bgit" + _GIT_GLOBAL_OPTS + r"\s+commit\b")
_MARKER_LINE = re.compile(r"^(?P<file>.+?):\d+: leftover conflict marker\.?$")
_SCAN_TIMEOUT_SECONDS = 10.0


@dataclass(frozen=True)
class ToolCall:
    tool: str
    paths: tuple[Path, ...]
    command: str | None
    cwd: Path
    shell_cwd: Path
    # A custom environment means the command text no longer says what runs.
    overridden: bool = False


def read_call(event: dict[str, Any]) -> ToolCall | None:
    """The call a pre_tool event describes, or None without a project folder."""
    raw_cwd = event.get("cwd")
    if not isinstance(raw_cwd, str) or not raw_cwd:
        return None
    cwd = Path(raw_cwd)
    tool = event.get("tool_name")
    tool_input = event.get("tool_input")
    if not isinstance(tool_input, dict):
        tool_input = {}
    paths = tuple(
        resolve(value.strip(), cwd)
        for key in ("file_path", "path")
        if isinstance(value := tool_input.get(key), str) and value.strip()
    )
    command = tool_input.get("command")
    shell_cwd = tool_input.get("cwd")
    env = tool_input.get("env")
    shell = tool_input.get("shell")
    return ToolCall(
        tool=tool if isinstance(tool, str) else "",
        paths=paths,
        command=command if isinstance(command, str) else None,
        cwd=cwd,
        shell_cwd=resolve(shell_cwd.strip(), cwd)
        if isinstance(shell_cwd, str) and shell_cwd.strip()
        else cwd,
        overridden=bool(env) or bool(shell),
    )


def resolve(path: str, cwd: Path) -> Path:
    candidate = Path(path).expanduser()
    return candidate if candidate.is_absolute() else cwd / candidate


def is_mutation(call: ToolCall) -> bool:
    if call.tool in _ALWAYS_MUTATING or call.tool in _FILE_WRITERS:
        return True
    if call.tool not in _SHELLS:
        return False
    if call.command is None or call.overridden:
        return True
    return shell_mutates(call.command, cwd=call.cwd, shell_cwd=call.shell_cwd)


def shell_mutates(command: str, *, cwd: Path, shell_cwd: Path) -> bool:
    parts, reasons = split_shell(command)
    # Redirects, substitutions and env prefixes all land in reasons, so a write
    # cannot hide behind a read-only program name.
    if parts is None or reasons:
        return True
    possible_cwds = {shell_cwd}
    cwd_unknown = False
    for part in parts:
        try:
            tokens = shlex.split(part)
        except ValueError:
            return True
        if not tokens:
            continue
        if _part_reason(tokens):
            return True
        cwd_unknown = _follow_cd(tokens, possible_cwds) or cwd_unknown
        if command_mutates(tokens):
            return True
        if tokens[0] == "git" and (
            cwd_unknown or not _same_repository(possible_cwds, cwd)
        ):
            return True
    return False


def command_mutates(tokens: list[str]) -> bool:
    if not tokens:
        return False
    # Exact match: `./scripts/cat` runs whatever the repo put there.
    program, args = tokens[0], tokens[1:]
    if program not in _READ_ONLY:
        return True
    if program == "git":
        if not args or args[0] not in _READ_ONLY_GIT:
            return True
        tokens = ["git", _GIT_CHECKED_AS.get(args[0], args[0]), *args[1:]]
    if program == "rg" and any(
        arg.partition("=")[0] in _RG_EXEC_OPTIONS for arg in args
    ):
        return True
    return analyze_shell_command_policy(tokens).requires_approval


def shared_class(call: ToolCall) -> str | None:
    """The shared class a shell call reaches, or None when it stays in the worktree.

    The seven classes reach past the session's own worktree, where another
    session may hold the branch, the worktree or the stash stack, so a session's
    own answer cannot lift them. A command the lexer cannot read has no class:
    it is still a mutation, and the mode gates answer it.
    """
    if call.tool not in _SHELLS or call.command is None or call.overridden:
        return None
    parts, _reasons = split_shell(call.command)
    if parts is None:
        return None
    for part in parts:
        try:
            tokens = shlex.split(part)
        except ValueError:
            continue
        program, args = _program(tokens)
        found = _class_of(program, args)
        if found is not None:
            return found
    return None


def _program(tokens: list[str]) -> tuple[str, list[str]]:
    """The program and its arguments, past `env`, `sudo` and their own options."""
    rest = list(tokens)
    while rest and rest[0] in _COMMAND_WRAPPERS:
        rest = rest[1:]
        while rest and rest[0].startswith("-"):
            rest = rest[1:]
    return (rest[0], rest[1:]) if rest else ("", [])


def _class_of(program: str, args: list[str]) -> str | None:  # noqa: PLR0911
    """The shared class one command runs, or None when it runs none."""
    if program in {"gh", "glab"}:
        pair = ["pr", "merge"] if program == "gh" else ["mr", "merge"]
        return "merge" if args[:2] == pair else None
    if program != "git":
        return None
    rest = _without_git_options(args)
    if not rest:
        return None
    subcommand, tail = rest[0], rest[1:]
    match subcommand:
        case "push":
            return _push_class(tail)
        case "commit":
            return "amend" if "--amend" in tail else None
        case "stash":
            return None if tail and tail[0] in _STASH_READS else "stash"
        case "worktree":
            return "worktree" if tail and tail[0] in _WORKTREE_SUBCOMMANDS else None
        case "checkout":
            return "checkout" if _checkout_takes_paths(tail) else None
        case "restore":
            return "checkout"
        case "reset":
            return "reset" if "--hard" in tail else None
        case "clean":
            return "reset" if _clean_forced(tail) else None
        case _:
            return None


def _without_git_options(args: list[str]) -> list[str]:
    """The arguments past git's global options: `-C dir`, `-c key=value`, `--no-pager`."""
    rest = list(args)
    while rest and rest[0].startswith("-"):
        option, rest = rest[0], rest[1:]
        if option in _GIT_OPTIONS_WITH_VALUE and rest:
            rest = rest[1:]
    return rest


def _push_class(args: list[str]) -> str | None:
    """Whether the push reaches a shared ref: a force, a delete, or a protected branch."""
    for arg in args:
        if arg.startswith("+"):
            return "push"
        if arg.startswith("-"):
            if _force_flag(arg) or arg.partition("=")[0] in _SHARED_PUSH_FLAGS:
                return "push"
            continue
        destination = arg.partition(":")[2] or arg
        destination = destination.removeprefix("refs/heads/").removeprefix("refs/")
        if destination in _PROTECTED_BRANCHES or destination.startswith(
            _PROTECTED_PREFIXES
        ):
            return "push"
    return None


def _force_flag(arg: str) -> bool:
    if arg in _FORCE_PUSH_FLAGS or arg.startswith("--force"):
        return True
    # A cluster of short flags, `-fu`, carries the force of a lone `-f`.
    return not arg.startswith("--") and "f" in arg[1:]


def _checkout_takes_paths(args: list[str]) -> bool:
    """Whether the checkout or restore names a path rather than a branch."""
    if "--" in args:
        return True
    return any(not arg.startswith("-") and _reads_as_path(arg) for arg in args)


def _reads_as_path(word: str) -> bool:
    if word in {".", ".."} or word.startswith(("./", "../", "~", "/")):
        return True
    return "/" in word or "." in word


def _clean_forced(args: list[str]) -> bool:
    return any(
        arg == "--force" or (not arg.startswith("--") and "f" in arg[1:])
        for arg in args
        if arg.startswith("-")
    )


def touches_secret(call: ToolCall) -> bool:
    if any(is_secret(path) for path in call.paths):
        return True
    if call.command is None:
        return False
    return any(
        match.group(1).lower() not in _SECRET_NAME_OK
        for match in _SECRET_IN_COMMAND.finditer(call.command)
    )


def is_secret(path: Path) -> bool:
    name = path.name.lower()
    if name in _SECRET_NAME_OK:
        return False
    if name in _SECRET_NAMES or name.startswith(".env"):
        return True
    return name.endswith(_SECRET_SUFFIXES)


def is_test_path(path: Path) -> bool:
    if any(part.lower() in _TEST_DIR_NAMES for part in path.parts):
        return True
    name = path.name.lower()
    return name.startswith("test_") or name.endswith((
        "_test.py",
        ".test.ts",
        ".spec.ts",
        ".test.js",
        ".spec.js",
    ))


def all_under(paths: tuple[Path, ...], root: Path | None) -> bool:
    if root is None or not paths:
        return False
    base = _real(root)
    return all(_real(path).is_relative_to(base) for path in paths)


def commit_marker_refusal(call: ToolCall) -> str | None:
    """Refuse a `git commit` while the staged content holds conflict markers.

    Git decides what a marker is, through `git diff --cached --check`. Any git
    error fails open: the call then answers to the gates alone.
    """
    if call.command is None or _COMMIT.search(call.command) is None:
        return None
    files = _staged_marker_files(call.shell_cwd)
    if not files:
        return None
    return "Refused: conflict markers are staged in " + ", ".join(files)


def split_shell(command: str) -> tuple[list[str] | None, list[str]]:
    """Cut a command at `|`, `||`, `&&`, `;` and newlines.

    Returns the parts and the reasons the text is not a plain list of commands
    (a redirect to a file, an expansion, a subshell, background `&`). Parts are
    None when a quote never closes.
    """
    parts: list[str] = []
    reasons: list[str] = []
    current: list[str] = []
    i = 0
    n = len(command)
    word_start = True

    while i < n:
        char = command[i]
        if char in "'\"":
            j = _scan_quoted(command, i, current, reasons)
            if j < 0:
                return None, reasons
            i = j
            word_start = False
            continue
        if char == "\\":
            current.append(command[i : i + 2])
            i += 2
            word_start = False
            continue
        if char in "\n;|&<>":
            j = _scan_operator(command, i, parts, current, reasons)
            if j is None:
                # A lone `&` only backgrounds the command: it stays in the part.
                current.append(char)
                word_start = False
                j = i + 1
            else:
                word_start = True
            i = j
            continue
        i, word_start = _scan_word(command, i, current, reasons, word_start)
    parts.append("".join(current))
    return [part for part in parts if part.strip()], reasons


def _scan_quoted(command: str, i: int, current: list[str], reasons: list[str]) -> int:
    """Index just past the quoted span at `i`, or -1 when it never closes."""
    if command[i] == "'":
        end = command.find("'", i + 1)
        if end < 0:
            return -1
    else:
        end = _double_quote_end(command, i, reasons)
        if end >= len(command):
            return -1
    current.append(command[i : end + 1])
    return end + 1


def _double_quote_end(command: str, i: int, reasons: list[str]) -> int:
    """Index of the closing double quote at `i`, or len(command) if none closes."""
    j = i + 1
    n = len(command)
    while j < n and command[j] != '"':
        if command[j] == "\\":
            j += 2
            continue
        if command[j] in "$`":
            reasons.append("expansion")
        j += 1
    return j


def _scan_operator(
    command: str, i: int, parts: list[str], current: list[str], reasons: list[str]
) -> int | None:
    """Cut or expand the separator, background or redirect at `i`.

    Returns the next index, or None for a lone `&`, which stays in the current
    part with the command it backgrounds.
    """
    nxt = command[i + 1 : i + 2]
    if command[i] in "\n;|" or (command[i] == "&" and nxt == "&"):
        parts.append("".join(current))
        current.clear()
        return i + (2 if command[i : i + 2] in {"||", "&&", "|&"} else 1)
    if command[i] == "&":
        if nxt == ">":
            return _redirect(command, i, current, reasons)
        reasons.append("background")
        return None
    if nxt == "(":
        reasons.append("process substitution")
    return _redirect(command, i, current, reasons)


def _scan_word(
    command: str, i: int, current: list[str], reasons: list[str], word_start: bool
) -> tuple[int, bool]:
    """Scan one character at `i` that is no quote, escape or operator.

    Returns the next index and the new word start. A `#` at a word start
    comments out the rest of the line; `{}` is find's placeholder, a plain
    word to bash.
    """
    char = command[i]
    if char == "#" and word_start:
        newline = command.find("\n", i)
        return (len(command) if newline < 0 else newline), word_start
    if command[i : i + 2] == "{}":
        current.append("{}")
        return i + 2, False
    reason = _word_reason(char)
    if reason is not None:
        reasons.append(reason)
    current.append(char)
    return i + 1, char in " \t"


def _word_reason(char: str) -> str | None:
    """Why the character fails the plain-word grammar, if it does."""
    if char in "$`":
        return "expansion"
    if char in "()":
        return "subshell"
    if char in "{}":
        return "brace"
    return None


def _redirect(command: str, i: int, current: list[str], reasons: list[str]) -> int:
    """Read one redirect at `i`; record a reason unless it reaches no file."""
    n = len(command)
    j = i
    while j < n and command[j] in "<>&|":
        j += 1
    operator = command[i:j]
    if operator.startswith("<<"):
        reasons.append("here-document")
        return j
    while j < n and command[j] in " \t":
        j += 1
    k = j
    while k < n and command[k] not in " \t\n;|&<>()":
        k += 1
    target = command[j:k].strip("\"'")
    duplicates = operator in {">&", "<&"} and (target.isdigit() or target == "-")
    if not duplicates and target != _DISCARD_TARGET:
        reasons.append("redirection")
    # A trailing descriptor number (the 2 of `2>`) is part of the redirect.
    while current and current[-1].isdigit():
        current.pop()
    current.append(" ")
    return k


def _part_reason(tokens: list[str]) -> str | None:
    if _ASSIGNMENT.match(tokens[0]):
        return "environment assignment"
    if tokens[0] in _COMPOUND_WORDS:
        return "compound statement"
    for token in tokens:
        # Zsh reads these words as expansions that bash treats as literals.
        if token.startswith("=") or "==" in token or "***" in token:
            return "zsh expansion"
        if token.startswith("~") and token != "~" and not token.startswith("~/"):
            return "named directory"
    return None


def _follow_cd(tokens: list[str], possible_cwds: set[Path]) -> bool:
    """Track where a `cd` can land; True when the gate cannot follow it."""
    if tokens[0] == "popd":
        return len(tokens) != 1
    if tokens[0] not in _CD_COMMANDS:
        return False
    if tokens[0] == "pushd" and len(tokens) == 1:
        return False
    if len(tokens) != _CD_ARGUMENT_TOKENS or tokens[1].startswith("-"):
        return True
    possible_cwds.update(resolve(tokens[1], cwd) for cwd in tuple(possible_cwds))
    return False


def _same_repository(possible_cwds: set[Path], cwd: Path) -> bool:
    # A repository config can make git run programs. Git outside the session's
    # repository counts as a write.
    session = git_repository_identity(cwd)
    return all(git_repository_identity(path) == session for path in possible_cwds)


def _staged_marker_files(cwd: Path) -> list[str]:
    try:
        completed = subprocess.run(
            ["git", "diff", "--cached", "--check"],
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=_SCAN_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    files: list[str] = []
    for line in completed.stdout.splitlines():
        match = _MARKER_LINE.match(line)
        if match is not None and match.group("file") not in files:
            files.append(match.group("file"))
    return files


def _real(path: Path) -> Path:
    try:
        return Path(os.path.realpath(path))
    except OSError:
        return path.absolute()
