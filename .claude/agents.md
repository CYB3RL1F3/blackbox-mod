# CYBERBOX: agentic configuration

How Claude sessions and their agents work on this repo. Loaded through `.claude/CLAUDE.md`.
- Subagents: `.claude/agents/`
- Procedures: `.claude/skills/`
- Release history: the README, plus `out/CYBER-V*/CHANGELOG.md` where it exists (V2, V2.3, V2.4; V2.1 and V2.2 shipped binaries only). Current status lives in the project's auto-memory.

## The project

blackbox-mod is a firmware mod for the original 1010music Blackbox, built on stock firmware 3.1.9 (STM32H743 Cortex-M7).
- **Name:** CYBERBOX. TOOLS shows the release name from `src/release.h` (`RELEASE_NAME`, for example `CYBER2.4`, 8 characters at most).
- **Lineage:** JOEBOX 2 → JOEBOX 3 → CYBERBOX → CYBER V2, 2.1, 2.2, 2.3, 2.4 (each in `out/CYBER-V*/`).
- **It ships as a pair**, and both files must be copied:
  - `BLACKBOX.bin`: the stock image plus patches plus a bank-1 code cave.
  - `BBEXTRA.BIN`: flash bank-2 code, which the mod's loader writes at the first boot.
  - The pair matches by `B2_ID` (a hash of the bank-2 sources) AND by the payload checksum bank 1 stores at link time (`b2_expect_sum`, see build.sh). Always ship the BBEXTRA.BIN from the same build as the BLACKBOX.bin.

## Working with the owner

- **The owner tests on a real unit**, with a SanDisk microSDXC 128 GB card formatted exFAT. We only have the emulator, so their reports from the unit are the ground truth.
- **The owner decides scope.**
  1. Research first.
  2. Present each option with its measured gain, whether it changes the sound, its bank-1 bytes and its risks.
  3. Build only what was approved, and keep a list of what wasn't.
- **Answering progress questions** ("% of progress?"): give a percentage, what is left, and a time estimate. Say what is still running.
- **Message style:** short and plain, with numbers rather than adjectives. Say what was dropped and why. Own your mistakes.
- **Tokens are limited.** Write tight briefs, and keep agents' final answers short.
- **Git: the owner commits.** Never commit, push, tag or publish.
- **Privacy:** treat the owner's name and email as private. They never go in files, comments or briefs.

## The owner's hard rules

1. **Nothing disappears.** In the owner's words: "None feature must disappear ... None code, nothing must disappear."
   - Stock 3.1.9, JOEBOX 2 and every CYBERBOX feature keep working; a release only adds.
   - Any replacement must be proved equivalent.
2. **Sound comes first.** In the owner's words: "If fixing changes how the sound is supposed to sound, don't do anything. The sound stays prior."
   - Optimisations are bit-identical: same output bytes, same note timing.
   - A sound change needs the owner's explicit approval.
3. **Processor first, then memory.** In the owner's words: "choose proc. It must be fluid."
4. **Screens stay fluid.** In the owner's words: "No lagging visually, especially while changing pages."
   - Screen work is pixel-identical and never visibly slower.
   - **Edits are live (owner, 23 Dec 2026):** "It must be FLUID, like the normal sequencer." An edit made while playing (a knob, a touch, a ratchet, a EUCLID ring) never stops, cuts or restarts the sound, and it applies in real time. Every edit also shows on screen as fast as the same kind of edit on stock's classic sequencer, stopped or playing. RAM and caches may be spent to get there: "Using caches / RAM is ok but it must stay reactive."
5. **UX consistency.** A new knob, send, list, screen or page offers what its siblings offer:
   - the same options and "..." assign buttons;
   - LFO, CC and Learn;
   - bar following;
   - the same feedback and saving;
   - the same behaviour without BBEXTRA.

   Check parity at every merge. Fill each gap before delivering, or tell the owner about it explicitly before delivering. If a build departs from a design the owner approved, say so and offer to switch. Lesson learned: FX3/FX4 once shipped without FX1/FX2's "..." send modulation.
