export const meta = {
  name: 'rust-methodology',
  description: 'Source Rust idioms, patterns and smells, distill them into harness/core standards and a Python-to-Rust migration method, then apply the method to the migration moves',
  whenToUse: 'Rebuild the vibe-rust-core and vibe-rust-migration skills from their sources, or plan Python-to-Rust moves with through=apply. See README.md next to this script.',
  phases: [
    { title: 'Source', detail: 'Haiku readers fetch each page and extract candidate rules' },
    { title: 'Ground', detail: 'explorers map the Rust core, the Python decisions and the existing standards' },
    { title: 'Distill', detail: 'one architect per theme merges rules and applies the inclusion test' },
    { title: 'Verify', detail: 'per theme, a code skeptic opens each cited line and a source skeptic re-reads each MUST rule' },
    { title: 'Author', detail: 'clippy counts, the two skills and the sources page' },
    { title: 'Review', detail: 'a critic looks for what is missing, a fixer applies what holds' },
    { title: 'Apply', detail: 'with through=apply only: the rust-migrate workflow plans each move' },
  ],
}

// ---------------------------------------------------------------------------
// args = { date, repoRoot, workDir?, through?, moves?, projectId?, maxDepth?, styleRef?, dmSkills? }
//   date      'YYYY-MM-DD', required: a workflow has no clock
//   repoRoot  absolute path of the mistty checkout the skills are written into
//   workDir   scratch directory outside the repo; required with through=apply (the Linear TOML lands there)
//   through   'standards' (default) stops after Review; 'apply' then runs rust-migrate
//   moves     with through=apply: ids from MOVES below, or move objects (see rust-migrate)
//   projectId Linear project id written at the top of the TOML
// Nothing in a Source to Review prompt reads through, moves or projectId, so a
// resume with through=apply replays the standards from cache.
// ---------------------------------------------------------------------------
const cfg = 'string' === typeof args ? JSON.parse(args) : (args || {})
if (!cfg.date || !cfg.repoRoot) throw new Error('args.date (YYYY-MM-DD) and args.repoRoot are required')
const REPO = cfg.repoRoot.replace(/\/$/, '')
const THROUGH = cfg.through || 'standards'
const TOOLS = `${REPO}/.agents/skills/vibe-rust-methodology`
const CORE = `${REPO}/.agents/skills/vibe-rust-core`
const MIG = `${REPO}/.agents/skills/vibe-rust-migration`
const SOURCES_DOC = `${REPO}/docs/research/rust-standards-sources.md`
const PY = 'harness/runtimes/python/python/mistralai_vibe_local_harness'
const STYLE_REF = cfg.styleRef || '<user>/mty-102-crystallize-the-grok-build-audit-into-adrs-and-a-vibe-rs'
// Unset, the dm-claude skills are named for the Skill tool instead of read by path.
const DM = cfg.dmSkills || ''

// The moves of MTY-200. Paths are leads from the audit, every agent re-reads them.
const MOVES = [
  { id: 'MTY-202', title: 'Decide tool permissions in the Rust core', labels: ['refactor', 'app-server'], python: ['vibe/_local_actions.py:1060-1142 _gate_tool_call'], rust: ['harness/core/src/core/features/permissions/', 'harness/core/src/core/features.rs:6-7 (built only under cfg(test))'], keep: 'showing the approval prompt and calling the smart-approve classifier' },
  { id: 'MTY-203', title: 'Own the turn queue in the Rust core', labels: ['refactor', 'app-server'], python: ['vibe/_turn_queue.py SessionTurnQueue', 'vibe/_session.py:246'], rust: ['harness/core/src/core/turn/'], keep: 'forwarding queue requests and reading the active turn id', blockedBy: ['MTY-183', 'MTY-184'] },
  { id: 'MTY-204', title: 'Match hooks to tools in the Rust core', labels: ['refactor', 'app-server'], python: ['vibe/_hook_matcher.py', 'vibe/_local_actions.py:836-919 hook result merge'], rust: ['harness/core/src/core/hooks/'], keep: 'running each hook command and returning its raw result' },
  { id: 'MTY-205', title: 'Run interrupt and abort through the Rust core', labels: ['refactor', 'app-server'], python: ['vibe/_session.py:1298-1350 interrupt_turn'], rust: ['harness/core/src/core/turn/'], keep: 'cancelling the I/O tasks Rust names', blockedBy: ['MTY-184'] },
  { id: 'MTY-206', title: 'Build the session projection in the Rust core', labels: ['perf', 'app-server'], python: ['vibe/_projection.py'], rust: ['harness/core/src/core/session/'], keep: 'everything until a benchmark shows the cost', measureFirst: true },
  { id: 'MTY-207', title: 'Encode the session journal and digests in Rust', labels: ['perf', 'app-server'], python: ['vibe/_storage.py:3122 canonical_json', 'vibe/_storage.py:3172 digests'], rust: ['harness/core/src/core/checkpoint/'], keep: 'writing and fsyncing the bytes', measureFirst: true },
  { id: 'MTY-208', title: 'Run the subagent lifecycle in the Rust core', labels: ['refactor', 'app-server'], python: ['vibe/_subagents/_controller.py SubagentController'], rust: ['harness/core/src/core/features/subagents/'], keep: 'starting and stopping the child runtime' },
  { id: 'MTY-209', title: 'Track background process state in the Rust core', labels: ['refactor', 'app-server'], python: ['vibe/_processes/_manager.py', 'vibe/_process_actions.py'], rust: ['harness/core/src/core/features/background_processes/'], keep: 'spawning processes, reading pipes, sending signals' },
]

