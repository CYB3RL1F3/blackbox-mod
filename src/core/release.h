/*
 * A PUBLIC build: `RELEASE=1 ./build.sh`. Two things differ from the builds that go on the test unit:
 *   - the version reads as the release's name, not the letter of a test build;
 *   - the raw USB peek / poke (usbdev.c) is left out. It reads and writes any address in the machine, bank 1's flash
 *     controls included, which is how a unit can be killed for good; it is a development tool and nothing more.
 * The name of the first release under this scheme (2026-10-13): JOEBOX 1. Eight characters is the most a
 * knob-page header shows before it wraps (cpu.c), so the name and its number have to fit in that. The second: JOEBOX 2. The third: CYBERBOX (pad / sequence colours and names, the Wavetable pad mode); CYBER V2 its second version. CYBER2.3 (MOD sequences and the SEQ modulation source). CYBER2.5 (EUCLID sequences, the on-screen diagnostics). CYBER2.6 (ratchets, slice Direction, LIVE REC). CYBER2.7 (MOD SEQ, free takes, the grey needle, CC full range). CYBER2.8 (Clips Order, .clip and .seq files). CYBER2.9 (Main+: a pad's own filter and delay; one LFO button). CYB2.10, one letter short of the rest to stay inside eight (.clipgrp and .seqgrp files, the pad delay's Mode, projects past 1,900 notes). CYB2.11 (FX files, Reverse as a target, UNDO of the pads' files, COLOR on PADS and SEQ). CYB2.12 (Gran+, Freeze and Scan, the macros, Clip Speed, Texture, PGM Out).
 */
#ifndef RELEASE_H
#define RELEASE_H

#ifndef RELEASE_NAME /* a test build for the unit passes its own: RELEASE_NAME="JB3 T1" ./build.sh */
#define RELEASE_NAME "CYB2.13"
#endif
_Static_assert(sizeof RELEASE_NAME - 1 <= 8, "a release name is eight characters at most: longer wraps on a knob page");

#endif
