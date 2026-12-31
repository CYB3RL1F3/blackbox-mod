---
name: cyberbox-release
description: Package a CYBERBOX release once the checks and the unit tests are green and the owner's unit runs the test build. Covers checking the repo is identical to the tested copy, building RELEASE, checking the installer size limit, packaging into out/CYBER-V<x>/ with SHA256SUMS, CHANGELOG and a backup, and telling the owner. Never commits. Use for every release.
---

# Releasing (owner-approved procedure)

**Package only when every check passed, the unit tests are green and the owner said the test build works on their unit.** Otherwise don't package; report it instead.

1. **Back up and check.**
   - Make a backup of the repo's working tree. Uncommitted work is normal here: the owner commits themselves.
   - Check `git status` and `git log -1`. HEAD must still be the owner's last known commit (see the auto-memory), and the working tree must differ from the round's starting backup only by this round's changes (compare with the step-2 excludes). Any other change (a new owner commit, an owner edit) means stop and ask the owner.
   - Don't commit, stage or stash anything.
2. **Check that it is the code that was proven.** The code is already in the repo (one codebase). Compare it with the copy the final unit-test run used:
   ```sh
   diff -rq --exclude=.git --exclude=out --exclude=.venv --exclude=__pycache__ --exclude=ghidra --exclude='*.dylib' --exclude='out_*.log' --exclude=.claude --exclude=.DS_Store <repo> <tested copy>
   ```
   - **Identical** (or only the README differs; no test reads it): don't run the suite again.
   - **Any other difference:** run the tests of the features it concerns first.
3. **The owner's OK on the unit.** They have tried a test-named build of this same code (both files) and said it works. If the code changed after that build, say so and give them a new one.
4. **Set the name.** Check that `src/core/release.h` `RELEASE_NAME` is the new name (`CYBER2.x`, 8 characters at most).
   - When the owner wants a fix to go into a version that has already shipped (as with the red figures in 2.4), rebuild that version under the same name and replace `out/CYBER-V<x>/` and its backup. A point number like `CYBER2.4.1` wouldn't fit the 8 characters anyway.
5. **Build:**
   ```sh
   RELEASE=1 BANK2_NEW=1 ./build.sh && python3 patch.py solo slice duck chord cond filter cpu od comp seqfix fx2 munchi master fault cave
   ```
6. **Size check.** The patched `BLACKBOX.bin` must be **≤ 785,651 B**. If it is bigger, stop.
7. **Package** into `out/CYBER-V<x>/`:
   - `BLACKBOX.bin`: the patched image from `out/solo+…+cave/`.
   - `BBEXTRA.BIN`: from `out/`.
   - `SHA256SUMS.txt`: `shasum -a 256 BLACKBOX.bin BBEXTRA.BIN`.
   - `CHANGELOG.md`: its header states the name on the unit, then **the exact sizes and sha256 of the packaged files**. Recompute them from the files in the folder, never copy them from an earlier build. After that come the features and changes with measured gains, what was dropped and why, the install note ("the two files are a pair: copy both"), and "tested only in the emulator".
   - Any screenshots the CHANGELOG mentions.
8. **Back up** the package into `~/CYBERBOX-backups/CYBER-V<x>/`.
9. **Clean up.** Delete build logs from the repo root (`out_build.log`, `out_host.log`, `out_patch.log`). Leave `out/` (git-ignored).
10. **Tell the owner:**
    - the folder;
    - the sizes against the limit;
    - what changed;
    - what to test on the unit;
    - that nothing was committed.

    Update the project auto-memory with the release, its shas, and what is still pending.

Never put firmware images, `BBEXTRA.BIN` or disassembly into git (`.gitignore` covers `*.bin` and `out/`).