const THEMES = [
  { key: 'types', prefix: 'TY', scope: 'newtypes, enums over bools and strings, typestate, constructors, Default, From and TryFrom, privacy, non_exhaustive, pattern matching and exhaustiveness' },
  { key: 'state', prefix: 'SM', scope: 'state machines, sans-IO cores, actions and effects, command and event enums, state pattern versus enum, fold and visitor, memento and snapshots' },
  { key: 'errors', prefix: 'ER', scope: 'Result and error types, panics, unwrap and expect, assertions, degrading safely' },
  { key: 'ownership', prefix: 'OW', scope: 'borrowing, clone, mem::take and replace, Rc and RefCell, iterators, closures, collections, allocation cost' },
  { key: 'api', prefix: 'AP', scope: 'module layout, visibility, traits and generics versus dyn, strategy, composition, naming, docs' },
  { key: 'boundary', prefix: 'BD', scope: 'the pyo3 binding, FFI, serde wire contracts and version skew, unsafe containment' },
  { key: 'quality', prefix: 'QA', scope: 'unit, characterization and contract tests, lints, clippy, rustfmt, CI' },
]
const THEME_KEYS = THEMES.map(t => t.key)
const THEME_LINE = THEMES.map(t => `- ${t.key}: ${t.scope}`).join('\n')

// Injected in every prompt that judges. They are the method.
const RULES = `
RULES (non-negotiable):
1. Scope: the Rust sans-IO core in harness/core (state machine, step protocol, features) and its pyo3 binding (harness/core/src/python_binding.rs). The Python runtime under ${PY}/vibe/ counts only as migration source. vibe/cli-rust is out of scope: the vibe-rust-style skill covers it.
2. Inclusion test: a rule exists only if it cites a source url read in this run AND names where it applies in our code: a path:line in harness/core, or a Python decision that a move (MTY-202 to MTY-209) will port. A rule with nowhere to apply is dropped. We write the standard this core needs, not a Rust textbook.
3. Evidence: a fact about code is a path:line you opened in this run. Never a doc, an earlier audit or another agent's claim.
4. What neither code nor source can show (a speed-up, a runtime frequency, a lint's false positives) is not asserted. It becomes a to-check entry with what would settle it.
5. Sources: the Rust reference, book, style guide and API guidelines, Clippy, rustc and Cargo docs, pyo3 docs, rust-unofficial/patterns, refactoring.guru Rust examples, fadeevab/design-patterns-rust, corrode.dev, acalustra.com, effective-rust.com, firezone.dev. Nothing else.
6. English, short sentences, no emoji, no em dash, no " -- " used as a dash.
`
// Readers only extract; the inclusion test runs later, so they get the short version.
const READER = 'You read Rust guidance for a standard covering a sans-IO Rust core (a state machine that never does I/O) and its pyo3 binding to Python. Keep everything the page states, even if general: a later stage filters by fit. English, no emoji, no em dash.'
const STYLE = 'Style: sentences under 20 words. Cite rules by id (TY-01). Links as [title](url). Code paths as path:line in backticks. Rust sketches obey the standard itself: no unwrap or expect outside tests, no indexing, no wildcard arm on our own enums. Stay within each file\'s line cap: cut repetition, never content.'

// ---------------------------------------------------------------------------
// Schemas
// ---------------------------------------------------------------------------
const S = { type: 'string' }
const N = { type: 'number' }
const B = { type: 'boolean' }
const arr = items => ({ type: 'array', items })
const obj = (props, required) => ({ type: 'object', required: required || Object.keys(props), properties: props })
const THEME = { type: 'string', enum: THEME_KEYS }
const KIND = { type: 'string', enum: ['idiom', 'pattern', 'anti-pattern', 'smell', 'lint', 'style'] }
const TO_CHECK = arr(obj({ believed: S, whyUnprovable: S, whatWouldSettle: S }))

const DISCOVER_SCHEMA = obj({ pages: arr(obj({ title: S, url: S, fetchUrl: S })) })
const PAGES_SCHEMA = obj({ pages: arr(obj({ title: S, url: S, fetched: B, rules: arr(obj({ theme: THEME, kind: KIND, name: S, rule: S, why: S, detect: S })) })) })
const CORE_SCHEMA = obj({ commit: S, facts: arr(obj({ theme: THEME, path: S, fact: S })), counts: arr(obj({ what: S, command: S, count: N })) })
const PY_SCHEMA = obj({
  commit: S,
  moves: arr(obj({ id: S, decisions: arr(obj({ name: S, path: S, shape: { type: 'string', enum: ['pure-function', 'state-machine', 'merge-fold', 'queue', 'lifecycle', 'encoder', 'other'] }, note: S })) })),
  idioms: arr(obj({ theme: THEME, idiom: S, path: S, rustShape: S })),
})
const STD_SCHEMA = obj({
  constraints: arr(obj({ theme: THEME, source: S, constraint: S })),
  skills: arr(obj({ name: S, path: S, provides: S, useAt: S })),
})
const CATALOG_SCHEMA = obj({
  kept: arr(obj({
    name: S, level: { type: 'string', enum: ['MUST', 'SHOULD'] }, kind: KIND, rule: S, why: S, detect: S,
    sources: { type: 'array', minItems: 1, items: S },
    applies: { type: 'array', minItems: 1, items: obj({ path: S, note: S }) },
    conflicts: S,
  })),
  dropped: arr(obj({ name: S, reason: { type: 'string', enum: ['no-fit', 'duplicate', 'out-of-scope', 'contradicts'] }, note: S })),
  toCheck: TO_CHECK,
})
const FIT_SCHEMA = obj({ verdicts: arr(obj({ id: S, upheld: B, evidence: S, correction: S })) })
const SOURCE_SCHEMA = obj({ verdicts: arr(obj({ id: S, upheld: B, quote: S })) })
const LINT_SCHEMA = obj({ built: B, error: S, counts: arr(obj({ lint: S, hits: N })), unknown: arr(S) })
const GAPS_SCHEMA = obj({ gaps: arr(obj({ what: S, where: S, why: S, fix: S })) })
const FIX_SCHEMA = obj({ applied: arr(S), skipped: arr(obj({ what: S, why: S })) })

