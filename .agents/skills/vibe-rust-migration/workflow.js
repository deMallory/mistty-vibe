export const meta = {
  name: 'rust-migrate',
  description: 'Apply the vibe-rust-migration method to Python runtime decisions: map each move, slice it recursively into one-PR steps, refute the slices, then write the plan and a Linear TOML',
  whenToUse: 'Plan one or more Python-to-Rust moves, or re-slice a slice that is still too big. Read SKILL.md next to this script first.',
  phases: [
    { title: 'Map', detail: 'one explorer per move: the Python decisions, callers, tests and Rust target' },
    { title: 'Slice', detail: 'one architect per move applies the method; a slice still too big is cut again' },
    { title: 'Refute', detail: 'one skeptic per move tries to break each slice; one repair round' },
    { title: 'Plan', detail: 'the plan page and the Linear TOML' },
    { title: 'Critique', detail: 'a critic looks for what is missing' },
  ],
}

// ---------------------------------------------------------------------------
// args = { date, repoRoot, workDir, moves, maxDepth?, projectId?, planPath?, tomlPath? }
//   moves     [{ id, title, labels?, python: [paths under the harness package], rust: [paths], keep,
//               blockedBy?, measureFirst?, hints? }]. A move can be a whole MTY issue or one slice of it:
//               running this on a slice is the recursion.
//   maxDepth  how many times a slice that breaks the split criterion is cut again (default 1)
//   projectId Linear project id written at the top of the TOML
// ---------------------------------------------------------------------------
const cfg = 'string' === typeof args ? JSON.parse(args) : (args || {})
if (!cfg.date || !cfg.repoRoot || !cfg.workDir || !Array.isArray(cfg.moves) || !cfg.moves.length) {
  throw new Error('args.date, args.repoRoot, args.workDir and a non-empty args.moves are required')
}
const REPO = cfg.repoRoot.replace(/\/$/, '')
const WORK = cfg.workDir.replace(/\/$/, '')
const CORE = `${REPO}/.agents/skills/vibe-rust-core`
const MIG = `${REPO}/.agents/skills/vibe-rust-migration`
const PY = 'harness/runtimes/python/python/mistralai_vibe_local_harness'
const PLAN = cfg.planPath || `${REPO}/docs/research/rust-migration-plan.md`
const TOML = cfg.tomlPath || `${WORK}/slices.toml`
const MAX_DEPTH = Number.isInteger(cfg.maxDepth) ? cfg.maxDepth : 1
const MOVES = cfg.moves.map(m => ({ labels: ['refactor', 'app-server'], python: [], rust: [], keep: '', blockedBy: [], hints: [], ...m }))

const RULES = `
RULES (non-negotiable):
1. The method is ${MIG}/SKILL.md. Follow its sections. Where this prompt and the method disagree, the method wins and you say so.
2. Python keeps only I/O: model calls, tool execution, process pipes, file writes, the human prompt. Rust decides. The core never performs I/O and never calls out (ADR 0011, the step protocol).
3. vibe/cli-rust stays a thin JSON-RPC client (ADR 0016): no slice adds logic there.
4. Evidence: a fact about code is a path:line you opened in this run, at the noted commit.
5. What code cannot show (a speed-up, a production frequency) is not asserted. It becomes a to-check entry with what would settle it.
6. Rust in a slice follows ${CORE}/SKILL.md. Cite rule ids, never restate rules.
7. English, short sentences, no emoji, no em dash.
`

const S = { type: 'string' }
const N = { type: 'number' }
const B = { type: 'boolean' }
const arr = items => ({ type: 'array', items })
const obj = (props, required) => ({ type: 'object', required: required || Object.keys(props), properties: props })
const TO_CHECK = arr(obj({ believed: S, whyUnprovable: S, whatWouldSettle: S }))

const MAP_SCHEMA = obj({
  commit: S,
  decisions: arr(obj({ name: S, path: S, inputs: S, outputs: S, effects: S, pythonLines: N })),
  callers: arr(obj({ path: S, what: S })),
  tests: arr(obj({ path: S, covers: S })),
  rust: arr(obj({ path: S, exists: S })),
  stays: arr(S),
  toCheck: TO_CHECK,
})
const SLICE = obj({
  key: S, title: S, decision: S, contract: S, characterize: S,
  steps: arr(S), deletes: arr(S), rules: arr(S),
  size: { type: 'string', enum: ['S', 'M', 'L'] }, pythonLines: N, dependsOn: arr(S), tooBig: B,
})
const SLICES_SCHEMA = obj({ slices: arr(SLICE), toCheck: TO_CHECK })
const REFUTE_SCHEMA = obj({ verdicts: arr(obj({ key: S, upheld: B, problems: S, fix: S })), uncovered: arr(S) })
const GAPS_SCHEMA = obj({ gaps: arr(obj({ what: S, where: S, why: S })) })

