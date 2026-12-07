export const meta = {
  name: 'github-audit',
  description: 'Audit a list of GitHub repos against Mistty current features: derive the domain taxonomy and the verdict rubric from the codebase, research every repo, refute, and write a domain-categorized report',
  whenToUse: 'Compare external GitHub repos against current Mistty features and categorize them by domain. Use when auditing a links file or an ad-hoc repo list.',
  phases: [
    { title: 'Ground', detail: 'the repo list from args or the links file; Mistty feature surfaces from AGENTS.md, the ADR titles and the package trees' },
    { title: 'Method', detail: 'one architect derives the domain taxonomy and the now, later, useless rubric, and writes methodology.md' },
    { title: 'Research', detail: 'one researcher per repo: fetch the page, pick one domain, name the Mistty counterpart, verdict with evidence' },
    { title: 'Refute', detail: 'group by domain, one skeptic per domain tries to break each verdict, one repair round' },
    { title: 'Report', detail: 'the audit report, one section per domain, plus a JSON sidecar' },
    { title: 'Critique', detail: 'a critic looks for missing repos, double classification and unsupported verdicts' },
  ],
}

// ---------------------------------------------------------------------------
// args = { date, repoRoot, workDir, repos?, reposFile?, outPath? }
//   date      required, a workflow has no clock
//   repoRoot  the Mistty checkout the audit compares against
//   workDir   scratch directory outside the repo for methodology.md and the sidecar
//   repos     [GitHub repo URLs], or reposFile with one URL per line
//   outPath   report path, default <repoRoot>/docs/research/anthropic-repos-audit.md
// The repo list is never guessed: no repos and no reposFile is an error before
// any agent spawns. Nothing about a specific repo list is hardcoded here.
// ---------------------------------------------------------------------------
const cfg = 'string' === typeof args ? JSON.parse(args) : (args || {})
if (!cfg.date || !cfg.repoRoot || !cfg.workDir) {
  throw new Error('args.date, args.repoRoot and args.workDir are required')
}
if (!(Array.isArray(cfg.repos) && cfg.repos.length) && !cfg.reposFile) {
  throw new Error('args.repos or args.reposFile is required, and neither is present: no repo list, no run')
}
const REPO = cfg.repoRoot.replace(/\/$/, '')
const WORK = cfg.workDir.replace(/\/$/, '')
const OUT = cfg.outPath || `${REPO}/docs/research/anthropic-repos-audit.md`
const METHOD = `${WORK}/methodology.md`
const SIDECAR = `${WORK}/repos-audit.json`

const RULES = `
RULES (non-negotiable):
1. The method is ${METHOD}. Where this prompt and the method disagree, the method wins and you say so.
2. Categorize by domain: the report's sections are domains. The verdict (now, later, useless) is a column inside a domain, never a section.
3. Evidence: a verdict names what the repo page shows and the Mistty path or ADR id it maps to. A page is fetched in this run or the entry says it was not.
4. What a page cannot settle is not asserted. It becomes a to-check entry with what would settle it.
5. A repo lands in exactly one domain. When two fit, the method's tie-break decides and the runner-up is named in the entry.
6. English, short sentences, no emoji, no em dash.
`

const S = { type: 'string' }
const B = { type: 'boolean' }
const arr = items => ({ type: 'array', items })
const obj = (props, required) => ({ type: 'object', required: required || Object.keys(props), properties: props })
const TO_CHECK = arr(obj({ believed: S, whyUnprovable: S, whatWouldSettle: S }))
const compact = x => JSON.stringify(x)

const REPOS_SCHEMA = obj({ urls: arr(S) })
const INVENTORY_SCHEMA = obj({
  commit: S,
  domains: arr(obj({ key: S, name: S, misttyPaths: arr(S), summary: S })),
  notes: arr(S),
})
const METHOD_SCHEMA = obj({
  taxonomy: arr(obj({ key: S, name: S, misttyAnchor: S, guide: S })),
  rubric: obj({ now: S, later: S, useless: S }),
  tieBreak: S,
})
const RESEARCH_SCHEMA = obj({
  repo: S, domain: S, whatItIs: S, tech: S, activity: S, license: S,
  misttyCounterpart: S,
  verdict: { type: 'string', enum: ['now', 'later', 'useless', 'unknown'] },
  reason: S, evidence: S, fetched: B, toCheck: TO_CHECK,
})
const REFUTE_SCHEMA = obj({ verdicts: arr(obj({ repo: S, upheld: B, problems: S, fix: S })), uncovered: arr(S) })
const GAPS_SCHEMA = obj({ gaps: arr(obj({ what: S, where: S, why: S })) })