const compact = x => JSON.stringify(x)
const chunk = (xs, n) => xs.reduce((acc, x, i) => (i % n ? acc[acc.length - 1].push(x) : acc.push([x]), acc), [])
const nn = i => String(i + 1).padStart(2, '0')

// ---------------------------------------------------------------------------
// Source pages. rust-unofficial/patterns is listed from its SUMMARY.md; the rest is fixed.
// ---------------------------------------------------------------------------
const FETCH_PROMPT = 'List the actionable rules this page teaches for writing Rust: idioms, design patterns, anti-patterns, code smells, lints, style rules. One line each: KIND | NAME | RULE (imperative, at most 20 words) | WHY (at most 15 words) | DETECT (a lint as clippy::name or rustc::name, a grep pattern, or a review cue; "-" if none). At most 10 lines. Only what the page itself states.'
const GURU = ['state', 'command', 'strategy', 'observer', 'chain-of-responsibility', 'mediator', 'memento', 'visitor', 'builder', 'adapter', 'facade', 'decorator', 'template-method', 'singleton']
  .map(s => ({ title: `refactoring.guru ${s} in Rust`, url: `https://refactoring.guru/design-patterns/${s}/rust/example` }))
const API = ['checklist', 'type-safety', 'dependability', 'future-proofing', 'predictability', 'naming']
  .map(s => ({ title: `Rust API Guidelines: ${s}`, url: `https://rust-lang.github.io/api-guidelines/${s}.html` }))
const FIXED = [
  { key: 'guru-1', pages: [{ title: 'fadeevab/design-patterns-rust', url: 'https://github.com/fadeevab/design-patterns-rust' }, ...GURU.slice(0, 6)] },
  { key: 'guru-2', pages: GURU.slice(6) },
  { key: 'defensive', pages: [
    { title: 'corrode: defensive programming', url: 'https://corrode.dev/blog/defensive-programming/' },
    { title: 'corrode: pitfalls of safe Rust', url: 'https://corrode.dev/blog/pitfalls-of-safe-rust/' },
    { title: 'acalustra: Rust design patterns I use all the time', url: 'https://acalustra.com/rust-design-patterns-i-use-all-the-time.html' },
    { title: 'The Rust book: object-oriented design patterns', url: 'https://doc.rust-lang.org/book/ch18-03-oo-design-patterns.html' },
    { title: 'The Rust reference: patterns', url: 'https://doc.rust-lang.org/reference/patterns.html' },
    { title: 'Rust style guide: advice', url: 'https://doc.rust-lang.org/style-guide/advice.html' },
  ] },
  { key: 'api', pages: API },
  { key: 'quality', pages: [
    { title: 'Clippy: usage', url: 'https://doc.rust-lang.org/clippy/usage.html' },
    { title: 'Clippy: configuration', url: 'https://doc.rust-lang.org/clippy/configuration.html' },
    { title: 'Cargo: the lints section', url: 'https://doc.rust-lang.org/cargo/reference/manifest.html#the-lints-section' },
    { title: 'The Rust book: test organization', url: 'https://doc.rust-lang.org/book/ch11-03-test-organization.html' },
  ] },
  { key: 'boundary', pages: [{ title: 'firezone: sans-IO', url: 'https://www.firezone.dev/blog/sans-io' }],
    pick: 'From https://pyo3.rs/main/ pick at most 5 pages on performance, error handling, classes, type conversions, and the GIL or free-threading. Report each picked page like the listed ones.' },
  { key: 'effective', pages: [],
    pick: 'From https://effective-rust.com/ pick at most 7 items most relevant to a sans-IO state machine core: types, errors, conversions, RAII, borrowing, iterators, lints. Report each picked item like a listed page.' },
]

const extractPrompt = (pages, pick) => `${READER}
Extract candidate rules from these pages:
${pages.map(p => `- ${p.title}: ${p.url}${p.fetchUrl ? ` (fetch ${p.fetchUrl})` : ''}`).join('\n')}
${pick ? `Also: ${pick}` : ''}
Load WebFetch with ToolSearch ("select:WebFetch"). Fetch each page once, from its fetch url when one is given, with this prompt verbatim:
"${FETCH_PROMPT}"
A page that fails (404, empty, anti-bot page) gets fetched=false and no rules. Never fill a page from memory.
Turn each returned line into a rule and tag it with one theme:
${THEME_LINE}
Report each page under its public url, not its fetch url. Return via StructuredOutput.`

