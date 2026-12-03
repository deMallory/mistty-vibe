---
name: ci-supply-chain
description: Git workflow, CI/GitHub Actions, and supply-chain pinning rules. Use when changing CI pipelines, GitHub Actions, dependency pinning, container images, pre-commit hooks, git workflow, or external binary downloads.
---

# CI and Supply Chain

Conventions for git workflow, CI configuration, and supply-chain security.

## Git

- Never use `git commit --amend`, `git push --force`, or `git push --force-with-lease` on a pushed branch.
- Always create new commits and push with a plain `git push`.
- Reconciling with the upstream of the current branch (push rejected because `origin/<current-branch>` advanced): rebase the current branch onto its upstream. Do not merge the upstream branch into the current one; never force-push.
- Reconciling with the base branch (such as `origin/main`) once the PR is open: merge the base branch into the current branch. Do not rebase: it rewrites pushed history and needs a force-push.
- If pre-commit hooks need the project's environment (a type checker that resolves third-party imports), run git through the project's runner, such as `uv run git commit`.
- After every merge into `main`, clean the merged branch everywhere: delete the local branch, delete its remote counterpart, run `git fetch --prune`, and remove every worktree still holding it (`git worktree list`). Clean up once the merge is visible on `main`, never while the PR is still open, and never a branch another session still works in.
- Create worktrees inside the repository, in a gitignored folder. Worktrees scattered outside the clone break tools that assume one tree per repo and leave stale copies behind.

## Pull requests

- Title format: `type(scope): lowercase description`, Conventional-Commits style. No issue key in the title; the issue goes in the PR body and the branch name.
- Branch name: follow the repo's pattern, often the one the issue tracker proposes (`<user>/<issue-key>-<kebab-case-slug>`).
- Before naming a PR, list the repo's merged titles (`gh pr list --state merged`) and follow the same pattern.

## CI / GitHub Actions

- Pin every `uses:` to a full commit SHA with an exact version comment: `uses: owner/action@<commit-sha> # vX.Y.Z`.
- Resolve to the commit, not the annotated-tag object: take the `refs/tags/vX^{}` line from `git ls-remote --tags`, or `gh api repos/<owner>/<repo>/git/refs/tags/<tag> --jq .object` peeled to a commit. Check with `git cat-file -t <sha>`: it must print `commit`, not `tag`. Never pin a moving major tag (`v9`).

## Supply-chain pinning

Every external input to the build, CI, or install path is pinned to an immutable identifier, never a mutable tag or an unverified download. Add a human-readable comment next to each pin.

- Container images: reference by `@sha256:<digest>`, never a bare tag (`:latest`, `:8`). Resolve the digest from the registry's `Docker-Content-Digest` header (`curl -sI -H 'Accept: application/vnd.oci.image.index.v1+json' <registry>/v2/<repo>/manifests/<tag>`). When the image lives inside a JSON matrix string, document the tag-to-digest mapping in an adjacent comment.
- pre-commit hooks (`.pre-commit-config.yaml`): pin every `rev:` to a full commit SHA with a `# vX.Y.Z` comment. Run `pre-commit autoupdate --freeze` to refresh, and resolve to the peeled commit ref (`refs/tags/vX^{}`), not the annotated-tag object, as for `uses:` above.
- Build-system deps (`pyproject.toml` `[build-system] requires`): pin each one, such as `hatchling`, to an exact `==` version. They run during source builds and the lock file does not cover them.
- External binary downloads: never pipe an unverified download straight into `tar` or `sh`. Download to a temp file, verify `sha256sum -c` against a known-good hash keyed by version (and arch when relevant), then extract. Hard-fail when no hash is registered for the requested version and arch, so a bump forces updating the hash.

## Startup cost budgets

If CI gates cold-start cost (module count, import time), verify, do not bump. An overshoot is a regression to investigate: a lazy import, a dropped dependency, a deferred import. Widen the budget only for a deliberate, PR-justified increase, and set it to the observed count plus about 10% headroom, never the exact count.
