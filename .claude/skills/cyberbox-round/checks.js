export const meta = {
  name: 'cyberbox-checks',
  description: 'CYBERBOX: one independent check per feature, in parallel, on the finished code; a failure is fixed in the repo and only the features concerned are checked again',
  phases: [{ title: 'Check', detail: 'one checker per feature' }, { title: 'Fix', detail: 'fixes in the one codebase' }, { title: 'Re-check', detail: 'only the features fixed' }],
}
// args: { repo: <repo root>, sp: <the round's scratch folder>, brief: <path to BRIEF.md>, name: 'CYBER2.x',
//         areas: [{ key, files, tests, what }] }   tests: the feature's new tests + the existing ones it concerns, each file in ONE area only
// The other unit tests run at the same time, outside this workflow (pcheck.sh with EXCLUDE="<every file listed in tests>"): no file twice.
const HEAD = `Read ${args.brief} first (the owner's rules: ${args.repo}/.claude/agents.md). Be efficient: about 45 minutes, scripts of about a minute, 2 test processes at once, no polling, not the whole suite.\n`
const KEYS = args.areas.map(a => a.key)
const ISSUE = { type: 'object', properties: { severity: { type: 'string', enum: ['blocker', 'major', 'minor'] }, title: { type: 'string' }, evidence: { type: 'string' }, where: { type: 'string' }, fix: { type: 'string' } }, required: ['severity', 'title', 'evidence', 'where'] }
const VERDICT = { type: 'object', properties: { verdict: { type: 'string', enum: ['PASS', 'FAIL'] }, issues: { type: 'array', items: ISSUE }, checked: { type: 'string' }, tests: { type: 'string' }, not_covered: { type: 'string' } }, required: ['verdict', 'issues', 'checked', 'tests', 'not_covered'] }
const FIXED = { type: 'object', properties: { files_changed: { type: 'array', items: { type: 'string' } }, code_changed: { type: 'boolean', description: 'false when only tests were added' }, all_fixed: { type: 'boolean', description: 'true only if every blocker and major given is fixed' }, fixed: { type: 'string' }, not_fixed: { type: 'string' }, test_hunks: { type: 'string', description: 'every hunk changed in a test that existed in the last release, and why' }, sizes: { type: 'string' }, touches: { type: 'array', items: { type: 'string', enum: KEYS } } }, required: ['files_changed', 'code_changed', 'all_fixed', 'fixed', 'not_fixed', 'test_hunks', 'sizes', 'touches'] }
const open = v => (v ? v.issues.filter(i => i.severity !== 'minor') : [])
const check = (a, extra, label, ph) => agent(`${HEAD}You are the independent checker of ONE feature of ${args.name}: "${a.key}" (code: ${a.files}). Work in a fresh copy of the repo, ${args.sp}/chk_${a.key}/tree; never edit the repo.\n${extra || a.what}\nTest files of this feature: ${a.tests}.\nReturn PASS or FAIL with the issues.`,
  { label, phase: ph, agentType: 'cyberbox-prover', schema: VERDICT })
return await pipeline(args.areas,
  a => check(a, '', `check:${a.key}`, 'Check'),
  async (v, a) => {
    const rounds = [{ check: v }]
    let cur = v
    for (let n = 1; n <= 2 && (!cur || open(cur).length); n++) {
      const tag = n > 1 ? ` ${n}` : ''
      const fix = cur ? await agent(`${HEAD}Fix these confirmed issues of the feature "${a.key}" (code: ${a.files}) directly in the repo ${args.repo}, nothing else. Other fixers may be editing other files: re-read a file just before editing it, keep the repo buildable. Prove each fix with the check that showed the issue, extend the new tests so the fault stays caught, build dev and RELEASE for the sizes. An existing test changes only when it is confirmed to be the problem (it describes something the owner asked to change, or its harness is broken): as strict as before, named in test_hunks. Issues:\n${JSON.stringify(cur.issues, null, 1)}`,
        { label: `fix:${a.key}${tag}`, phase: 'Fix', agentType: 'cyberbox-integrator', schema: FIXED }) : null
      if (fix && fix.all_fixed && !fix.code_changed) { rounds.push({ fix }); cur = { ...cur, verdict: 'PASS', issues: [] }; break }   // only tests added: no new check
      cur = await check(a, cur ? `Fixes were just made: ${JSON.stringify(fix)}\nfor these issues: ${JSON.stringify(cur.issues)}\nCheck ONLY that each blocker / major is really gone, that the changed lines break nothing around them (tests that concern them${fix && fix.touches.length ? ', also in: ' + fix.touches.join(', ') : ''}), and that no test was loosened. About 20 minutes.` : '', `re-check:${a.key}${tag}`, 'Re-check')
      rounds.push({ fix, check: cur })
    }
    log(`${a.key}: ${cur ? cur.verdict : 'no answer'} after ${rounds.length - 1} fix round(s)`)
    return { key: a.key, final: cur ? cur.verdict : 'NO ANSWER', open: open(cur), rounds }
  })
