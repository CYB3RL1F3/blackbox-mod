export const meta = {
  name: 'cyberbox-build-wave',
  description: 'CYBERBOX: one builder per owner-approved part, in parallel, all against the same base tree',
  phases: [{ title: 'Build', detail: 'one cyberbox-builder per part' }],
}
// args: { repo: <repo root>, sp: <session scratchpad>, brief: <path to BRIEF.md>, base: <base tree>,
//         parts: [{ key, budget_bank1, prompt }] }   prompt = the approved proposal, with addresses and the research output path
const SCHEMA = {
  type: 'object',
  properties: { patch_file: { type: 'string' }, summary: { type: 'string' }, measurements: { type: 'string' }, sizes: { type: 'string' } },
  required: ['patch_file', 'summary', 'measurements', 'sizes'],
}
phase('Build')
const out = await parallel(args.parts.map(p => () => agent(
  `Read ${args.brief} (rules, base, decisions); the owner's rules are in ${args.repo}/.claude/agents.md. You build ONE part: ${p.key}.
Base: ${args.base} (copy it to ${args.sp}/b/${p.key}/tree with rsync excluding .git, out and .venv, then ln -sfn ${args.repo}/.venv into it). Full suite: sh ${args.repo}/.claude/skills/cyberbox-build-check/pcheck.sh <tree> 4. Bank-1 budget for this part: ${p.budget_bank1} B.
Bit-identical audio/pixels/timing unless the brief records the owner's approval. A test that fails on the base and passes on yours.
Deliver ${args.sp}/b/${p.key}/${p.key}.patch (diff -ruN from the base, dry-run checked on a fresh copy).
${p.prompt}`,
  { label: `build:${p.key}`, phase: 'Build', schema: SCHEMA, agentType: 'cyberbox-builder' })
  .then(r => ({ key: p.key, ...(r || { summary: 'no result' }) }))))
return out