const compact = x => JSON.stringify(x)
const moveLine = m => `Move ${m.id}: ${m.title}. Python side (under ${PY}/): ${m.python.join('; ') || 'find it'}. Rust side (leads): ${m.rust.join('; ') || 'find it'}. Python keeps: ${m.keep || 'I/O only'}.`

// ---------------------------------------------------------------------------
// Slice, recursively: a slice that breaks the split criterion is cut again, up to MAX_DEPTH.
// ---------------------------------------------------------------------------
async function cut(m, map, parent, depth) {
  const res = await agent(
`${RULES}
${moveLine(m)}
${parent ? `You re-cut slice ${parent.key}, which breaks the split criterion (JSON): ${compact(parent)}` : ''}
Map at ${map.commit} (JSON): ${compact(map)}
Read the "## Slice" section of ${MIG}/SKILL.md and its split criterion, ${MIG}/references/checklist.md, and ${CORE}/SKILL.md. Open the mapped code only where a slice boundary depends on it.
Cut ${parent ? 'that slice' : 'the move'} into slices. Each slice:
- key: A, B, C in merge order.
- title: imperative, at most 60 characters. It becomes a Linear title.
- decision: the one decision it moves. contract: the Rust state, input, action and effect, as type names with one line each.
- characterize: the tests that pin today's Python behavior, written before the port.
- steps; deletes (Python path:line removed); rules (at most 5 vibe-rust-core ids that matter most).
- size, pythonLines, dependsOn (keys), tooBig (true when it breaks the split criterion).
${m.measureFirst ? 'This move measures before it moves: slice A is the benchmark and every later slice depends on it.' : ''}
Return via StructuredOutput.`,
    { label: `slice:${m.id}${parent ? `:${parent.key}` : ''}`, phase: 'Slice', schema: SLICES_SCHEMA, model: 'sonnet', effort: 'high', agentType: 'Plan' })
  if (!res) return { slices: [], toCheck: [] }
  const toCheck = [...res.toCheck]
  const split = new Map()
  const expanded = await parallel(res.slices.map(s => async () => {
    if (!s.tooBig) return [s]
    if (depth >= MAX_DEPTH) {
      log(`${m.id} ${parent ? `${parent.key}.` : ''}${s.key} still breaks the split criterion: run rust-migrate on it later`)
      return [s]
    }
    const sub = await cut(m, map, s, depth + 1)
    toCheck.push(...sub.toCheck)
    if (!sub.slices.length) return [s]
    const kids = sub.slices.map(k => ({ ...k, key: `${s.key}.${k.key}`, dependsOn: [...s.dependsOn, ...k.dependsOn.map(d => `${s.key}.${d}`)] }))
    split.set(s.key, kids.map(k => k.key))
    return kids
  }))
  // A sibling that depended on a slice now split depends on all of its children.
  const slices = expanded.filter(Boolean).flat().map(s => ({ ...s, dependsOn: s.dependsOn.flatMap(d => split.get(d) || [d]) }))
  return { slices, toCheck }
}

