---
name: vibe-github-audit
description: Audits a list of GitHub repos against Mistty's current features and categorizes them by domain, with a now, later or useless verdict per repo; use it when comparing external repos to what Mistty already has.
metadata:
  display-name: Vibe GitHub Audit
  short-description: Audit external GitHub repos against Mistty by domain
  default-prompt: Use $vibe-github-audit to audit a repo list against Mistty's features.
---

# Vibe GitHub Audit

External repos are worth adopting only against a named Mistty feature or gap. This method audits a list of GitHub repos, categorizes them by domain (not by relevance: the report's sections are domains, the verdict is a column), and writes a report a maintainer can act on. The Starlark workflow `.vibe/workflows/github-audit.star` runs Ground, Method, Research, Refute, Report and Critique on Mistty's workflow runner (ADR 0018).

The workflow creates the researching methodology itself: the Method phase derives the domain taxonomy and the verdict rubric from a fresh inventory of the Mistty codebase, per run. Nothing about a specific repo list is hardcoded in the script, so the same workflow audits any links file without an edit.

## The contract

- Coverage: every URL in the input appears in the report exactly once. A repo whose page cannot be fetched lands in an `unclassified` domain with a to-check entry, never dropped.
- One domain per repo. When two domains fit, the methodology's tie-break decides and the runner-up is named in the entry.
- The verdict rubric: `now` maps to a Mistty feature or gap that exists today; `later` maps to a planned direction an ADR names; `useless` has no overlap with any Mistty surface. `unknown` means nothing was fetched.
- Evidence: every verdict names what the repo page shows and the Mistty path or ADR id it maps to. What a page cannot settle becomes a to-check entry with what would settle it, never an assertion.
- One skeptic per domain tries to break each verdict, then one repair round, without a second refute.

## Run github-audit

From a Mistty session, with the `workflow` tool. The project catalog finds the script by name. Run `validate` with the same args first.

```
workflow(action="start", name="github-audit", args={
  "date": "YYYY-MM-DD", "repoRoot": "<repo>", "workDir": "<scratch dir>",
  "reposFile": "<repo>/github-links.md"})
```

From Claude Code, `workflow.js` runs the same workflow with the Workflow tool:

```
Workflow({ scriptPath: "<repo>/.agents/skills/vibe-github-audit/workflow.js", args: {
  date: "YYYY-MM-DD", repoRoot: "<repo>", workDir: "<scratch dir>",
  reposFile: "<repo>/github-links.md" } })
```

| Argument | Role |
|---|---|
| `date` | required, `YYYY-MM-DD`. A workflow has no clock. |
| `repoRoot` | required, the Mistty checkout the audit compares against. |
| `workDir` | required, a scratch directory outside the repo for `methodology.md` and `repos-audit.json`. |
| `repos` | GitHub repo URLs. When absent, `reposFile` is read instead. |
| `reposFile` | a file holding one bare GitHub repo URL per line, `github-links.md` by convention. One of `repos` or `reposFile` must be present: the repo list is never guessed. |
| `outPath` | report path. Default `<repoRoot>/docs/research/anthropic-repos-audit.md`. |

It writes the report (`outPath`), `<workDir>/methodology.md` (the derived methodology) and `<workDir>/repos-audit.json` (the structured results, for later re-runs). Count about `4 + repos + domains` agents, plus one per repaired entry: for 28 repos over roughly 8 domains, about 40. The default `agent_budget` of 128 holds about 50 repos even when every entry is repaired; raise it for a longer list.

A run returns per-repo verdict lines, the to-check entries and at most 8 critic gaps. Act on the `now` verdicts only after the report is approved. When the inventory or the methodology child fails, or the list holds no GitHub URL, the run completes early with `status: "failed"` and the reason in `error`.

## Children

Every child runs on the session's model. Each gets only the tools its `capability_mode` grants:

| Child | Mode | Why |
|---|---|---|
| `ground:repos`, `critique` | `read-only` | read a file |
| `ground:mistty` | `execute` | `git rev-parse` and `ls` |
| `method`, `report:doc`, `report:sidecar` | `read-write` | write `methodology.md`, the report, the sidecar |
| `research:*`, `refute:*` | `all` | `web_fetch` exists only in `all` |

## Extending it

To audit a different list, pass another `reposFile` or `repos` array; the taxonomy re-derives per run. To re-audit one repo, pass it alone in `repos`: the sidecar of the earlier run holds the previous verdicts to diff against.
