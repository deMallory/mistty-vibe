---
name: vibe-upstream-sync
description: Merge a new official Mistral Vibe release into MISTTy so the fork runs on the latest version. Use when Vibe CLI publishes a new version, when official vibe and MISTTy stop talking to each other (initialize rejected, unknown flag), or when the user asks to sync, rebase or update MISTTy onto upstream.
metadata:
  display-name: Vibe Upstream Sync
  short-description: Merge an upstream Vibe release into MISTTy, resolve, verify and ship it
  default-prompt: Use $vibe-upstream-sync to merge the latest official Vibe release into MISTTy.
---

# Vibe Upstream Sync

MISTTy is a fork of Mistral Vibe. The client (`vibe-rs`) and the app server must come from the same tree: official Vibe and MISTTy are not wire-compatible in either direction (3.2.1: our server rejected `--cli-plugins`, theirs rejected our `launchSecret`). The fix is always a merge of the upstream release tag into `main`, never a cherry-pick or a rebase.

The first sync (v3.1.5 to v3.2.1) took about a day with 545 conflicts. Expect hours, mostly in builds and test runs.

## Facts that shape the process

| Fact | Consequence |
| --- | --- |
| Each upstream release is one squashed commit, tagged `vX.Y.Z` on the `upstream` remote | Merge the tag. History stays linear on their side, so `git merge-base main vX.Y.Z` is the last synced release. |
| `m` (`~/.local/bin/mistty`) runs `vibe/cli-rust/target/release/vibe-rs` and the editable `.venv` of the main checkout | Never merge in the main checkout. Changing its branch changes the server code live sessions spawn. |
| The fork rewrote some upstream surfaces (bottom bar, rail, approvals, answer authorship) | Upstream changes to those surfaces need porting, not picking a side |
| `MISTTY.md` lists every upstream file the fork edits, with why | Read the rows for a conflicted file before resolving it. Add rows for new fork edits. |
| Origin carries no upstream tags | CI's gitleaks job pins the last merged upstream release by hash (`ci.yml`, `--log-opts="HEAD --not <sha>"`). Bump it in the same merge. |

## Phase 1: set up

1. `git fetch upstream --tags` and pick the target tag. Read its `CHANGELOG.md` entry.
2. Trial the merge without touching anything: `git merge-tree --write-tree --name-only main vX.Y.Z`, then count conflicts per top-level area. Goldens dominate the count and are regenerated, not resolved.
3. Create the worktree: `git worktree add .worktrees/sync-X.Y.Z -b mty-sync-vibe-X.Y.Z main`. `.worktrees/` must be excluded (`.git/info/exclude`).
4. In the worktree: `git merge --no-commit --no-ff vX.Y.Z`.
5. Start a notes file in the session scratchpad. Record every user decision and every surprise. It feeds the PR description and updates this skill.

## Phase 2: resolve

Resolve area by area. The areas are independent enough to hand to parallel agents (one each for harness, cli-rust, app server and tests, docs), as long as each gets the rules below and the instruction not to stage, commit, reset, stash or checkout. Ask the user only for product decisions; record each one in the notes.

### Rules for every area