const sourcing = async () => {
  const listed = await agent(
`Run with Bash: curl -sL https://raw.githubusercontent.com/rust-unofficial/patterns/main/src/SUMMARY.md
If curl is blocked, load WebFetch with ToolSearch ("select:WebFetch") and fetch that url, asking for every markdown link verbatim.
Return every linked page under idioms/, patterns/, anti_patterns/ or functional/, plus additional_resources/design-principles.md. Skip pages named intro.md or index.md.
For a link ./idioms/ctor.md: title is the link text, url is https://rust-unofficial.github.io/patterns/idioms/ctor.html, fetchUrl is https://raw.githubusercontent.com/rust-unofficial/patterns/main/src/idioms/ctor.md.
Return via StructuredOutput.`,
    { label: 'source:patterns-index', phase: 'Source', schema: DISCOVER_SCHEMA, model: 'haiku', agentType: 'Explore' })
  const rup = listed ? listed.pages : []
  if (!rup.length) log('rust-unofficial/patterns index unreadable: its pages are skipped this run')
  const batches = [...chunk(rup, 7).map((pages, i) => ({ key: `patterns-${i + 1}`, pages })), ...FIXED]
  const read = await parallel(batches.map(b => () => agent(extractPrompt(b.pages, b.pick),
    { label: `source:${b.key}`, phase: 'Source', schema: PAGES_SCHEMA, model: 'haiku', agentType: 'Explore' })))
  return read.filter(Boolean).flatMap(r => r.pages)
}

// ---------------------------------------------------------------------------
// Ground: what the core, the Python runtime and our standards look like today.
// Runs beside Source; Distill needs both.
// ---------------------------------------------------------------------------
const grounding = () => parallel([
  () => agent(
`${RULES}
Map how harness/core (${REPO}/harness/core) is written today, so a standard can codify what is good and name what is not. Note HEAD: git -C ${REPO} rev-parse --short HEAD.
Cover src/core/ except features/: state and turn types, the step protocol (how Python drives the core, what an action and an effect are), error.rs, contract.rs, wire/, session/, checkpoint/.
facts: one per observation, tagged with a theme, with the path:line you opened. Cover how states and transitions are encoded (enum, trait object, typestate), how actions and effects are typed, the error types and how errors cross to Python, ownership habits (clone, Rc, RefCell, Arc, Mutex), matching habits (wildcard arms, destructuring), visibility and module layout, and anything a reviewer would flag.
counts: run each from ${REPO}/harness/core/src and report the number: ".unwrap(", ".expect(", "panic!(|unreachable!(|todo!(", ".clone()", "_ =>", "Rc<RefCell", "Box<dyn", "#[allow(", "unsafe ", and a rough slice-indexing grep (say it is rough in what). Count tests separately where the tree allows it.
Themes:
${THEME_LINE}
Prefer grep -n with a few lines of context over whole-file reads. Return via StructuredOutput.`,
    { label: 'ground:core', phase: 'Ground', schema: CORE_SCHEMA, model: 'sonnet', effort: 'medium', agentType: 'Explore' }),
  () => agent(
`${RULES}
Map how harness/core (${REPO}/harness/core) is written today, outside the engine: src/core/features/, src/python_binding.rs, src/node_binding.rs, src/engine.rs, src/lib.rs, src/tests/, src/core/testing.rs, Cargo.toml, and any clippy.toml or rustfmt.toml. Note HEAD: git -C ${REPO} rev-parse --short HEAD.
facts: one per observation, tagged with a theme, with the path:line you opened. Cover: how data crosses the pyo3 boundary (pyclass, JSON strings, conversions) and how errors become Python exceptions; whether features share one module shape; how tests are written (unit, integration, fixtures, golden files); lint, format and edition settings; dependencies a standard should know.
counts: [] (another agent counts).
Themes:
${THEME_LINE}
Prefer grep -n with a few lines of context over whole-file reads. Return via StructuredOutput.`,
    { label: 'ground:features', phase: 'Ground', schema: CORE_SCHEMA, model: 'sonnet', effort: 'medium', agentType: 'Explore' }),
  () => agent(
`${RULES}
The Python runtime at ${REPO}/${PY}/vibe/ still makes decisions that will move into the Rust core. For each move, find its decisions, then list the Python idioms they rely on. Note HEAD: git -C ${REPO} rev-parse --short HEAD.
Moves (JSON; paths relative to ${PY}/ are leads to verify): ${compact(MOVES.map(({ id, title, python }) => ({ id, title, python })))}
moves[].decisions: name, the path:line-range you opened, shape, note (one line: what it decides).
idioms: Python constructs those decisions use that need a Rust translation (exceptions as control flow, dict dispatch, Optional fields, state shared across asyncio tasks, callbacks, string enums, pydantic models, duck typing, and others you find): idiom, one path:line example, rustShape (the Rust construct it maps to, one line), theme.
Themes:
${THEME_LINE}
These files are long: grep -n with context, never whole-file reads. Return via StructuredOutput.`,
    { label: 'ground:python', phase: 'Ground', schema: PY_SCHEMA, model: 'sonnet', effort: 'medium', agentType: 'Explore' }),
  () => agent(
`${RULES}
Collect the constraints our existing standards put on Rust in harness/core and on the migration, and summarize the skills a migration can reuse.
Read:
- vibe-rust-style, the vibe/cli-rust standard in review: git -C ${REPO} show ${STYLE_REF}:.agents/skills/vibe-rust-style/SKILL.md (if the ref is missing, add one constraint saying so and go on).
- ${REPO}/docs/research/vibe-rs-standards-audit.md: only rules that would also bind harness/core.
- ${REPO}/docs/adr/ files 0001, 0003, 0004, 0009, 0011, 0014, 0016, 0023: only what binds Rust core code or the Python and Rust split.
- Skills: ${DM ? `${DM}/{scout-pattern,tdd,refactor-loop,to-issues,improve-codebase-architecture,engineering-standard}/SKILL.md` : 'dm-claude:{scout-pattern,tdd,refactor-loop,to-issues,improve-codebase-architecture,engineering-standard} through the Skill tool'}, ${REPO}/.agents/skills/vibe-python-style/SKILL.md, and any write-vibe-adr skill under ${REPO}/.agents.
constraints: theme, source (file, or "vibe-rust-style"), constraint (one imperative line). One per rule; never merge two.
skills: name, path, provides (one line), useAt (the migration step it serves: map, characterize, contract, slice, port, wire, compare, delete or review).
Themes:
${THEME_LINE}
Return via StructuredOutput.`,
    { label: 'ground:standards', phase: 'Ground', schema: STD_SCHEMA, model: 'sonnet', effort: 'low', agentType: 'Explore' }),
])

