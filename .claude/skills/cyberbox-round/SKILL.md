---
name: cyberbox-round
description: Orchestrate a CYBERBOX release round from research to release. Covers owner approval, a shared brief, parallel builders, then merge, provers by area, a fix loop, the final check and the release. Includes Workflow templates for the build wave and the merge-and-prove stage. Use when starting a new version (2.x) or any multi-part change.
---

# A release round

1. **Research.** Launch `cyberbox-researcher` agents, one per area, for example FX and modulation, pitch, granular, delay and reverb, EQ, keys and sequencer, master bus, screens.
   - Ask each for options with measured gains, **bit-identical yes/no**, bank-1 bytes and risks.
   - Show the owner a short table per area. The owner approves item by item, and only approved items get built.
   - Write the approvals into the brief, with the owner's words.
2. **Brief.** Write `<scratchpad>/<round>/BRIEF.md` with:
   - the paths: scratchpad, repo (read-only) and base tree;
   - the toolchain;
   - the hard rules, as a short list from `.claude/agents.md`;
   - each part: its key, what it does, the research output path and its **bank-1 budget**. The budgets together must stay under the **dev build's** free space (785,651 B minus the dev image; it is about 124 B bigger than RELEASE, and the link holds both builds to the same limit). That was 520 B on 2.4. Keep about 16 B in reserve for `B2_ID` jitter;
   - the orchestrator's decisions, including risks you choose not to take (for example, "large DMA2D fills stay stock").
3. **Build.** Run `build-wave.js` from this folder with the Workflow tool:
   ```
   args = { repo, sp, brief, base, parts: [{ key, budget_bank1, prompt }] }
   ```
   - Group parts into waves of at most about 4 builders, because the machine is shared.
   - Read every result:
     - Did it keep bit-identity, and how was that proved?
     - What was dropped, and why?
     - Were any tests relaxed?
     - What are the sizes?
   - Decide on anything a builder left open, and record that decision in the merge brief.
4. **Merge and prove.** Run `merge-prove.js` with:
   ```
   args = { repo, sp, brief, name: 'CYBER2.x' }
   ```
   - The brief must list the patches **in merge order**, and the known overlaps (files touched by more than one patch).
   - Edit `AREAS` to fit the round.
   - Only one barrier is needed: after the merge. The provers run in parallel. The fix loop allows at most 2 rounds, and each re-proof re-runs the whole area.
5. **Release.** Only if every area passes, follow the skill `cyberbox-release`.
6. **Tell the owner:**
   - the measured gains, in a few lines;
   - what was dropped, and why;
   - what to test on the unit, and which readings to send back.

## Talking to the owner during a round
- Short updates when something happens: a builder done, a finding, a change of plan.
- When asked for "%", give a percentage, what is left, and a time estimate. Each builder or prover takes about 1–2 hours.
- Never present a builder's claim as proven before the provers have passed.
- Background work notifies on its own, so don't poll.