const URL_RE = /https:\/\/github\.com\/[\w.-]+\/[\w.-]+/
const label = u => String(u).replace(/^https:\/\/github\.com\//, '').replace('/', ':')

// ---------------------------------------------------------------------------
// Ground: the repo list and the Mistty feature inventory, in parallel.
// ---------------------------------------------------------------------------
const hasRepos = Array.isArray(cfg.repos) && cfg.repos.length > 0
const [loaded, inv] = await parallel([
  hasRepos ? async () => ({ urls: cfg.repos }) : () => agent(
`${RULES}
Read ${cfg.reposFile}. Return every GitHub repo URL it holds, bare, in file order, one per array item. Nothing else. Return via StructuredOutput.`,
    { label: 'ground:repos', phase: 'Ground', schema: REPOS_SCHEMA, model: 'haiku', agentType: 'Explore' }),
  () => agent(
`${RULES}
Inventory Mistty feature surfaces in ${REPO} for an external-repos audit. Note HEAD: git -C ${REPO} rev-parse --short HEAD.
Read ${REPO}/AGENTS.md (the layout section and the ADR table), the ADR file names under ${REPO}/docs/adr/, and the package trees of vibe/core, vibe/app_server, vibe/cli, vibe/cli-rust, vibe/acp and vibe/setup.
Return domains: key (a short slug), name, misttyPaths (anchor paths or ADR ids), summary (one line: what Mistty has there). Prefer grep -n and ls over whole-file reads. Return via StructuredOutput.`,
    { label: 'ground:mistty', phase: 'Ground', schema: INVENTORY_SCHEMA, model: 'sonnet', effort: 'medium', agentType: 'Explore' }),
])
if (!inv) throw new Error('the Mistty inventory is missing: no methodology can be derived')
const rawUrls = hasRepos ? cfg.repos : (loaded ? loaded.urls : [])
const urls = [...new Set(rawUrls.map(u => {
  const m = URL_RE.exec(String(u).trim())
  return m ? m[0] : null
}).filter(Boolean))]
if (!urls.length) {
  throw new Error(`no GitHub repo URL found in ${hasRepos ? 'args.repos' : cfg.reposFile}`)
}
log(`${urls.length} repos to audit`)

// ---------------------------------------------------------------------------
// Method: the researching methodology. The taxonomy is derived here per run,
// never hardcoded, so a different links file needs no edit to this script.
// ---------------------------------------------------------------------------
const method = await agent(
`${RULES}
Mistty inventory at ${inv.commit} (JSON): ${compact(inv)}
The Mistty checkout is ${REPO}: read its ADRs there, not in your working directory.
You design the researching methodology for auditing external GitHub repos against Mistty, and write it to ${METHOD}. The methodology owns:
- taxonomy: the domains the audited repos are categorized by, derived from the inventory. Each: key, name, misttyAnchor (the path or ADR id it leans on), guide (one line: which repos land here). Add an overflow domain only when the inventory cannot cover what a repo list plausibly holds, and anchor it to the Mistty surface it fails to overlap.
- rubric: one sentence each for now (maps to a Mistty feature or gap that exists today), later (maps to a planned direction an ADR names), useless (no overlap with any Mistty surface).
- tieBreak: one sentence: when a repo fits two domains, which wins.
Then write the same, in prose a researcher can follow, to ${METHOD}. Return via StructuredOutput.`,
  // No agentType: this child writes methodology.md, and Plan has no Write tool.
  { label: 'method', phase: 'Method', schema: METHOD_SCHEMA, model: 'opus', effort: 'high' })
if (!method) throw new Error('the methodology is missing: nothing to research against')
const taxonomyLine = compact(method.taxonomy.map(t => ({ key: t.key, name: t.name, guide: t.guide })))

// ---------------------------------------------------------------------------
// Research: one researcher per repo. A failed fetch or a null agent lands the
// repo in unclassified with a to-check entry, never dropped.
// ---------------------------------------------------------------------------
async function researchRepo(u, hint) {
  const res = await agent(
`${RULES}
Repo: ${u}
${hint ? `A skeptic rejected the earlier entry on this repo. Problems: ${hint.problems} Fix: ${hint.fix} Re-fetch and return the corrected entry.` : ''}
Load WebFetch with ToolSearch ("select:WebFetch"). Fetch ${u} and its README when linked.
Taxonomy (JSON): ${taxonomyLine}
Rubric (JSON): ${compact(method.rubric)} Tie-break: ${method.tieBreak}
Mistty inventory for the counterpart (JSON): ${compact(inv)}
- domain: exactly one taxonomy key. When the page did not load, domain is unclassified and fetched is false.
- misttyCounterpart: the closest Mistty feature, a path or an ADR id from the inventory.
- verdict: now, later or useless by the rubric; unknown when nothing was fetched.
- reason: one sentence. evidence: what the page shows that supports it.
Return via StructuredOutput.`,
    { label: `research:${label(u)}${hint ? ':repair' : ''}`, phase: hint ? 'Refute' : 'Research', schema: RESEARCH_SCHEMA, model: 'sonnet', effort: 'medium' })
  return res ? { ...res, repo: u } : {
    repo: u, domain: 'unclassified', whatItIs: '', tech: '', activity: '', license: '',
    misttyCounterpart: '', verdict: 'unknown', reason: 'the researcher returned nothing',
    evidence: '', fetched: false,
    toCheck: [{ believed: `${u} was researched`, whyUnprovable: 'the researcher agent failed', whatWouldSettle: `fetch ${u} and audit it again` }],
  }
}

const results = await parallel(urls.map(u => () => researchRepo(u)))

// ---------------------------------------------------------------------------
// Refute: group by domain in code, one skeptic per domain, one repair round.
// ---------------------------------------------------------------------------
const byDomain = new Map()
for (const r of results) {
  if (!byDomain.has(r.domain)) byDomain.set(r.domain, [])
  byDomain.get(r.domain).push(r)
}
const domainKeys = [...byDomain.keys()]
const skepticResults = await parallel(domainKeys.map(d => async () => {
  const group = byDomain.get(d)
  const v = await agent(
`${RULES}
You are a skeptic. Domain ${d}, ${group.length} repos.
Taxonomy (JSON): ${taxonomyLine}
Rubric (JSON): ${compact(method.rubric)} Tie-break: ${method.tieBreak}
Entries (JSON): ${compact(group)}
Load WebFetch with ToolSearch ("select:WebFetch"). Spot-check a page only where you doubt it. Try to break each entry:
- a domain the taxonomy does not define, or another domain fits better against the tie-break;
- a misttyCounterpart Mistty does not have: grep ${REPO} where a path is named;
- a verdict without evidence, or against the rubric;
- the same repo in two domains.
upheld=false only for a wrong entry, not for style. fix: one or two sentences. Return via StructuredOutput.`,
    { label: `refute:${d}`, phase: 'Refute', schema: REFUTE_SCHEMA, model: 'sonnet', effort: 'medium', agentType: 'Explore' })
  if (!v) log(`${d}: no refute verdict, its entries are unverified`)
  return v
}))
const repairJobs = []
for (let i = 0; i < domainKeys.length; i++) {
  const v = skepticResults[i]
  if (!v) continue
  for (const u of v.uncovered) log(`${domainKeys[i]}: uncovered: ${u}`)
  for (const verdict of v.verdicts) {
    if (verdict.upheld) continue
    const entry = byDomain.get(domainKeys[i]).find(r => r.repo === verdict.repo)
    if (entry) repairJobs.push({ entry, problems: verdict.problems, fix: verdict.fix })
  }
}
const repaired = repairJobs.length
  ? await parallel(repairJobs.map(j => () => researchRepo(j.entry.repo, j)))
  : []
log(`${repairJobs.length} entr${repairJobs.length === 1 ? 'y' : 'ies'} rejected, repaired once without a second refute`)
const byRepo = new Map(results.map(r => [r.repo, r]))
for (const r of repaired) if (r) byRepo.set(r.repo, r)
const merged = urls.map(u => byRepo.get(u))
if (merged.some(r => !r)) throw new Error('coverage broke: an audited repo vanished from the results')

// ---------------------------------------------------------------------------
// Report: the document in code, so every audited repo lands in it exactly once;
// an agent only writes it to disk.
// ---------------------------------------------------------------------------
phase('Report')
const sidecarText = JSON.stringify({ date: cfg.date, commit: inv.commit, taxonomy: method.taxonomy, rubric: method.rubric, repos: merged }, null, 2)
// Counted and gathered in code: the writer copies them instead of recounting
// the data or inventing a Refute section it was never given.
const counts = { now: 0, later: 0, useless: 0, unknown: 0 }
for (const r of merged) counts[r.verdict] = (counts[r.verdict] || 0) + 1
const refuteLog = domainKeys.map((d, i) => ({
  domain: d,
  verified: Boolean(skepticResults[i]),
  rejected: repairJobs.filter(j => j.entry.domain === d).map(j => ({ repo: j.entry.repo, problems: j.problems, fix: j.fix, after: byRepo.get(j.entry.repo).domain + ' ' + byRepo.get(j.entry.repo).verdict })),
  uncovered: skepticResults[i] ? skepticResults[i].uncovered : [],
}))
const [reportPath] = await parallel([
  () => agent(
`${RULES}
Write ${OUT}. Match the header style of ${REPO}/docs/research/rust-migration-plan.md: "# External repos audit", then **Date:** ${cfg.date}, **Question:** "which of the audited GitHub repos are useful to Mistty now, later, or not at all, by domain?", **Method:** "the github-audit workflow (.agents/skills/vibe-github-audit/workflow.js)".
Verdict counts, computed in code, copy them as is: ${compact(counts)}
Sections: "## Methodology" (the taxonomy and rubric below, at most ten lines, and a link to ${METHOD}); one "## <domain>" section per domain, ordered by repo count then name, except unclassified which comes last; each domain a table with columns repo, what it is, Mistty counterpart, verdict, evidence; then "## To check"; then "## Refute" (per domain from the refute log: whether a skeptic verified it, each rejected entry with its problem and what the repair changed it to, and uncovered gaps).
Taxonomy (JSON): ${compact(method.taxonomy)}
Rubric (JSON): ${compact(method.rubric)} Tie-break: ${method.tieBreak}
Refute log (JSON): ${compact(refuteLog)}
Every audited repo appears exactly once. Data (JSON): ${compact(merged)}
Return the path written.`,
    { label: 'report:doc', phase: 'Report', model: 'sonnet', effort: 'medium' }),
  () => agent(
`Write the text between the BEGIN and END lines to ${SIDECAR} with the Write tool, exactly, changing no character. Create the directory if needed. Return the path.
BEGIN
${sidecarText}END`,
    { label: 'report:sidecar', phase: 'Report', model: 'haiku' }),
])

phase('Critique')
const critic = await agent(
`${RULES}
Read ${OUT}. The audited list: ${compact(urls)}.
Find what is missing or wrong, at most 8 points, worst first:
- an audited URL absent from the report, or a repo in two sections;
- a verdict without a Mistty path or ADR id as its comparison point;
- a domain the methodology does not define, or two domains overlapping;
- a methodology rule the report skipped.
Before reporting, check it is not already handled. what, where, why. Return via StructuredOutput.`,
  { label: 'critique', phase: 'Critique', schema: GAPS_SCHEMA, model: 'sonnet', effort: 'medium', agentType: 'Explore' })

const domainSummary = domainKeys.map(d => `${d} ${byDomain.get(d).length}`)
return {
  date: cfg.date,
  repos: urls.length,
  domains: domainSummary,
  verdicts: counts,
  entries: merged.map(r => `${r.repo} ${r.domain} ${r.verdict}`),
  toCheck: merged.flatMap(r => r.toCheck.map(c => `${r.repo}: ${c.believed}`)),
  report: reportPath || OUT,
  sidecar: SIDECAR,
  methodology: METHOD,
  gaps: critic ? critic.gaps : [],
  next: `Read ${OUT}. Act on the now verdicts only after approval.`,
}
