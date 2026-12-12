"""Git landings: commands that rewrite or merge history other people may hold.

``git commit --amend`` replaces the last commit, so anyone who already pulled it
keeps a commit that no longer exists. ``gh pr merge`` and ``glab mr merge`` land
a branch on the remote at once, outside the review the user may still be
reading. Each is asked about whatever the classifier or an allowlist entry says,
and none may be remembered: an allowlist entry says the wording of a command is
fine, not that this landing is.

Only a command that is itself one of these is read, with the same parse the
permission rules use. A wrapper, a runner and a nested shell are not read, and
everything else returns ``None``.
"""

from __future__ import annotations

from mistralai_vibe_local_harness.vibe._permissions import GitHold
from vibe.app_server._git_hold import _name, _subcommand
from vibe.core.tools.builtins._shell_permission_analysis import (
    analyze_shell_command,
    shell_arguments,
)

_AMEND_REASON = "Amending the last commit is always asked about."
_PULL_REQUEST_REASON = "Merging a pull request is always asked about."
_MERGE_REQUEST_REASON = "Merging a merge request is always asked about."
# The value-taking global options of ``gh`` and ``glab``, skipped the way
# ``_subcommand`` skips git's own, so ``gh -R owner/repo pr merge`` still lands.
_FORGE_OPTIONS_WITH_VALUE = frozenset({"-R", "--repo", "--hostname"})
_FORGE_MERGES = {
    "gh": ("pr", _PULL_REQUEST_REASON),
    "glab": ("mr", _MERGE_REQUEST_REASON),
}


def landing_hold(command: str) -> GitHold | None:
    """The hold for the landing ``command`` runs, or ``None``."""
    for part in analyze_shell_command(command).command_parts:
        hold = _part_hold(shell_arguments(part))
        if hold is not None:
            return hold
    return None


def _part_hold(tokens: list[str]) -> GitHold | None:
    if not tokens:
        return None
    call = _subcommand(tokens)
    if call is not None and call[0] == "commit" and "--amend" in tokens:
        return GitHold(reason=_AMEND_REASON)
    merge = _merge(tokens)
    return GitHold(reason=merge) if merge is not None else None


def _merge(tokens: list[str]) -> str | None:
    """The reason ``gh pr merge`` or ``glab mr merge`` lands a branch, if it does."""
    merges = _FORGE_MERGES.get(_name(tokens[0]))
    if merges is None:
        return None
    group, reason = merges
    index = 1
    while index < len(tokens) and tokens[index].startswith("-"):
        index += 2 if tokens[index] in _FORGE_OPTIONS_WITH_VALUE else 1
    words = [token.casefold() for token in tokens[index : index + 2]]
    return reason if words == [group, "merge"] else None


__all__ = ["landing_hold"]