const [pages, ground] = await parallel([sourcing, grounding])
if (!pages || !ground) throw new Error('Source or Ground failed as a whole')
const [coreMap, featMap, pyMap, stdMap] = ground
const COMMIT = (coreMap && coreMap.commit) || (featMap && featMap.commit) || 'unknown'
const fetched = pages.filter(p => p.fetched)
log(`${fetched.length}/${pages.length} pages read, ${fetched.reduce((n, p) => n + p.rules.length, 0)} candidate rules, ground at ${COMMIT}`)
for (const p of pages.filter(p => !p.fetched)) log(`unread: ${p.url}`)
for (const [name, g] of [['core', coreMap], ['features', featMap], ['python', pyMap], ['standards', stdMap]]) if (!g) log(`ground:${name} missing, Distill runs without it`)

const facts = [coreMap, featMap].filter(Boolean).flatMap(g => g.facts)
const counts = coreMap ? coreMap.counts : []
const moveShapes = (pyMap ? pyMap.moves : []).map(m => ({ id: m.id, decisions: m.decisions.map(d => `${d.name} (${d.shape}) ${d.path}`) }))

// ---------------------------------------------------------------------------
// Distill then Verify, one pipeline per theme. A theme can verify while another distills.
// ---------------------------------------------------------------------------
const perTheme = await pipeline(
  THEMES,
  t => {
    const cands = fetched.flatMap(p => p.rules.filter(r => r.theme === t.key).map(r => ({ kind: r.kind, name: r.name, rule: r.rule, why: r.why, detect: r.detect, url: p.url })))
    log(`${t.key}: ${cands.length} candidates`)
    return agent(
`${RULES}
Theme "${t.key}": ${t.scope}.
Candidate rules from the sources (JSON, each with its page url):
${compact(cands)}
Facts about harness/core at ${COMMIT} (JSON): ${compact(facts.filter(f => f.theme === t.key))}
Counts at ${COMMIT} (JSON): ${compact(counts)}
Python idioms the moves must translate (JSON): ${compact((pyMap ? pyMap.idioms : []).filter(i => i.theme === t.key))}
Move decisions (JSON): ${compact(moveShapes)}
Constraints from ADRs and vibe-rust-style (JSON): ${compact((stdMap ? stdMap.constraints : []).filter(c => c.theme === t.key))}

Build this theme's part of the standard.
- Merge duplicates across sources into one rule. Keep every source url that states it, and only urls from the candidates.
- Apply the inclusion test (rule 2): open the code and name where each merged rule applies, at most two path:line. A smell applies where it occurs today. A pattern applies where the core uses it or where a move needs it (say which move in the note).
- level MUST: breaking it causes a bug, a panic, a wire break or a boundary violation in this core. SHOULD: anything else that passes.
- rule: imperative, at most 25 words, written for this core (name our types when it helps). why: at most 15 words. detect: a lint as clippy::name or rustc::name, a grep pattern, or a review cue.
- conflicts: the vibe-rust-style rule this one departs from and why the core differs, or "". A rule that contradicts an ADR is dropped as contradicts.
- dropped: no-fit (nowhere to apply), duplicate (say of what in note), out-of-scope (rule 1), contradicts.
- toCheck: what you believe but cannot show (rule 4).
Keep the rules a reviewer would actually cite. Fifteen kept rules is a lot for one theme. Return via StructuredOutput.`,
      { label: `distill:${t.key}`, phase: 'Distill', schema: CATALOG_SCHEMA, model: 'sonnet', effort: 'medium', agentType: 'Plan' })
  },
  async (cat, t) => {
    if (!cat) throw new Error(`distill ${t.key} missing`)
    const rules = cat.kept.map((k, i) => ({ ...k, id: `${t.prefix}-${nn(i)}`, theme: t.key }))
    const must = rules.filter(r => 'MUST' === r.level)
    const byUrl = {}
    for (const r of must) (byUrl[r.sources[0]] = byUrl[r.sources[0]] || []).push({ id: r.id, rule: r.rule })
    // Two skeptics with distinct lenses: does the code show it? does the source say it?
    const [fit, src] = await parallel([
      () => rules.length ? agent(
`${RULES}
You are a skeptical reviewer. Repo ${REPO}, commit ${COMMIT}. Each rule claims it applies at the cited path:line:
${compact(rules.map(r => ({ id: r.id, rule: r.rule, applies: r.applies })))}
For each rule, open every cited path:line and try to refute it. Does the line exist? Does it show what the note says (for a smell: does the smell occur there)? Does a guard elsewhere make the rule moot (grep)? If one cite is wrong but another holds, upheld=true and give the right cite in correction ("" otherwise). If no cite holds, upheld=false. evidence: "path:line: quoted code", at most 20 words.
Return via StructuredOutput.`,
        { label: `verify:code:${t.key}`, phase: 'Verify', schema: FIT_SCHEMA, model: 'sonnet', effort: 'medium', agentType: 'Explore' }) : { verdicts: [] },
      () => must.length ? agent(
`You check that sources state the rules attributed to them. Load WebFetch with ToolSearch ("select:WebFetch").
Fetch each url once, asking: "Does this page state or directly imply each of these rules? Answer each id with yes or no and a quote of at most 20 words." and list the rules for that url.
Rules by url (JSON): ${compact(byUrl)}
upheld=false when the page does not state or directly imply the rule, or cannot be fetched. quote: the page's words, "" if none. Return via StructuredOutput.`,
        { label: `verify:source:${t.key}`, phase: 'Verify', schema: SOURCE_SCHEMA, model: 'haiku', agentType: 'Explore' }) : { verdicts: [] },
    ])
    const fv = new Map(((fit && fit.verdicts) || []).map(v => [v.id, v]))
    const sv = new Map(((src && src.verdicts) || []).map(v => [v.id, v]))
    const kept = []
    const dropped = cat.dropped.map(d => ({ ...d, theme: t.key }))
    const toCheck = [...cat.toCheck]
    for (const r of rules) {
      const f = fv.get(r.id)
      const s = sv.get(r.id)
      if (!f || true !== f.upheld) { dropped.push({ name: r.name, theme: t.key, reason: 'wrong-on-code', note: f ? f.evidence : 'no code verdict' }); continue }
      if ('MUST' === r.level && (!s || true !== s.upheld)) {
        toCheck.push({ believed: r.rule, whyUnprovable: `its source does not state it (${s ? s.quote || 'no quote' : 'no source verdict'})`, whatWouldSettle: 'a listed source that states it; until then it is not a rule' })
        continue
      }
      kept.push({ ...r, evidence: f.evidence, correction: f.correction, quote: s ? s.quote : '' })
    }
    log(`${t.key}: ${rules.length} proposed, ${kept.length} kept, ${rules.length - kept.length} removed after verification`)
    return { theme: t, kept, dropped, toCheck }
  },
)