const perMove = await pipeline(
  MOVES,
  m => agent(
`${RULES}
${moveLine(m)}
${m.hints.length ? `Leads from an earlier read, to verify (JSON): ${compact(m.hints)}` : ''}
Read the "## Map" section of ${MIG}/SKILL.md, then map this move in ${REPO}. Note HEAD: git -C ${REPO} rev-parse --short HEAD.
- decisions: every branch of logic that decides something (allow, order, merge, cancel, transition): path:line-range, inputs, outputs, side effects, and the Python lines it spans.
- callers; tests that cover it today (tests/ and the harness tests); rust: the Rust code that exists for it and what it already does; stays: what remains in Python.
Prefer grep -n with context over whole-file reads. Return via StructuredOutput.`,
    { label: `map:${m.id}`, phase: 'Map', schema: MAP_SCHEMA, model: 'sonnet', effort: 'medium', agentType: 'Explore' }),
  async (map, m) => {
    if (!map) throw new Error(`map ${m.id} missing`)
    const res = await cut(m, map, null, 0)
    return { map, slices: res.slices, toCheck: [...map.toCheck, ...res.toCheck] }
  },
  async (b, m) => {
    const v = await agent(
`${RULES}
You are a skeptic. ${moveLine(m)} Commit ${b.map.commit}.
Slices (JSON): ${compact(b.slices)}
Map (JSON): ${compact(b.map)}
Read the "## Refute" section of ${MIG}/SKILL.md. Try to break each slice:
- a decision left in Python that no slice moves (grep the mapped files): list it in uncovered;
- Rust that performs I/O or calls out; a slice that cannot merge alone or leaves a backend broken;
- a characterization test that does not pin what it claims; a path:line that does not exist;
- a dependency that is missing or circular; a slice that breaks the split criterion.
upheld=false only for a problem that makes the slice wrong, not for style. fix: one or two sentences. Return via StructuredOutput.`,
      { label: `refute:${m.id}`, phase: 'Refute', schema: REFUTE_SCHEMA, model: 'sonnet', effort: 'medium', agentType: 'Explore' })
    if (!v) {
      log(`${m.id}: no refute verdict, its slices are unverified`)
      return { ...b, verdicts: [], uncovered: [], repaired: false, verified: false }
    }
    const rejected = v.verdicts.filter(x => !x.upheld)
    if (!rejected.length && !v.uncovered.length) return { ...b, verdicts: v.verdicts, uncovered: [], repaired: false, verified: true }
    const fixed = await agent(
`${RULES}
${moveLine(m)}
A skeptic rejected some slices or found decisions no slice moves.
Slices (JSON): ${compact(b.slices)}
Verdicts (JSON): ${compact(rejected)}
Uncovered (JSON): ${compact(v.uncovered)}
Read the "## Slice" section of ${MIG}/SKILL.md. Return the whole revised list, every slice with all its fields. Fix what the skeptic found. Keep a surviving slice's key. Return via StructuredOutput.`,
      { label: `repair:${m.id}`, phase: 'Refute', schema: SLICES_SCHEMA, model: 'sonnet', effort: 'medium', agentType: 'Plan' })
    log(`${m.id}: ${rejected.length} slice(s) rejected, ${v.uncovered.length} decision(s) uncovered, repaired once without a second refute`)
    return {
      ...b,
      slices: fixed ? fixed.slices : b.slices,
      toCheck: [...b.toCheck, ...(fixed ? fixed.toCheck : [])],
      verdicts: v.verdicts, uncovered: v.uncovered, repaired: !!fixed, verified: true,
    }
  },
)

