"""Tests for GitRepo.working_tree_status's status options (MTY-1255)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from git import Git, Repo
import pytest

from vibe.core.git.repo import GitRepo
from vibe.core.trusted_folders import TrustedFoldersManager

IGNORE_SUBMODULES = "--ignore-submodules=all"


def _init_repo(root: Path) -> Repo:
    repo = Repo.init(root, initial_branch="main", allow_unsafe_options=True)
    repo.config_writer().set_value("user", "name", "Tester").release()
    repo.config_writer().set_value("user", "email", "t@example.com").release()
    (root / "file.txt").write_text("hello\n")
    repo.index.add(["file.txt"])
    repo.index.commit("initial")
    return repo


def _record_commands(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Every git command GitPython runs, as its argument list."""
    recorded: list[list[str]] = []
    execute = Git.execute

    def recording(self: Git, command: Any, **kwargs: Any) -> Any:
        recorded.append([str(arg) for arg in command])
        return execute(self, command, **kwargs)

    monkeypatch.setattr(Git, "execute", recording)
    return recorded


def _status_and_diff_calls(recorded: list[list[str]]) -> list[list[str]]:
    return [call for call in recorded if "status" in call or "diff" in call]


def test_an_untrusted_repo_s_status_and_diff_calls_ignore_submodules(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "repo"
    _init_repo(root)
    store = TrustedFoldersManager.from_decisions({"trusted": [], "untrusted": []})
    recorded = _record_commands(monkeypatch)

    with GitRepo.open(root, trust_store=store) as repo:
        repo.working_tree_status()

    # One status and two diff calls, each carrying the submodule guard.
    calls = _status_and_diff_calls(recorded)
    assert len(calls) == 3
    assert all(IGNORE_SUBMODULES in call for call in calls)


def test_a_trusted_repo_s_status_and_diff_calls_stay_plain(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "repo"
    _init_repo(root)
    store = TrustedFoldersManager.from_decisions({
        "trusted": [str(root.resolve())],
        "untrusted": [],
    })
    recorded = _record_commands(monkeypatch)

    with GitRepo.open(root, trust_store=store) as repo:
        repo.working_tree_status()

    calls = _status_and_diff_calls(recorded)
    assert len(calls) == 3
    assert all(IGNORE_SUBMODULES not in call for call in calls)