// ---------------------------------------------------------------------------
// Justified barrier: ids, lints and every writer need the whole catalog.
// From here on, plumbing in code, then writers.
// ---------------------------------------------------------------------------
const themes = perTheme.filter(Boolean)
const catalog = []
for (const th of themes) {
  const ordered = [...th.kept.filter(r => 'MUST' === r.level), ...th.kept.filter(r => 'MUST' !== r.level)]
  ordered.forEach((r, i) => { r.id = `${th.theme.prefix}-${nn(i)}` })
  catalog.push(...ordered)
}
const dropped = themes.flatMap(th => th.dropped)
const toCheck = themes.flatMap(th => th.toCheck).map((c, i) => ({ id: `TC-${nn(i)}`, ...c }))
const brief = r => ({ id: r.id, level: r.level, theme: r.theme, kind: r.kind, rule: r.rule, why: r.why, detect: r.detect, sources: r.sources, applies: r.correction ? [{ path: r.correction, note: 'corrected cite' }] : r.applies, conflicts: r.conflicts })
log(`${catalog.length} rules kept (${catalog.filter(r => 'MUST' === r.level).length} MUST), ${dropped.length} dropped, ${toCheck.length} to check`)

const lints = [...new Set(catalog.flatMap(r => r.detect.match(/\b(?:clippy|rustc)::[a-z0-9_]+/g) || []))].sort()
const flags = lints.map(l => `-W ${l.replace(/^rustc::/, '')}`).join(' ')

const measure = async () => lints.length ? agent(
`Run this with Bash and a 600000 ms timeout. It compiles harness/core once and counts warnings per lint:
cd ${REPO}/harness/core && cargo clippy --all-targets --message-format=json -- ${flags} 2>/dev/null | uv run --no-project python -I ${TOOLS}/count_lints.py
Return its JSON via StructuredOutput: built, counts, unknown, and error. If built is false, rerun the cargo command alone without 2>/dev/null and put its last 20 lines in error; otherwise error is "". Change nothing.`,
  { label: 'lints:measure', phase: 'Author', schema: LINT_SCHEMA, model: 'haiku' }) : { built: true, error: '', counts: [], unknown: [] }

const FRONT = (name, display, short, prompt) => `---
name: ${name}
description: <one sentence: what it covers and when to use it>
metadata:
  display-name: ${display}
  short-description: ${short}
  default-prompt: ${prompt}
---`

