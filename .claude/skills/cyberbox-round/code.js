export const meta = {
  name: 'cyberbox-code',
  description: 'CYBERBOX: all the code of a round into the one codebase, one builder per approved part, in parallel. No proving here: checks.js does it once everything is in',
  phases: [{ title: 'Code', detail: 'one cyberbox-builder per part' }],
}
// args: { repo: <repo root>, brief: <path to BRIEF.md>,
//         parts: [{ key, files, budget_bank1, prompt }] }   prompt = the approved proposal, with addresses and the research output path
const SCHEMA = {
  type: 'object',
  properties: { files_changed: { type: 'array', items: { type: 'string' } }, summary: { type: 'string' }, sizes: { type: 'string' }, existing_test_hunks: { type: 'string' }, not_done: { type: 'string' } },
  required: ['files_changed', 'summary', 'sizes', 'existing_test_hunks', 'not_done'],
}
phase('Code')
return await parallel(args.parts.map(p => () => agent(
  `Read ${args.brief} (rules, decisions, file owners); the owner's rules are in ${args.repo}/.claude/agents.md. You write ONE part: ${p.key}, directly in the repo ${args.repo}. Your files: ${p.files}. Bank-1 budget: ${p.budget_bank1} B.
Bit-identical audio, pixels and timing unless the brief records the owner's approval. Build and run in a snapshot of the repo, as the brief says.
Write the code and new test files (they fail on the base and pass on yours), check that dev and RELEASE build, run each NEW test once, and stop. No neighbouring suites, no mutation runs, no full suite: independent checks do that once all the parts are in.
${p.prompt}`,
  { label: `code:${p.key}`, phase: 'Code', schema: SCHEMA, agentType: 'cyberbox-builder' })
  .then(r => ({ key: p.key, ...(r || { summary: 'no result' }) }))))
