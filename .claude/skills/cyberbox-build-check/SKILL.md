---
name: cyberbox-build-check
description: Build, patch, test and size-check the CYBERBOX firmware (dev and RELEASE builds, the 15 patch sets, full suite run in sequence or in parallel, installer size limit). Use whenever a tree has to be built or its test suites run.
---

# Build, patch, test, size-check

## Toolchain (this Mac)
```sh
export PATH=$HOME/.local/arm-gnu-toolchain-15.2.rel1-darwin-arm64-arm-none-eabi/bin:$PATH
```
- **Python:** the repo's `.venv` (unicorn, capstone, numpy, pyghidra). In a scratch tree, symlink `.venv` to the repo's.
- **Ghidra 12.2** needs JDK 25+. pyghidra finds Java from `PATH`, and `ghidra/*.py` read `GHIDRA_INSTALL_DIR`:
  ```sh
  export JAVA_HOME=$HOME/.local/jdk-25.0.5.1+2/Contents/Home GHIDRA_INSTALL_DIR=$HOME/.local/ghidra_12.2_PUBLIC
  export PATH=$JAVA_HOME/bin:$PATH
  ```
- **Don't use Homebrew here.** It is an Intel install under Rosetta and fails. Use official arm64 archives in `~/.local`.
- **Shells started by Claude may not have read `~/.zshrc`.** Export the paths in the command itself.
- **The stock image** goes in `firmware/BLACKBOX-3.1.9.bin`. It is never committed.

## Build
```sh
./build.sh                    # dev build (what ./check.sh uses: it must link too)
RELEASE=1 ./build.sh          # release build
RELEASE=1 BANK2_NEW=1 ./build.sh   # release build, as the release skill runs it
python3 patch.py solo slice duck chord cond filter cpu od comp seqfix fx2 munchi master fault cave
```
`BANK2_NEW` only matters where `card-backup/BANK2-3.3.z-payload.bin` exists (it doesn't in this repo): it lets the build and tests use this build's own bank 2 instead of that recorded unit payload. Every build writes `out/BBEXTRA.BIN`.

Outputs:
- the patched image: `out/solo+slice+duck+chord+cond+filter+cpu+od+comp+seqfix+fx2+munchi+master+fault+cave/BLACKBOX.bin`;
- the bank-2 payload: `out/BBEXTRA.BIN` (= `out/bank2.bin`);
- `out/cave.elf` and `out/cave.map`;
- `out/dead1.bin` and `out/dead2.bin`.

Sizes: `arm-none-eabi-size -A out/cave.elf | grep -E 'cave|bank2|b2head|dead'`.

## Size limits (check every time)
- **RELEASE patched `BLACKBOX.bin` ≤ 785,651 B.** That is the SD installer's limit; above it, "Unable to verify". `src/link/cave.ld.in` (`CAVE LENGTH`) and `test_imagesize.py` enforce it.
- **The dev build must link, under the same limit.** Its cave is about 124 B bigger than RELEASE, so it is the real limit (2.4: 520 B left, against 644 B for RELEASE).
- **DEAD1 and DEAD2 must not outgrow their regions.** The link fails if they do.
- **BBEXTRA.BIN must fit sectors 0-5** (`B2_LIMIT` 0xC0000 = 768 KiB). The BANK2 region in `src/link/cave.ld.in` fails the link above it. `test_bank2.py` checks it, and `test_b2load.py` checks that the loader never erases sector 6 or 7.

## Tests
- **Sequential:** `./check.sh` (dev build + patch + every `tests/*/test_*.py`; prints only failures).
- **Parallel:** `sh <repo>/.claude/skills/cyberbox-build-check/pcheck.sh <tree> 4` (bundled here; `<repo>` is the repo root). If `patch.py` fails, it stops instead of testing an old image. It builds, patches, rebuilds `host/` and runs the slowest suites first. Its last line reads "N suites (N ran), M failed".
  - It writes `out_build.log`, `out_host.log` and `out_patch.log` in the tree root: delete them afterwards.
- **One suite**, after a build and patch, from the tree root: `.venv/bin/python -B tests/<family>/test_x.py`.
- **`test_savexml` takes about 7 minutes.**
- **Shared machine:** use at most 4 jobs per agent.
- **New behaviour** needs a test that fails on the base and passes on the new tree.