- Never `git checkout --theirs <file>` on a file the fork edits: it also discards the fork's hunks that merged cleanly. Resolve per hunk. `git checkout -m <file>` brings the markers back.
- Additive conflicts (both sides add a field, variant, argument, import, `__all__` entry): keep both.
- Upstream renamed or moved something the fork uses: follow upstream, then re-add the fork's parameters at the new home, including call sites that did not conflict.
- Upstream changed a data shape (enum to struct, tuple returns, new helper types): port the fork's logic onto the new shape instead of restoring the old one. Example: `ApprovalOption` became a struct, so the fork's `path_scope` and `grant_ttl_hours` became optional fields.
- Upstream removed something (3.2.1: `SessionLease`, `grant_before_answer`, `agents/install`, the `lean` agent, `/leanstall`): follow the removal and drop the fork code that used it.
- A clean merge is not a working merge. Grep for every upstream call site of a fork-changed signature: in 3.2.1, merged upstream code called `resolve_callback_durable` without the fork's required `answered_by`, a `TypeError` that only shows at runtime.
- Upstream rerouting can silently skip fork metadata. In 3.2.1 the Session API path became the default and answered questions as `client_tool` results, so no journal record named who answered (MTY-1243). Grep every new send path for the fork's fields.
- Two features that overlap (3.2.1: compaction failure reason in both a fork field and upstream's `details.reason`): keep both unless the user says otherwise.
- Docs: upstream moves content between skills (3.2.1 moved CLI-only content to `vibe/plugins/cli/vibe-cli/skills/cli/SKILL.md`). Port the fork's sections to the new home.

### Versions and locks

- `pyproject.toml`, `vibe/__init__.py`, `distribution/zed/extension.toml`, `vibe/cli-rust/Cargo.toml`: take upstream's version in the version hunk only.
- `uv.lock`: take theirs, then `uv lock`.
- `vibe/cli-rust/Cargo.lock`: take theirs, then let cargo re-resolve the fork's dependencies (`cargo check --all-targets --offline`). A conflicted lock blocks every cargo command.
- After upstream drops a dependency, grep fork-only modules for its import (3.2.1: runtime `tomli_w` in `vibe/cli/mistty3_launcher.py`).

### harness/

- `cargo check --all-targets` in `harness/` after resolving. Clean merges break the build there: exhaustive matches missing fork variants (`HarnessCommand::Talk*`), upstream type changes under fork fields, renamed variants, upstream tests calling fork-changed helpers with the old arity.
- When you patch the Python runtime, edit the tracked source under `harness/runtimes/python/` and also copy it into the gitignored staged `mistralai_vibe_local_harness/`. `vibe/app_server/smart_approve/_protected_paths.py` must stay equal to the harness copy; a test checks it.
- Some harness tests need fixtures upstream does not publish (3.2.1: `harness/fixtures/image_source_cases.json`, `harness/core/tests/fixtures/checkpoints/`). Confirm they are absent from the tag before chasing them.

### vibe/cli-rust

- Fork-rewritten surfaces win their layout; port upstream's features into them. Upstream code and tests assume upstream's geometry: grep for a hardcoded 1-row footer (`room()`, navigation rows) and use `bottom_bar::height`.
- Upstream renames ripple into fork-only modules. `cargo check --all-targets --offline` finds them; API changes outside the conflict hunks only show there.
- Key and letter collisions: diff upstream's new bindings and navigation letters against the fork's (Ctrl+P is the fork's command palette; rail letters `o s g t b w p`; footer letters `e i a x m`). Ask the user who wins.
- Upstream behaviour can bypass a fork state machine (3.2.1: questions open by default skipped the fork's 3-state fold). Test the combination.
- Keep both wire additions: the client sends `launchSecret` and `DEFAULT_APP_SERVER_ARGS` keeps upstream's flags.

## Phase 3: goldens

1. Build the release binary first: `cargo build --release --no-default-features --offline` in `vibe/cli-rust` (about 5 minutes with LTO). Never store goldens while cargo builds: load produces wrong goldens.
2. Fix the conflicted scenarios by hand. Then list every upstream-added or upstream-modified scenario that uses SGR mouse coordinates, `screen_rows`, `screen_cursor` or `ROWS`, and shift rows near the bottom by the fork's extra bar rows (2 in 3.2.1). A passing scenario can hide a click that misses its target: check the golden shows the intended effect.
3. Store in about 4 parallel `store_golden.py` shards, then `--lock` once. Re-store load-sensitive scenarios one at a time (tmux probe with a 1s timeout, typeahead, hook notices).
4. Compare golden directories with scenarios: no orphans, none missing (`headless/*` has none by design). Delete `goldens/_live`.
5. Review goldens as text with `uv run python .agents/skills/vibe-upstream-sync/scripts/golden_text.py <svg>...`. Look for blank screens, panics, a clipped bottom bar, and missing fork features (rail, workflows dock, `/talk`, pantry, MISTTy branding).
6. Run the golden suite, then once with `VIBE_REPLAY_JITTER=1` on the rail, navigation, text selection, footer, questions and approvals directories. When a gated scenario hangs, look for an Esc or focus change upstream introduced.

## Phase 4: verify

Everything compares against `main`, not against zero. Run main's side with `uv run --frozen --no-sync` from the main checkout, read-only.

| Check | How |
| --- | --- |
| Python tests | `uv run --no-sync pytest -n 4 --ignore tests/app_server/test_stdio_launch_secret.py` in the worktree (plain `uv run` rebuilds the package mid-run). Run the ignored file alone. Rerun failures at `-n 0`: at high parallelism the 10s timeout gives about 100 false failures. |
| Classify each remaining failure | Fails on main, fails in a pristine tag worktree (outside the repo, its own venv), environmental, flaky under load, or merge-caused. Only the last needs a fix. |
| Test drift | Upstream fakes lack fork keywords (`answered_by`, `expires_at`, `directory`); fork tests that stub `sys.modules` must restore it or they poison the xdist worker; `monkeypatch.undo()` also undoes conftest isolation; new upstream tests that run a real turn go in `_CANNED_COMPLETION_TESTS`. |
| Upstream invariant tests | Treat their failures as findings about the fork: 3.2.1's protected-paths test caught `~/.vibe/grants`, the command-table test caught `/leanstall`, the plugin test caught the `mistty-*` builtins' missing display names. |
| Rust | `cargo test --lib --test units` in `vibe/cli-rust`; `cargo check --all-targets` in `harness/`. |
| pyright | `pyright --outputjson` in both trees; diff errors by file and message. Only new messages count. |
| ruff | `ruff check .` and `ruff format --check .` in both trees; only new findings count. |
| Leftovers | No conflict markers outside goldens (`git grep -nE '^(<<<<<<<|>>>>>>>) '`). |

While unmerged paths exist, a normal commit is impossible. To back up a long merge without touching it:

```sh
export GIT_INDEX_FILE=<scratchpad>/wip.index
git read-tree HEAD && git add -A
git update-ref refs/backup/sync-X.Y.Z-wip "$(git commit-tree "$(git write-tree)" -p HEAD -p MERGE_HEAD -m 'wip(sync): snapshot')"
unset GIT_INDEX_FILE
```

## Phase 5: ship

1. Bump the pinned upstream hash in `.github/workflows/ci.yml` (gitleaks `--log-opts`) to the new tag's commit, or CI scans upstream's history and fails on it.
2. `git add -A`, then commit: `feat: merge upstream Vibe vX.Y.Z so MISTTy runs on the latest release`. The global commit-msg hook skips merge commits.
3. Push the branch. The local leak guard flags upstream's own content (contributor gmail trailers, vendored licenses, Linear links, public OIDC client IDs). Check that every hit is upstream's. Then ask the user before pushing with `--no-verify`; never skip it on your own.
4. `gh pr create --repo deMallory/mistty --base main`. Without `--repo`, gh targets the upstream repo and fails. Describe the decisions, the fixes beyond conflict resolution, the verification table and the known gaps.
5. Wait for the Gitleaks check. Merge with `gh pr merge --merge`, never squash or rebase: `main` must keep the tag as an ancestor (`git merge-base --is-ancestor <tag-sha> origin/main`).
6. Update the local install: `git pull --ff-only` in the main checkout, `uv sync --all-extras`, then `cargo build --release --offline` in `vibe/cli-rust`. First check that no process runs from the main checkout (`ps -eo pid,command | grep cli-mistty/`); if one does, ask the user before changing anything. Then the user restarts `m`.
7. Fold the notes into this skill: new rules, new collisions, the bumped hash. Remove what turned out wrong.

## Decisions on record

| Sync | Decision |
| --- | --- |
| 3.2.1 | Keep both compaction failure reasons. |
| 3.2.1 | `/talk` messages go through upstream's image-source check. |
| 3.2.1 | The `← sessions` hint sits immediately left of the cwd: `MISTTy · ← sessions · ~/cwd`. |
| 3.2.1 | Question answers are journaled with their author on the Session API path too (MTY-1243). |
| 3.2.1 | The Workflows chip keeps `w`; the cwd target uses `m`. Down walks each bar line; Left/Right hop between cwd and context. |
