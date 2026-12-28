---
name: cyberbox-round
description: Orchestrate a CYBERBOX release round from research to release, in the owner's order. All the code goes into the one codebase first, then one independent check per feature and all the unit tests at the same time, with fixes, then the build and its verification, a test build on the owner's unit, and the release. Includes Workflow templates for the code and check stages. Use when starting a new version (2.x) or any multi-part change.
---

# A release round

**The owner's order (28 Dec 2026):** implement; check each feature concerned and run all the unit tests in parallel, fix what fails; everything green: build; verify the build. Never test a part, merge, then test it again.

1. **Research.** Launch `cyberbox-researcher` agents, one per area, for example FX and modulation, pitch, granular, delay and reverb, EQ, keys and sequencer, master bus, screens.
   - Ask each for options with measured gains, **bit-identical yes/no**, bank-1 bytes and risks.
   - Show the owner a short table per area. The owner approves item by item, and only approved items get built.
   - Write the approvals into the brief, with the owner's words.
2. **Brief.** Write `<scratchpad>/<round>/BRIEF.md` with:
   - the paths: scratchpad, repo, and the backup of the repo made before the round (the base for comparisons);
   - the hard rules, as a short list from `.claude/agents.md`;
   - each part: its key, what it does, its research output, **the files it owns** and its **bank-1 budget**. The budgets together must stay under the free space of the tighter build, with about 16 B kept for `B2_ID` jitter;
   - the existing tests the owner allowed to change, and why;
   - the orchestrator's decisions.

   Put the shared contract between the parts (headers, stubs, hooks) in the repo first, building, so that every part can be written at the same time.
3. **All the code.** Run `code.js` from this folder with the Workflow tool:
   ```
   args = { repo, brief, parts: [{ key, files, budget_bank1, prompt }] }
   ```
   - Builders write code and their new test files, build, run those tests once and stop.
   - When they are done: build dev and RELEASE once, check the sizes, set `RELEASE_NAME`, write the README lines, compare every changed existing test with the approved list, back up the repo. No test run here.
4. **The checks and the unit tests, at the same time**, on copies of the finished code.
   - The checks: run `checks.js` with `args = { repo, sp, brief, name: 'CYBER2.x', areas: [{ key, files, tests, what }] }`. One checker per feature. `tests` lists the feature's new tests and the existing ones it concerns: each test file belongs to one area only.
   - The unit tests: `EXCLUDE="<every file in the areas' tests>" sh .claude/skills/cyberbox-build-check/pcheck.sh <copy of the repo> 4`, in the background. Use fewer jobs when the checks fill the machine. Watch both for failures, don't wait for the end.
   - **A unit test fails:** find out why. The code is wrong: fix the code. The test is confirmed to be the problem (the owner asked for that change, or its harness is broken): update it, as strict as before. Re-run it.
   - **A feature fails:** stop its check and the unit tests, fix in the repo, take a new copy, then run what the fix concerns and the tests that had not run yet.
   - Everything green: go on.
5. **Build and verify.** Dev and RELEASE, sizes, free bytes, the pair's checksum. A fix that changes the firmware: the checks and tests of the features concerned run again, then build and verify again.
6. **The unit.** That build goes to the owner under a test name (both files, a short list of what to try).
7. **Release** after their OK: the skill `cyberbox-release`.
8. **Tell the owner:**
   - the measured gains, in a few lines;
   - what was dropped, and why;
   - what to test on the unit, and which readings to send back.

## Talking to the owner during a round
- Short updates when something happens: a stage done, a finding, a change of plan.
- When asked for "%", give a percentage, what is left, and a time estimate.
- Never present a builder's claim as proven before the checks have passed.
- Background work notifies on its own, so don't poll.
