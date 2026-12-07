"""Tests for vibe.core.git.statusline parsers (MTY-1255)."""

from __future__ import annotations

from vibe.core.git.statusline import (
    StatusMarkers,
    parse_porcelain,
    parse_shortstat,
    worktree_name,
)

# ---------------------------------------------------------------------------
# parse_porcelain
# ---------------------------------------------------------------------------


class TestParsePorcelain:
    def test_unmodified_file_is_clean(self) -> None:
        markers = parse_porcelain("")
        assert markers == StatusMarkers()

    def test_unstaged_modification(self) -> None:
        # " M" – index clean, working tree modified
        markers = parse_porcelain(" M path/to/file")
        assert markers.unstaged is True
        assert markers.staged is False
        assert markers.conflicts is False
        assert markers.untracked is False

    def test_staged_modification(self) -> None:
        # "M " – staged, working tree clean
        markers = parse_porcelain("M  path/to/file")
        assert markers.staged is True
        assert markers.unstaged is False

    def test_staged_and_unstaged_modification(self) -> None:
        # "MM" – staged and also modified in working tree
        markers = parse_porcelain("MM path/to/file")
        assert markers.staged is True
        assert markers.unstaged is True

    def test_untracked_file(self) -> None:
        markers = parse_porcelain("?? newfile.txt")
        assert markers.untracked is True
        assert markers.staged is False
        assert markers.unstaged is False

    def test_both_deleted_conflict_sets_all_three(self) -> None:
        # "UU" – both modified (conflict) also matches staged and unstaged patterns
        markers = parse_porcelain("UU conflicted.txt")
        assert markers.conflicts is True
        assert markers.staged is True
        assert markers.unstaged is True

    def test_rename_entry_skips_source_path(self) -> None:
        # porcelain -z rename: "R  new\0old"
        output = "R  newname.txt\x00oldname.txt"
        markers = parse_porcelain(output)
        assert markers.staged is True
        # oldname.txt must not be parsed as a second entry
        assert not markers.untracked

    def test_copy_entry_skips_source_path(self) -> None:
        output = "C  copy.txt\x00original.txt"
        markers = parse_porcelain(output)
        assert markers.staged is True

    def test_multiple_entries_accumulated(self) -> None:
        # " M" + "??" via nul separator
        output = " M file1.txt\x00?? file2.txt"
        markers = parse_porcelain(output)
        assert markers.unstaged is True
        assert markers.untracked is True

    def test_dd_conflict_code(self) -> None:
        markers = parse_porcelain("DD both-deleted.txt")
        assert markers.conflicts is True

    def test_au_conflict_code(self) -> None:
        markers = parse_porcelain("AU added-by-us.txt")
        assert markers.conflicts is True

    def test_short_entry_ignored(self) -> None:
        # Entries shorter than 2 chars are skipped without crashing
        markers = parse_porcelain("M")
        assert markers == StatusMarkers()


# ---------------------------------------------------------------------------
# parse_shortstat
# ---------------------------------------------------------------------------


class TestParseShortstat:
    def test_empty_output_returns_zeros(self) -> None:
        assert parse_shortstat("") == (0, 0)

    def test_insertions_only(self) -> None:
        line = " 1 file changed, 3 insertions(+)"
        ins, dels = parse_shortstat(line)
        assert ins == 3
        assert dels == 0

    def test_deletions_only(self) -> None:
        line = " 1 file changed, 2 deletions(-)"
        ins, dels = parse_shortstat(line)
        assert ins == 0
        assert dels == 2

    def test_both_insertions_and_deletions(self) -> None:
        line = " 2 files changed, 5 insertions(+), 1 deletion(-)"
        ins, dels = parse_shortstat(line)
        assert ins == 5
        assert dels == 1

    def test_singular_insertion(self) -> None:
        line = " 1 file changed, 1 insertion(+)"
        ins, dels = parse_shortstat(line)
        assert ins == 1
        assert dels == 0

    def test_singular_deletion(self) -> None:
        line = " 1 file changed, 1 deletion(-)"
        ins, dels = parse_shortstat(line)
        assert ins == 0
        assert dels == 1


# ---------------------------------------------------------------------------
# worktree_name
# ---------------------------------------------------------------------------


class TestWorktreeName:
    def test_dot_git_is_main(self) -> None:
        assert worktree_name(".git") == "main"

    def test_absolute_dot_git_suffix_is_main(self) -> None:
        assert worktree_name("/repo/.git") == "main"

    def test_linked_worktree_in_dot_git_worktrees(self) -> None:
        assert worktree_name("/repo/.git/worktrees/feat") == "feat"

    def test_linked_worktree_in_bare_worktrees(self) -> None:
        # bare repo layout: /r/worktrees/x
        assert worktree_name("/r/worktrees/x") == "x"

    def test_empty_worktree_name_returns_none(self) -> None:
        # trailing slash yields empty name
        assert worktree_name("/repo/.git/worktrees/") is None

    def test_unrecognized_git_dir_returns_none(self) -> None:
        assert worktree_name("/repo/.other") is None

    def test_leading_trailing_whitespace_stripped(self) -> None:
        assert worktree_name("  .git  ") == "main"