phase('Author')
const authored = await parallel([
  async () => {
    const measured = await measure()
    return agent(
`${RULES}
${STYLE}
Write the vibe-rust-core skill.
1. ${CORE}/SKILL.md, at most 120 lines. Frontmatter exactly (fill the description):
${FRONT('vibe-rust-core', 'Vibe Rust Core', 'Rust standards for harness/core', 'Use $vibe-rust-core to follow the harness/core Rust standards when writing, reviewing or porting Rust.')}
Then: scope (harness/core and its pyo3 binding; vibe/cli-rust follows vibe-rust-style), how to cite a rule in a review (by id), every MUST rule as one line "- **ID** rule ([source](url))" grouped by theme, then one line per theme pointing to references/patterns.md or references/smells.md for its SHOULD rules.
2. ${CORE}/references/lints.md, at most 150 lines: each lint that detects a kept rule, with the rule id and the hits measured today. Then a proposed [lints] table for harness/core/Cargo.toml: deny where hits are 0, warn where hits are above 0, with the count as the burn-down target. Unknown lints and lints from an unbuilt run go under "To check", never into the table. Do not edit Cargo.toml.
Catalog (JSON): ${compact(catalog.map(r => ({ id: r.id, level: r.level, theme: r.theme, rule: r.rule, detect: r.detect, sources: r.sources })))}
Clippy at ${COMMIT}, requested lints ${compact(lints)} (JSON): ${compact(measured)}
Return the paths written.`,
      { label: 'author:core', phase: 'Author', model: 'sonnet', effort: 'medium' })
  },
  () => agent(
`${RULES}
${STYLE}
Write ${CORE}/references/patterns.md, at most 400 lines: every kept rule of kind idiom or pattern.
Per rule: "## ID name (LEVEL)", when to use it in this core, a Rust sketch of at most 12 lines in our domain (our type names from the applies cites), where it applies (path:line), and its sources as links.
Open with "## Choosing a state encoding": enum with match transitions, trait-object state (the Rust book ch18-03 and refactoring.guru state), typestate. Say which fits the step protocol, citing the rule ids and the core's own code.
Open the cited code when a sketch depends on it. Rules (JSON): ${compact(catalog.filter(r => 'idiom' === r.kind || 'pattern' === r.kind).map(brief))}
Return the path written.`,
    { label: 'author:patterns', phase: 'Author', model: 'sonnet', effort: 'medium' }),
  () => agent(
`${RULES}
${STYLE}
Write ${CORE}/references/smells.md, at most 400 lines: every kept rule of kind anti-pattern, smell, lint or style.
Per rule: "## ID name (LEVEL)", the smell in one line, how to detect it (lint or grep, runnable), the fix with a before and after of at most 8 lines each, where it occurs today (path:line, and the count when one exists), and its sources as links.
Counts at ${COMMIT} (JSON): ${compact(counts)}
Rules (JSON): ${compact(catalog.filter(r => 'idiom' !== r.kind && 'pattern' !== r.kind).map(brief))}
Return the path written.`,
    { label: 'author:smells', phase: 'Author', model: 'sonnet', effort: 'medium' }),
  () => agent(
`Write ${SOURCES_DOC}. Match the header style of ${REPO}/docs/research/game-engine.md (title, then **Date:**, **Question:**, **Method:** lines): date ${cfg.date}, question "which Rust idioms, patterns and smells should bind harness/core, and from which sources?", method "the rust-methodology workflow (.agents/skills/vibe-rust-methodology/), commit ${COMMIT}".
Sections: "## Pages" (table: title, url, read yes/no, rule ids citing it), "## Dropped" (table: name, theme, reason, note), "## To check" (one "### TC-xx" per entry: believed, why unproven, what would settle it).
No emoji, no em dash. Data (JSON): ${compact({
  pages: pages.map(p => ({ title: p.title, url: p.url, read: p.fetched, ids: catalog.filter(r => r.sources.includes(p.url)).map(r => r.id) })),
  dropped, toCheck,
})}
Return the path written.`,
    { label: 'author:sources', phase: 'Author', model: 'haiku' }),
  () => agent(
`${RULES}
${STYLE}
You design the method that moves decisions from the Python runtime (${REPO}/${PY}/vibe/) into the Rust sans-IO core (${REPO}/harness/core), one recursive slice at a time. The method is the deliverable. The rust-migrate workflow (${MIG}/workflow.js) only executes it: its agents read your "## Map", "## Slice" (with the split criterion that sets their tooBig flag) and "## Refute" sections, so use exactly those headings.
The facts below are already verified. Open code only where a decision of the method depends on it: docs/adr/0009, 0011, 0016 and 0023, harness/core/src/core/step_protocol/, and the _drive loop in ${PY}/vibe/_runtime.py.

Write:
1. ${MIG}/SKILL.md, at most 160 lines, frontmatter exactly (fill the description):
${FRONT('vibe-rust-migration', 'Vibe Rust Migration', 'Move Python runtime decisions into the Rust core', 'Use $vibe-rust-migration to move one Python runtime decision into harness/core.')}
The procedure, applied recursively until a slice fits one PR: Map, Characterize, Contract, Slice (recurse while too big), Port (test first), Wire, Compare, Delete. Per step: what to do, which skill to use (from the skills list, by name and path), and "Done when". Give the split criterion in numbers: one decision, a Python line budget, the contract tests it needs. Give the sans-IO contract template: state, input, action, effect; what stays in Python (I/O only) and how _drive feeds results back. Say how both backends coexist while legacy lives (MTY-185 open, ADR 0023: a hook change lands twice). End with how to run rust-migrate on a move or on one slice: that is the recursion.
2. ${MIG}/references/python-to-rust.md, at most 200 lines: one row per Python idiom below (Python shape, Rust shape, rule ids), then the boundary: what crosses pyo3, in which form, who owns each error.
3. ${MIG}/references/checklist.md, at most 80 lines: the per-slice PR checklist, each item checkable and citing a rule id or an ADR.

Catalog (JSON): ${compact(catalog.map(r => ({ id: r.id, level: r.level, theme: r.theme, rule: r.rule })))}
Python decisions and idioms at ${COMMIT} (JSON): ${compact(pyMap)}
Rust core facts on state and boundary (JSON): ${compact(facts.filter(f => 'state' === f.theme || 'boundary' === f.theme))}
Constraints (JSON): ${compact(stdMap ? stdMap.constraints : [])}
Skills (JSON): ${compact(stdMap ? stdMap.skills : [])}
Moves (JSON): ${compact(MOVES)}
Return the paths written.`,
    { label: 'author:method', phase: 'Author', model: 'opus', effort: 'xhigh' }),
])
const files = authored.filter(Boolean)
if (files.length < 5) log(`${5 - files.length} writer(s) failed: check the Author group`)

