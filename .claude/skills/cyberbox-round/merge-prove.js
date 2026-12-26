export const meta = {
  name: 'cyberbox-merge-prove',
  description: 'CYBERBOX: merge the approved part patches onto the current release, prove each area independently, fix loop, final full suite',
  phases: [
    { title: 'Merge', detail: 'apply the patches onto a copy of the release, resolve conflicts, build, full suite' },
    { title: 'Prove', detail: 'audio, sequencer, screens, memory+install, integration' },
    { title: 'Fix', detail: 'fix blocker/major issues, re-prove failed areas (max 2 rounds)' },
    { title: 'Final', detail: 'full suite, RELEASE build, sizes, final patch' },
  ],
}
// args: { repo: <repo root>, sp: <session scratchpad>, brief: <BRIEF.md listing the patches in merge order + decisions>, name: 'CYBER2.x' }
const SP = args.sp
const PCHECK = `sh ${args.repo}/.claude/skills/cyberbox-build-check/pcheck.sh`
const HEAD = `Read ${args.brief} first (the owner's rules: ${args.repo}/.claude/agents.md). Repo: ${args.repo} (read-only). Full suite: ${PCHECK} <tree> 4. Be efficient; your final answer is data for the orchestrator.`
const MERGE = { type: 'object', properties: { ok: { type: 'boolean' }, tree: { type: 'string' }, base: { type: 'string' }, patch: { type: 'string' }, sizes: { type: 'string' }, suites: { type: 'string' }, conflicts: { type: 'string' }, notes: { type: 'string' } }, required: ['ok', 'tree', 'base', 'patch', 'sizes', 'suites', 'conflicts', 'notes'] }
const VERDICT = { type: 'object', properties: { verdict: { type: 'string', enum: ['PASS', 'FAIL'] }, issues: { type: 'array', items: { type: 'object', properties: { severity: { type: 'string', enum: ['blocker', 'major', 'minor'] }, title: { type: 'string' }, detail: { type: 'string' }, repro: { type: 'string' }, suggested_fix: { type: 'string' } }, required: ['severity', 'title', 'detail'] } }, evidence: { type: 'string' }, measurements: { type: 'string' } }, required: ['verdict', 'issues', 'evidence', 'measurements'] }
const FIX = { type: 'object', properties: { fixed: { type: 'string' }, not_fixed: { type: 'string' }, suites: { type: 'string' }, sizes: { type: 'string' } }, required: ['fixed', 'not_fixed', 'suites', 'sizes'] }

phase('Merge')
const merge = await agent(`${HEAD}
Merge for ${args.name}: make ${SP}/m/base (copy of the repo, built, untouched afterwards) and ${SP}/m/tree (copy of the repo), apply the brief's patches in order, resolve conflicts so every part survives, apply the brief's decisions (RELEASE_NAME ${args.name}, README lines), build RELEASE=1 and dev, sizes vs base (RELEASE image <= 785,651 B), full suite (${PCHECK} <tree> 4), write ${SP}/m/merged.patch and ${SP}/m/MERGE.md. ok=true only if everything holds.`,
  { label: 'merge', phase: 'Merge', schema: MERGE, agentType: 'cyberbox-integrator', effort: 'high' })
if (!merge || !merge.ok) return { stage: 'merge', merge }

const CTX = `${HEAD}
Tree under test: ${merge.tree} (copy it to ${SP}/m/prove/<area>/tree, never edit it). Base (built): ${merge.base}. Patch: ${merge.patch}. Notes: ${SP}/m/MERGE.md. Use the skill cyberbox-prove.`
// Edit the area list to the round's parts.
const AREAS = [
  { key: 'audio', prompt: 'Audio bit-identity and CPU for every DSP part of this round; DTCM / RAM assumptions; flush-to-zero claims.' },
  { key: 'seq', prompt: 'Sequencer note timing identity, Groove/Swing, MOD sequences, upgrade path over the previous release\'s backup SRAM.' },
  { key: 'screens', prompt: 'Pixel identity on every page with/without BBEXTRA, GUI cost per frame (page changes!), cache/DMA2D/stack risks by disassembly.' },
  { key: 'memory', prompt: 'Free memory, the monitor\'s figures, J3/DTCM layout, installability (sizes, B2_ID, bank-2 limit, sector 7), BBEXTRA absent.' },
  { key: 'integration', prompt: 'Nothing lost (every removed/replaced item justified, relaxed tests still prove their intent), long heavy-mix soak with page changes and reloads, SD latency model base vs new, save/load round trip, README accuracy. UX parity: list every new or changed UI element and its existing siblings; same options, "..." assign buttons, LFO / CC / Learn, bar following, feedback, saving and behaviour without BBEXTRA; a gap is major.' },
]
phase('Prove')
const prove = (a, extra = '') => agent(`${CTX}\nArea: ${a.key}. ${a.prompt}${extra}`, { label: `prove:${a.key}`, phase: 'Prove', schema: VERDICT, agentType: 'cyberbox-prover' })
  .then(v => ({ key: a.key, ...(v || { verdict: 'FAIL', issues: [{ severity: 'major', title: 'prover returned nothing', detail: '' }], evidence: '', measurements: '' }) }))
let verdicts = await parallel(AREAS.map(a => () => prove(a)))

const rounds = []
for (let round = 1; round <= 2; round++) {
  const failed = verdicts.filter(v => v.verdict !== 'PASS')
  if (!failed.length) break
  phase('Fix')
  const issues = failed.flatMap(v => v.issues.filter(i => i.severity !== 'minor').map(i => ({ area: v.key, ...i })))
  const fix = await agent(`${HEAD}\nFix round ${round} in ${merge.tree}. Keep sound/pixels identical; revert a part that cannot be made safe. Then builds, sizes, full suite, regenerate ${merge.patch}, append to ${SP}/m/MERGE.md.\nIssues:\n${JSON.stringify(issues, null, 1)}`,
    { label: `fix:r${round}`, phase: 'Fix', schema: FIX, agentType: 'cyberbox-integrator', effort: 'high' })
  rounds.push({ round, issues, fix })
  const again = await parallel(failed.map(f => () => prove(AREAS.find(a => a.key === f.key),
    `\nRe-proof after fix round ${round}. Previous issues: ${JSON.stringify(f.issues)}. Fixer: ${JSON.stringify(fix)}. Check each is fixed, then re-run the whole area.`)))
  verdicts = verdicts.map(v => again.find(a => a.key === v.key) || v)
}

phase('Final')
const final = await agent(`${HEAD}\nFinal check of ${merge.tree}: full suite (${PCHECK} <tree> 4), RELEASE=1 build sizes + sha256 (image <= 785,651 B), dev links, ${SP}/m/final.patch (repo -> tree) dry-run on a fresh repo copy equals the tree, a short neutral changelog in ${SP}/m/CHANGELOG.md.`,
  { label: 'final', phase: 'Final' })
return { allPass: verdicts.every(v => v.verdict === 'PASS'), merge, verdicts, rounds, final }