// ---------------------------------------------------------------------------
// Justified barrier: the plan orders moves against each other. The TOML is built in
// code so its format is exact; an agent only writes it to disk.
// ---------------------------------------------------------------------------
const bundles = perMove.map((b, i) => b && { move: MOVES[i], ...b }).filter(Boolean)
const tq = s => `"${String(s).replace(/\\/g, '\\\\').replace(/"/g, '\\"')}"`
const tml = s => String(s).replace(/\\/g, '\\\\').replace(/"""/g, '""\\"')
const issues = []
for (const b of bundles) {
  const keyOf = s => `${b.move.id}/${s.key}`
  const known = new Set(b.slices.map(s => s.key))
  for (const s of b.slices) {
    if (s.title.length > 70) log(`${keyOf(s)} title is ${s.title.length} characters: the filer refuses it`)
    const blocks = b.slices.filter(o => o.dependsOn.includes(s.key)).map(keyOf)
    const missing = s.dependsOn.filter(d => !known.has(d))
    if (missing.length) log(`${keyOf(s)} depends on unknown slices ${missing.join(', ')}: dropped from the TOML`)
    const body = [
      '## Why', '',
      `${s.decision} Part of ${b.move.id}: ${b.move.title}.`, '',
      '## What', '',
      `- Contract: ${s.contract}`,
      ...s.steps.map(x => `- ${x}`),
      ...(s.deletes.length ? [`- Delete: ${s.deletes.join('; ')}`] : []), '',
      '## Done when', '',
      `- [ ] Characterization tests pin today's behavior first: ${s.characterize}`,
      ...(s.deletes.length ? ['- [ ] The Python decision code listed above is deleted'] : []),
      '- [ ] The vibe-rust-migration checklist: static items pass per PR, command items are gates ticked at migration close', '',
      '## Notes', '',
      `- Rules: ${s.rules.join(', ') || 'none named'}`,
      `- Size ${s.size}, about ${s.pythonLines} Python lines`,
      '- Plan: docs/research/rust-migration-plan.md',
    ].join('\n')
    issues.push([
      '[[issue]]',
      `key = ${tq(keyOf(s))}`,
      `title = ${tq(s.title)}`,
      `labels = [${b.move.labels.map(tq).join(', ')}]`,
      'state = "Backlog"',
      `parent = ${tq(b.move.id)}`,
      ...(blocks.length ? [`blocks = [${blocks.map(tq).join(', ')}]`] : []),
      `description = """\n${tml(body)}\n"""`,
    ].join('\n'))
  }
}
const tomlText = `${cfg.projectId ? `project_id = ${tq(cfg.projectId)}\n\n` : ''}${issues.join('\n\n')}\n`
const total = bundles.reduce((n, b) => n + b.slices.length, 0)
log(`${total} slices over ${bundles.length} moves`)

phase('Plan')
const [planPath, tomlPath] = await parallel([
  () => agent(
`${RULES}
Write ${PLAN}. Match the header style of ${REPO}/docs/research/game-engine.md: "# Rust migration plan", then **Date:** ${cfg.date}, **Question:** "how do the chosen moves reach Rust in one-PR slices?", **Method:** "the rust-migrate workflow (.agents/skills/vibe-rust-migration/workflow.js)".
One section per move: the map in at most five lines (decisions with path:line), a slices table (key, title, size, Python lines, depends on, rule ids), then per slice its contract, characterization and deletes. Then "## Order": the cross-move order, respecting dependsOn and these Linear blockers ${compact(MOVES.map(m => ({ id: m.id, blockedBy: m.blockedBy })))}. Then "## To check", and "## Refute" listing per move whether a skeptic verified it and what the repair changed.
Cite rule ids, never restate rules. Sentences under 20 words. Data (JSON): ${compact(bundles.map(b => ({ id: b.move.id, title: b.move.title, commit: b.map.commit, decisions: b.map.decisions.map(d => `${d.name} ${d.path}`), slices: b.slices, toCheck: b.toCheck, verified: b.verified, repaired: b.repaired, uncovered: b.uncovered })))}
Return the path written.`,
    { label: 'plan:doc', phase: 'Plan', model: 'sonnet', effort: 'low' }),
  () => agent(
`Write the text between the BEGIN and END lines to ${TOML} with the Write tool, exactly, changing no character. Create the directory if needed. Return the path.
BEGIN
${tomlText}END`,
    { label: 'plan:toml', phase: 'Plan', model: 'haiku' }),
])

phase('Critique')
const critic = await agent(
`${RULES}
Read ${PLAN} and ${TOML}. Moves: ${MOVES.map(m => m.id).join(', ')}.
Find what is missing or wrong, at most 8 points, worst first:
- a decision in a move's Python files that no slice moves (grep the files named in the plan);
- a slice whose Rust side would perform I/O, or that adds logic to vibe/cli-rust;
- a slice without characterization tests, or whose Done when cannot be checked;
- a TOML title over 70 characters or not imperative, or an issue without exactly one type and one domain label;
- a dependency cycle, or an order that ignores a Linear blocker.
Before reporting, check it is not already handled. what, where, why. Return via StructuredOutput.`,
  { label: 'critique', phase: 'Critique', schema: GAPS_SCHEMA, model: 'sonnet', effort: 'medium', agentType: 'Explore' })

return {
  date: cfg.date,
  moves: bundles.map(b => ({ id: b.move.id, verified: b.verified, repaired: b.repaired, slices: b.slices.map(s => `${s.key} ${s.size} ${s.title}${s.tooBig ? ' (still too big)' : ''}`) })),
  toCheck: bundles.flatMap(b => b.toCheck.map(c => `${b.move.id}: ${c.believed}`)),
  plan: planPath,
  toml: tomlPath,
  gaps: critic ? critic.gaps : [],
  next: `Read ${PLAN}. Then run scripts/file_linear_issues.py ${TOML} --dry-run, and file only after approval.`,
}