// ---------------------------------------------------------------------------
// Review: a critic looks for what is missing; a fixer applies what still holds.
// ---------------------------------------------------------------------------
const critic = await agent(
`${RULES}
Read every file the run wrote: ${CORE}/SKILL.md, ${CORE}/references/, ${MIG}/SKILL.md, ${MIG}/references/, ${SOURCES_DOC}.
Find what is missing or wrong, at most 8 points, worst first:
- a MUST rule without a source link or a path:line;
- a Rust sketch that breaks the standard it illustrates (unwrap, indexing, a wildcard arm on our enum);
- SKILL.md and a reference that disagree, or a kept rule that appears in no reference;
- a rule or method step that contradicts ADR 0009, 0011, 0016 or 0023;
- a method step without "Done when", or missing "## Map", "## Slice" or "## Refute";
- frontmatter unlike ${REPO}/.agents/skills/vibe-python-style/SKILL.md, a file over its cap (SKILL.md 120 and 160 lines, references 400, python-to-rust 200, checklist 80, lints 150), an em dash.
Before reporting a point, check it is not already handled (grep). what, where (file:line), why, fix (one or two sentences). Return via StructuredOutput.`,
  { label: 'review:critic', phase: 'Review', schema: GAPS_SCHEMA, model: 'sonnet', effort: 'medium', agentType: 'Explore' })
const gaps = critic ? critic.gaps : []
const fixed = gaps.length ? await agent(
`${RULES}
${STYLE}
A critic found these problems in the skills this run wrote:
${compact(gaps)}
For each: open the file, confirm the problem still holds, then apply the smallest fix. Skip a point that does not hold and say why. Keep every line cap. Then run grep -rn "—" ${CORE} ${MIG} ${SOURCES_DOC} and fix any hit.
Return via StructuredOutput: applied (one line each), skipped.`,
  { label: 'review:fix', phase: 'Review', schema: FIX_SCHEMA, model: 'sonnet', effort: 'medium' }) : { applied: [], skipped: [] }

const standards = {
  date: cfg.date,
  commit: COMMIT,
  stats: {
    pages: pages.length,
    pagesRead: fetched.length,
    candidates: fetched.reduce((n, p) => n + p.rules.length, 0),
    kept: catalog.length,
    must: catalog.filter(r => 'MUST' === r.level).length,
    dropped: dropped.length,
    toCheck: toCheck.length,
    lints: lints.length,
  },
  rules: themes.map(th => `${th.theme.key}: ${th.kept.map(r => `${r.id} ${r.level}`).join(', ')}`),
  unread: pages.filter(p => !p.fetched).map(p => p.url),
  files,
  gaps,
  fixed,
}
if ('apply' !== THROUGH) {
  return { ...standards, next: `Review ${CORE} and ${MIG}, then resume with through=apply and the moves to plan.` }
}

// ---------------------------------------------------------------------------
// Apply: the rust-migrate workflow runs the method on each chosen move.
// ---------------------------------------------------------------------------
if (!cfg.workDir) throw new Error('args.workDir is required with through=apply')
phase('Apply')
const leads = new Map((pyMap ? pyMap.moves : []).map(m => [m.id, m.decisions]))
const chosen = (cfg.moves || MOVES.map(m => m.id))
  .map(x => 'string' === typeof x ? MOVES.find(m => m.id === x) : x)
  .filter(Boolean)
const applied = await workflow({ scriptPath: `${MIG}/workflow.js` }, {
  date: cfg.date,
  repoRoot: REPO,
  workDir: cfg.workDir,
  projectId: cfg.projectId,
  maxDepth: cfg.maxDepth,
  moves: chosen.map(m => ({ ...m, hints: leads.get(m.id) || [] })),
})
return { ...standards, applied, next: 'Read the migration plan, then run scripts/file_linear_issues.py on the TOML with --dry-run before filing.' }