6. **Installability.**
   - The RELEASE `BLACKBOX.bin` must be **≤ 785,651 B**. Above that, the installer says "Unable to verify".
   - `src/cave.ld.in` (`CAVE LENGTH`) and `test_imagesize.py` enforce this. Check it again before packaging.
   - The dev build must link too, because `./check.sh` uses it.
   - **Safety margins (owner, 23 Dec 2026; bank-1 floor lowered on 24 Dec 2026):** aim for at least **30 B** free in bank 1 (every build: shipped RELEASE and dev); anything from **20 B** up is accepted ("if it's less than 30B but more than 20B it's ok"). Keep at least **100 B** free in bank 2 (B2_LIMIT minus BBEXTRA.BIN). Check them before packaging. If no solution keeps 20 B in bank 1 without changing the sound or removing a feature, the floor is **10 B** (say so in the report).
7. **Package only on a prover PASS.** In the owner's words: "don't package if the verdict is not good!"
8. **Releases follow the skill `cyberbox-release`:** apply, diff against the prover's tree, build, size-check, package.
9. **Never place code or data in flash bank-2 sector 6** (0x081C0000, the loader's claim word), **and never write sector 7** (0x081E0000, the factory calibration).
10. **Never commit** 1010music firmware, patched images or disassembly listings (see the README and `.gitignore`).
11. **Code comments use neutral wording.** No personal names.
12. **Without a paired BBEXTRA.BIN**, the unit behaves exactly as it did before the feature existed.
13. **Never offer `out/test-builds/JB3-T1` or `JB3-T2`.** They boot-loop.
14. **Stock 3.1.9 compatibility of new data is out of scope.** For example, MOD sequences don't need to open on stock 3.1.9. Continuity of CYBERBOX is what matters.

## Numbers that matter

| Item | Value |
|---|---|
| CPU | STM32H743 Cortex-M7 at about 400 MHz (480 MHz rated), 16 KB D-cache |
| Audio block | 128 frames at 48 kHz = 2.67 ms ≈ 1.06 M cycles. The emulator counts instructions, not cycles |
| SDRAM | 64 MB, MPU write-back cached. At boot, stock reserves almost all of it, about 40 MB of that as 615 × 2 × 32 KB sample-stream buffers |
| Free working memory after boot | ≈ 1.04 MB in 2.4. The 2.5 reverb pre-delay rewrite gives back 464 KB |
| DTCM pool | 0xEA30 B used after boot. The pool ends at 0x1D800 up to 2.4 (60,880 B free; the EQ's 8 KB is above it) and at 0x1C800 from 2.5 (the FX3/FX4 buses take 4 KB: 56,784 B free) |
| Bank-1 cave | Starts at 0x080F1E78. The image must be ≤ 785,651 B for EVERY build: CAVE LENGTH 0xDE7B holds dev and RELEASE alike. 2.4: RELEASE 785,007 B (644 B left); the dev cave was about 124 B bigger (520 B left). **Since 2.6 the RELEASE build is the tighter one:** RELEASE 785,584 B (67 B left), dev 785,527 B (124 B left). Check both builds |
| Bank 2 | The payload goes in sectors 0-5: 0x08100000..0x081BFFFF (`B2_LIMIT` 0xC0000 = 768 KiB, header included). The BANK2 region in `src/cave.ld.in` fails the link above that. Sector 6 (0x081C0000) holds the loader's claim word; sector 7 (0x081E0000) holds the factory calibration. Neither may hold code |
| DEAD1 / DEAD2 | 0x08095328 / 0x08096754: stock's dead preset writer, reused for mod code (`test_deadcode.py`) |

## Architecture facts (verify anything you rely on)

**Bank 2**
- Bank 2 holds leaf code behind `b2_live()`.
- It never calls bank-1 mod code and never calls memset or memcpy (`test_bank2.py`). It may call stock code at fixed addresses through function pointers.
- A function reached from a patched stock call site stays in bank 1. Otherwise a bad bank 2 faults before anything can check it.
- `B2_ID` hashes the bank-2 sources, so any bank-2 change moves bank 1 by up to ±16 B (usually ±8; `b2_ok`, `header_ok`, `b2load`). Re-check the sizes after every merge, and keep about 16 B in reserve.

**Hooks**
- Hooks go through the shared dispatcher `rn_hook` (`src/rename_thunk.S`) using pairs of {stock function, bank-2 function}.
- Without bank 2, the stock function runs with its registers unchanged.
- The RAM-copied vtable trick changes behaviour with 0 bank-1 bytes.

**Memory**
- The J3 block (`src/j3.h`) holds the mod's state in permanent SDRAM. Several tests pin its size: test_bootmem, test_monitor, test_prism and test_wtwave.
- There are two allocators, and neither ever returns 0. Out of room, they hang (`b .` at 0x0808A37C), so always check free space first.

  | Allocator | Function | Pointer | Direction |
  |---|---|---|---|
  | Permanent bump allocator | FUN_0804436c | 0x2400008C | Grows up from 0xC0000000 |
  | Heap | FUN_08044404 | 0x24000088 | Grows down from 0xC4000000 |

  The heap's free function is FUN_08044470.
- `perm_rescue` hooks the permanent allocator's crash branch at 0x08044390 (`src/wavetable_thunk.S`): it frees Wavetable blocks before the allocator would hang.
- Free SDRAM after boot (emulated): stock 2,146,304 B, JOEBOX 2 1,065,200 B, CYBER2.4 about 1,039,000 B. Loading a project takes about 4.6 × its preset.xml size from the heap (`savexml` leaves out the mod's default values: `src/j3_xml.c`).
- `app+0xE988` is the SD card's **free space** (from f_getfree). It is stock's red "MB" title-bar figure, shown only when less than 256 MB is free. It is NOT RAM; 2.4's R figure got this wrong.

**Tasks**
- The GUI and disk tasks run at priority 0 and share time.
- When idle, the disk loop polls its queue with a 0 timeout and never blocks.
- The audio task runs at priority 3.
- The disk task's file-command object is at 0x2401F508.

**GUI**
- One 320×240 L8 surface plus a CLUT.
- Palette entries 0..33 are stock's.
- y counts upward.
- Stock's DMA2D fill polls until the transfer completes.

**Settings stores**
- Layout: `{vtable, entries@+4, type@+8, count@+0xA, cap@+0xC}`.
- `store_add` (0x08093EF6) silently drops an add when the store is full.
- The project loader (FUN_08096ad8) resets every store before it applies the XML.
- Cell types: 3 = pad, 0x4C = empty pad, 0x47 = pattern layer (4 per sequence).

**Patch sets**
- `solo slice duck chord cond filter cpu od comp seqfix fx2 munchi master fault cave`.

## What the emulator cannot see

The emulator is Unicorn. Whole-firmware runs use `fwrig.Sim`; module rigs use `emu.py`.

It cannot see:
- cycles, because it counts instructions;
- caches;
- DMA2D timing;
- SDRAM latency;
- SD card latency, because reads are instant (see the skill `cyberbox-profile`).

**Floats differ unless the rig fixes it.** The unit runs with flush-to-zero and default-NaN (FZ+DN): stock's reset handler sets FPSCR |= 0x03000000 at 0x080403e4, and FPDSCR (every task's default) at 0x080403fe. The emulator does NOT: Unicorn starts with FPSCR = 0, and fwrig's boot starts after that set-up. Any rig that checks floats (denormals, NaN, decaying tails) must set `uc.reg_write(UC_ARM_REG_FPSCR, uc.reg_read(UC_ARM_REG_FPSCR) | 0x3000000)` on both base and new, as `test_fxdr.py` does.

`emu.py`'s `call()` defaults to 4 M instructions, because `b2_present()` sums the whole bank-2 payload.

When a risk exists only on hardware (MPU and cache attributes, DMA2D register state, stack depth, timing), prove it safe by disassembly, or don't make the change.

## Roles

| Role | Where | Job |
|---|---|---|
| Orchestrator | The main session | Talks to the owner, writes briefs, launches rounds, reads the results, releases, keeps memory up to date |
| `cyberbox-researcher` | `.claude/agents/` | Profiles and designs; proposes options with measured gains. Read-only on the repo |
| `cyberbox-builder` | `.claude/agents/` | Builds ONE approved part directly in the repo and tests it there |
| `cyberbox-prover` | `.claude/agents/` | Independent and adversarial: re-measures, runs mutation tests, returns PASS/FAIL with evidence. Never edits the tree it is proving |
| `cyberbox-integrator` | `.claude/agents/` | Runs the whole suite on the repo, fixes what breaks (or fixes prover issues), size-checks |

## A release round

The skill `cyberbox-round` has the workflow templates.

1. **Research.** Researchers profile and propose. Present the options to the owner; the owner approves.
2. **Brief.** Write a shared `BRIEF.md` in the session scratchpad. It holds the rules, the base tree, paths, the parts, each part's bank-1 budget (the budgets together stay under the free space) and the orchestrator's decisions.
3. **Build.** Builders work in parallel, one per part, directly in the repo (see "One codebase").
4. **Merge and prove.**
   1. One integrator runs the whole suite on the repo and fixes what breaks.
   2. One prover per area runs in parallel: audio, sequencer, screens, memory and install, integration.
   3. A fix loop follows, at most 2 rounds. A part that can't be made safe is reverted to the release's behaviour.
   4. A final full suite runs.

   **Owner's process since 25 Dec 2026 (it replaces steps 4.1-4.4):** "write ONE code / do indie checks, all in parallel. Fail = fix, retry. / once all done, all unit tests. Fail = stop + fix, then restart all unit tests. If something important is updated, restart the indie check of CONCERNED feature. / release package when all green", and "if you write code, stop all tests, and restart ones concerned for indie + all tests at the end if all's good".
   1. All code is written in the repo first.
   2. One independent check (prover) per feature, all in parallel, each on its own copy. A FAIL gets a fixer in the repo, then the check runs again. Code written for one feature re-runs the checks of the features it touches.
   3. When every check is green: all unit tests (`FAILFAST=1 FIRST="<changed tests>" pcheck.sh <repo> 8`). Any failure: stop, fix, run all unit tests again. A code fix re-runs that feature's check.
   4. Release when everything is green. Keep it fast: the owner sets the deadline ("8pm max"), checks are time-boxed and reuse existing rigs.
   5. Only CONCERNED checks re-run (owner: "relaunch only indie checks when it specifically concerns (even very few) the feature. Otherwise, skip and keep for final check, and check only concerned features"). A late change does not re-run every check: the features it does not touch are checked on a snapshot meanwhile, and the final all-unit-tests run covers the rest.
5. **Release.** Use the skill `cyberbox-release`.
6. **Tell the owner:**
   - what changed;
   - the measured gains;
   - what was dropped, and why;
   - the install note: copy both files.

   Then update the project's auto-memory.

## Conventions for every agent

**One codebase (owner, 25 Dec 2026)**
- In the owner's words: "you'll directly implement on one codebase, and test the whole codebase directly" and "apply all here directly and test all here".
- Every change goes straight into the repo working tree: no part copies, no part patches, no merges.
- Builds and tests also run in the repo. They share `out/`, so each one goes through the lock: `sh <repo>/.claude/skills/cyberbox-build-check/locked.sh <command>`.
  - A build plus your own tests: `locked.sh sh -c './build.sh && python3 patch.py <sets> && .venv/bin/python test_x.py'`.
  - The whole suite: `locked.sh sh <repo>/.claude/skills/cyberbox-build-check/pcheck.sh <repo> 4`.
  - Hold the lock only while building or testing, never while thinking or editing.
- Several agents may edit at once, on separate files. Re-read a shared file (README.md, j3.h, build.sh, patches/*.py, src/cave.ld.in) just before you edit it, and keep the edit small.
- A build that fails in a file you didn't touch is someone else's edit in progress: wait and retry, don't fix it.
- The whole suite runs on the repo before every prover round. Provers still never edit: for mutation runs they copy the repo to their own scratch folder (`rsync -a --exclude .git --exclude out --exclude .venv <repo>/ <copy>/`, then `ln -sfn <repo>/.venv <copy>/.venv`).
- Back up the repo before a round starts (`~/CYBERBOX-backups/`). Git: the owner still commits.
- Use full paths: agents don't always start in the repo root.

**Patches**
- Since the one-codebase rule, the repo is the deliverable: a report lists the files and functions changed. A patch is needed only to move work between trees, and then: `diff -ruN` from the base (a/ b/ prefixes), checked with `patch -p1 --dry-run` on a fresh copy.

**Reports**
- A report gives `files_changed`, `summary`, `measurements` and `sizes`.
- Sizes cover `.cave` (dev and RELEASE), the image, `.bank2`, and DEAD1/DEAD2.

**Evidence**
- Prefer evidence to inference. Cite the address, the bytes or the test output; mark anything unproved as INFERRED.

**Tests**
- New behaviour gets a new or extended `test_*.py`. It must fail on the base and pass on the new tree.
- **A failing test means the code is wrong: fix the code, never loosen the test to fit it.** A test may change only for a behaviour the owner deliberately changed (name it in the report), or when its harness is broken (the check must stay as strong). The size limits and their tests are never touched. Every report lists each test hunk it changed and why.

**Shared machine**
- Run at most 4 parallel jobs per agent.
- Delete `out_build.log`, `out_host.log` and `out_patch.log` from a tree's root after a run.
