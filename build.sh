#!/bin/sh
# Compile src/*/*.c into the code cave (bank 1) and, for the files listed in BANK2_SRCS, into flash bank 2.
# src/ has a folder for each family (src/README.md). A file's name is unique in src/: the lists below, and those in src/, name a
# file without its folder, so a file may move to another one and the image stays the same.
# Outputs: out/cave.elf, out/cave.bin (bank 1, spliced into the image by patch.py) and out/bank2.bin (bank 2,
# programmed to 0x08100000 - see BANK2.md).
# Munchi Delay's engine is IN by default since 3.2.m - it lives in bank 2, where ~900 KB is free, so the ~7 KB it
# costs no longer competes with anything. MUNCHI=0 ./build.sh leaves it out (its Type slot then reads "---").
#
# Two steps now, compile then link, because the linker script has to place objects BY NAME and gcc's one-shot
# compile-and-link gives them random temporary names.
set -e
cd "$(dirname "$0")"
mkdir -p out out/obj

# The files that live in bank 2. Leaf DSP only: nothing the engine reaches before bank 2 has been checked, and
# nothing holding state that bank 1 needs at boot.
BANK2_SRCS="prism confetti insert_dsp rev4 smash relapse motion tapescam splash_img transient fx2_room compm clip vhs filter_dsp s950 rta_dsp stretch_dsp tempo_dsp chop_dsp chop_place wt_dsp wt_voice padcol_draw wavelabel live_b2 seqclip_b2 padshape wtshape wtwave wtknob osc_dsp chopmode_b2 rename emptypad wavetable_b2 ccvis fxsend eqx crusher flanger fx34 seqsrc seqpage pitch_dsp"   # smash relapse motion: 3.3.o, for room in bank 1; splash_img: 3.3.t, the boot graphic (data only)
# BANK 2 IS FOR LEAF DSP ONLY. A function the firmware reaches through a patched call site must stay in bank 1,
# or a bad bank 2 faults before anything can check it - which is how 3.2.m's first cut would have boot-looped.
# munchi.o holds munchi_process, munchi_register, munchi_list and fx_screen_msg, all hooks, so it stays in bank 1;
# 3.3.y split Munchi's engine out into munchi_dsp.cpp, which goes up.
BANK2_OBJS="out/munchi_dsp.o"
BANK2_SRCS="$BANK2_SRCS touchload stepmod monitor gran_b2 dfill euclid"   # the sample browser's tap to load: GUI code reached only through a vtable bank 2 installs; monitor: the title bar readout, the same way
BANK2_SRCS="$BANK2_SRCS pixels"   # stock's outline / line / glyph draws without a set-pixel call per pixel (GUI, through pixels_thunk.S)
BANK2_SRCS="$BANK2_SRCS euclid_draw"   # the EUCLID editor's rings and panel (GUI only, called from bank 2)
BANK2_SRCS="$BANK2_SRCS ratchet_play"   # the ratchets' hits (audio: seqfix.c seq_play -> rt_play_b2, bank 2 live only)
BANK2_SRCS="$BANK2_SRCS liverec_eng liverec_xml liverec_ui"   # LIVE REC (src/liverec/liverec.h): reached only from bank 2 (seqsrc.c, seqpage.c, wavetable_b2.c)
BANK2_SRCS="$BANK2_SRCS insedit"   # a pad's insert / LFO 2-3 / Stretch edit reaches the engine at once (GUI: insert_thunk.S ins_post, rn_hook)
BANK2_SRCS="$BANK2_SRCS itcm"   # fast code: copies the functions src/b2/itcm.list names into ITCM once the pairing scan has passed (cpu.c b2_paired)
BANK2_SRCS="$BANK2_SRCS gridorder"   # 2.8: which corner of the 4 x 4 grids number 1 sits in (GUI, once a frame from wt_poll_b2)
BANK2_SRCS="$BANK2_SRCS saveload saveload_ui fragxml clipfile seqfile"   # 2.8: .clip and .seq files (saveload.h)
BANK2_SRCS="$BANK2_SRCS grp_ui colmenu clipgrp seqgrp"   # 2.10: .clipgrp and .seqgrp, a whole page as one file (saveload.h)
BANK2_SRCS="$BANK2_SRCS fxfile"   # 2.11: .fx1 .. .fx4, one FX as a file (saveload.h)
# 2.13: SCRIPT, a modulator written in TypeScript (src/scripts/script.h): the reader, both levels (disk task), then the interpreters (audio task)
BANK2_SRCS="$BANK2_SRCS script_files script_words script_types script_output script_names script_values script_operators script_functions script_classes script_statements script_declarations script_modules script_link script_errors"
BANK2_SRCS="$BANK2_SRCS script_plain_output script_plain_values script_plain_names script_plain_arrays script_plain_calls script_plain_operators script_plain_functions script_plain_declarations script_plain_statements script_plain_files script_plain_link"
BANK2_SRCS="$BANK2_SRCS script_run script_heap script_text script_numbers script_objects script_lists script_strings script_builtins script_math script_promises script_primitives script_calls script_faults script_operations script_machine"
BANK2_SRCS="$BANK2_SRCS scr_load scr_file scr_mem scr_xml scr_pack"   # .. its files: loading, the project's 16 scripts, their memory, preset.xml, Pack (disk task)
BANK2_SRCS="$BANK2_SRCS scr_eng scr_sound scr_curve"   # .. its engine: a call a block, the pad's sound, curves worked out ahead (audio task)
BANK2_SRCS="$BANK2_SRCS scr_ui"   # 2.13: SCRIPT's screens (scr_ui.h): the Script row, its way to the browser and back, the error box (GUI task)
BANK2_SRCS="$BANK2_SRCS padfx"
BANK2_SRCS="$BANK2_SRCS grain"
BANK2_SRCS="$BANK2_SRCS padfx_dsp pdmem"   # 2.9: a pad's own filter and delay, the delays' memory (audio)
BANK2_SRCS="$BANK2_SRCS revmod"   # 2.11: Reverse as a modulation target (audio: seqsrc.c, wavetable_b2.c, stretch_dsp.c; GUI: padfx.c, insedit.c)
BANK2_SRCS="$BANK2_SRCS page2"   # 2.9: the pad view's second pages, Main+ and LFO+ (GUI)
BANK2_SRCS="$BANK2_SRCS bigproj"   # 2.10: a project too big for the memory, read in pieces (disk task, patches/bigproj.py)
BANK2_SRCS="$BANK2_SRCS usbsleep"   # 2.9: the USB host's thread sleeps where stock spins (rename_thunk.S usbh_step / usbh_wait)
BANK2_SRCS="$BANK2_SRCS resample_b2"   # 2.10: the reverb's and the pitched stereo clips' resampler, both channels in a pass (audio; patches/fx2.py, filter.py)
BANK2_SRCS="$BANK2_SRCS pgm"   # 2.12: PGM Out, a project's MIDI Program Change (GUI task; Tools > MIDI)
BANK2_SRCS="$BANK2_SRCS macro maclist maclfo"   # 2.12: MAC1 .. MAC4, four knobs any setting can follow (audio: seqsrc.c, while one moves; GUI: Mute and Solo; the list of what one moves; 2.13: its LFO)
BANK2_SRCS="$BANK2_SRCS clipspd_ui txmod"   # 2.12: Clip Speed and Texture's knobs, the rows (GUI task; the sound is in stretch_dsp.c); the slots on Grain Size and Scatter
BANK2_SRCS="$BANK2_SRCS ccabs"   # 2.7: a CC slot moves the knob (GUI frame through monitor.c; the MIDI object's lookup swapped in a RAM vtable)

# The objects that go where stock's dead preset writer was (src/link/cave.ld.in DEAD1 / DEAD2: 1,512 and 896 bytes; the link
# fails if one outgrows its region). Plain bank-1 code: anything may go here, hooks included. rotate, modes_thunk,
# pads_thunk and seqmode_thunk moved out of the cave (12-22: DEAD1 grew by the rest of FUN_0809557c), unchanged, for room
# under the installer's limit (test_room.py).
DEAD1_SRCS="envmod seqmode rotate modes_thunk pads_thunk wavnext_thunk cond_thunk wavetable_thunk"
DEAD2_SRCS="meter seqlayer_thunk seqmode_thunk euclid_thunk"
# ... and five smaller ones: src/link/dead.list

# One id for both banks in a build, so bank 1 can tell a matching bank 2 from a stale one. It is a hash of the
# bank 2 sources and the per-file flags (src/link/cflags.list), NOT a timestamp: identical code has to give an
# identical id, or reflashing an older image would need bank 2 reprogrammed even though the payload up there is
# already right.
B2_ID=$(for b in $BANK2_SRCS; do cat src/*/"$b.c"; done | cat - src/munchi/munchi_dsp.cpp src/b2/b2head.c src/b2/itcm.list src/link/cflags.list src/b2/b2place.list src/b2/b2place.py src/xml/savexml.inc src/padfx/padfx_kern.inc src/clips/clipspd.inc | shasum -a 256 | cut -c1-8 | awk '{printf "0x%s", $1}')

CFLAGS="-mcpu=cortex-m7 -mthumb -mfloat-abi=hard -mfpu=fpv5-d16 -Os -ffreestanding -nostdlib -fno-builtin -Wall -Wextra -Werror -Isrc -DB2_ID=$B2_ID -DB2LOAD_WRITE=${B2LOAD_WRITE:-1}"

# The card loader (src/b2/b2load.c) programs bank 2 from the card file: proven on the test unit with 3.2.z, 2026-10-12.
# B2LOAD_WRITE=0 builds the read-only loader that came first (3.2.y), which only reads the file and reports.
# RELEASE=1 builds the public image: the version is the release's name (src/core/release.h) and the raw USB peek / poke
# is left out. Everything else is the same code.
[ "${RELEASE:-0}" = 1 ] && CFLAGS="$CFLAGS -DPUBLIC_BUILD=1"
# A test build for the unit carries its own name (8 characters at most, src/core/release.h): RELEASE_NAME="JB3 T1"
# (through a generated header: CFLAGS is split on spaces, and a name may have one)
rm -f out/obj/release_name.h
if [ -n "${RELEASE_NAME:-}" ]; then
  printf '#define RELEASE_NAME "%s"\n' "$RELEASE_NAME" > out/obj/release_name.h
  CFLAGS="$CFLAGS -include out/obj/release_name.h"
fi
# WT=0 / OSC=0: the Wavetable / Oscillator pad mode left out of the Mode list (a build that goes out before its engine is in)
[ "${WT:-1}" = 1 ] || CFLAGS="$CFLAGS -DWT_OFF=1"
[ "${OSC:-1}" = 1 ] || CFLAGS="$CFLAGS -DOSC_OFF=1"
# FAULT_SHOW=1: a crash or a watchdog reset draws its record on the screen and holds, instead of resetting (fault.c). RELEASE=1 builds it in unless FAULT_SHOW=0 is given:
# the release ships with the screen, under its own name (src/core/release.h). A plain dev build leaves it out.
if [ "${RELEASE:-0}" = 1 ] && [ -z "${FAULT_SHOW:-}" ]; then
  FAULT_SHOW=1
  CFLAGS="$CFLAGS -DFAULT_SHOW_RELEASE=1"
fi
[ "${FAULT_SHOW:-0}" = 1 ] && CFLAGS="$CFLAGS -DFAULT_SHOW=1"
# DIAG_RESTART=1 (with FAULT_SHOW): the card loader's restart shows its record (bbbbbbbb) for ~8 s first. Left out of the
# shipped CYBER2.5: with it, its RELEASE image is over the installer's limit (fault.c)
[ "${DIAG_RESTART:-0}" = 1 ] && CFLAGS="$CFLAGS -DDIAG_RESTART=1"
# USB_DIAG=1: TOOLS shows the USB device's state and the HSI48 error instead of the load (usbdev.c)
[ "${USB_DIAG:-0}" = 1 ] && CFLAGS="$CFLAGS -DUSB_DIAG=1"
# SLICE_DIAG=1: per-trigger rows for clip / slicer voices in SDRAM, read with measure/slice_diag.py (filter.c). Debug only.
[ "${SLICE_DIAG:-0}" = 1 ] && CFLAGS="$CFLAGS -DSLICE_DIAG=1"
# CPU_PROF=1: per-block section timings + the worst blocks, read with measure/cpu_prof.py (prof.c). Debug only.
[ "${CPU_PROF:-0}" = 1 ] && CFLAGS="$CFLAGS -DCPU_PROF=1" && CPPFLAGS_PROF=-DCPU_PROF=1
[ "${MUNCHI:-1}" = 1 ] || MUNCHI_FLAG=-DMUNCHI_OFF
arm-none-eabi-g++ $MUNCHI_FLAG $CPPFLAGS_PROF -mcpu=cortex-m7 -mthumb -mfloat-abi=hard -mfpu=fpv5-d16 -Os -ffreestanding -nostdlib -fno-exceptions \
  -fno-rtti -fno-threadsafe-statics -fno-use-cxa-atexit -fno-math-errno -std=gnu++17 -Wall -Werror -Wno-unused-function \
  -Wno-class-memaccess -Wno-unused-but-set-variable -Wno-unused-variable -Wno-unused-parameter -Isrc -isystem src/munchi/sys -c -o out/munchi.o src/munchi/munchi.cpp
arm-none-eabi-g++ $MUNCHI_FLAG -mcpu=cortex-m7 -mthumb -mfloat-abi=hard -mfpu=fpv5-d16 -Os -ffreestanding -nostdlib -fno-exceptions \
  -fno-rtti -fno-threadsafe-statics -fno-use-cxa-atexit -fno-math-errno -std=gnu++17 -Wall -Werror -Wno-unused-function \
  -Wno-class-memaccess -Wno-unused-but-set-variable -Wno-unused-variable -Wno-unused-parameter -Isrc -isystem src/munchi/sys -c -o out/munchi_dsp.o src/munchi/munchi_dsp.cpp
arm-none-eabi-objcopy --localize-symbol=memset out/munchi_dsp.o   # its own memset, not bank 1's (munchi_dsp.cpp)

# Fast code (src/b2/itcm.c): the bank-2 functions src/b2/itcm.list names ("object function" lines) are linked for ITCM. Their
# objects are compiled with one section per function, so the link can take them one by one.
ITCM_LIST=$(cat src/b2/itcm.list 2>/dev/null | grep -v '^#' | awk 'NF == 2')   # none: an empty list
ITCM_OBJS=" $(echo "$ITCM_LIST" | awk 'NF == 2 {print $1}' | sort -u | tr '\n' ' ')"
# Where bank 2's busiest functions sit in the instruction cache (src/b2/b2place.list, src/b2/b2place.py): their objects are compiled the
# same way, a section per function.
PLACED_OBJS=" $(python3 src/b2/b2place.py objects) "
# in the order of the names, whatever the folder: the link takes the objects in this order
by_name() { for f in "$@"; do echo "$(basename "$f") $f"; done | LC_ALL=C sort | cut -d" " -f2; }
OBJS=""
for f in $(by_name src/*/*.c); do
  b=$(basename "$f" .c)
  OPT=$(awk -v b="$b" '$1 == b { $1 = ""; print }' src/link/cflags.list)   # this file's own flags
  case "$ITCM_OBJS" in *" $b "*) OPT="$OPT -ffunction-sections";; esac   # fast code (src/b2/itcm.list)
  case "$PLACED_OBJS" in *" $b "*) SECT=-ffunction-sections;; *) SECT=;; esac
  arm-none-eabi-gcc $CFLAGS $OPT $SECT -c -o "out/obj/$b.o" "$f"
  OBJS="$OBJS out/obj/$b.o"
done
for f in $(by_name src/*/*.S); do
  b=$(basename "$f" .S)
  arm-none-eabi-gcc -mcpu=cortex-m7 -mthumb -mfloat-abi=hard -mfpu=fpv5-d16 -c -o "out/obj/$b.o" "$f"
  OBJS="$OBJS out/obj/$b.o"
done

# The linker script needs the bank 2 object list as a pattern it can match.
python3 src/b2/b2place.py > out/b2place.ld   # the placed functions, first in bank 2: what is placed is not taken again below
B2_PAT="INCLUDE out/b2place.ld"
for b in $BANK2_SRCS; do B2_PAT="$B2_PAT out/obj/$b.o(.text .text.* .rodata .rodata.*)"; done
for o in $BANK2_OBJS; do B2_PAT="$B2_PAT $o(.text .text.* .rodata .rodata.*)"; done
D1_PAT=""
for b in $DEAD1_SRCS; do D1_PAT="$D1_PAT out/obj/$b.o(.text .text.* .rodata .rodata.*)"; done
D2_PAT=""
for b in $DEAD2_SRCS; do D2_PAT="$D2_PAT out/obj/$b.o(.text .text.* .rodata .rodata.*)"; done
# 2.5: live.c's read-only tables (its .rodata, 16 bytes) fill DEAD2's last bytes: the same data, read the same way
# (through their addresses in literal pools), 16 bytes out of the cave, whose *(.rodata) no longer takes them
D2_PAT="$D2_PAT out/obj/live.o(.rodata)"
sed -e "s|@B2_OBJS@|$B2_PAT|" -e "s|@DEAD1_OBJS@|$D1_PAT|" -e "s|@DEAD2_OBJS@|$D2_PAT|" src/link/cave.ld.in > out/cave.ld
# Fast code: the ITCM region and the .itcm output section go into the generated script only, so src/link/cave.ld.in - which
# test_imagesize.py and test_bank2.py link their size probes with - stays as it is. .itcm comes before .bank2 (the first
# statement that matches an input section takes it), is linked for ITCM 0x00000400.. and stored (AT>) in bank 2 right
# after the header, so the header's length and sum, the ECC scan and BANK2's link limit all cover it. Both ends
# 16-aligned: itcm_load copies 16 bytes a step. An empty list gives an empty section, and itcm_load copies nothing.
ITCM_PAT=$(echo "$ITCM_LIST" | awk 'NF == 2 {printf " out/obj/%s.o(.text.%s)", $1, $2}')
python3 - "$ITCM_PAT" <<'ITCMPY'
import re, sys
s = open("out/cave.ld").read()
r = "  DEAD2 (rx) : ORIGIN = 0x08096754, LENGTH = 0x380\n"
b = "  .bank2  : {"
assert s.count(r) == 1 and s.count(b) == 1, "cave.ld layout changed: fast code not placed"
s = s.replace(r, r + "  ITCM  (rx) : ORIGIN = 0x00000400, LENGTH = 0xFC00\n")
s = s.replace(b, "  .itcm   : ALIGN(16) {" + sys.argv[1] + " . = ALIGN(16); } > ITCM AT> BANK2\n"
              "  __itcm_vma = ADDR(.itcm);\n  __itcm_end = ADDR(.itcm) + SIZEOF(.itcm);\n  __itcm_lma = LOADADDR(.itcm);\n" + b)
# src/link/dead.list: the same for the smaller pieces of dead stock code, each a region and a section of its own before .cave
c = "  .cave   : {"
assert s.count(c) == 1, "cave.ld layout changed: dead.list not placed"
for ln in open("src/link/dead.list"):
    if ln.strip() and not ln.startswith("#"):
        name, at, n, *what = re.sub(r"\s+(?=[^()]*\))", "~", ln).split()
        s = s.replace(r, r + f"  {name.upper()} (rx) : ORIGIN = {at}, LENGTH = {n}\n")
        s = s.replace(c, f"  .{name}  : {{ " + " ".join("out/obj/" + re.sub(r"\(", ".o(", w).replace("~", " ") for w in what)
                      + f" }} > {name.upper()}\n" + c)
open("out/cave.ld", "w").write(s)
ITCMPY

# The stock functions bank 1 calls by name (src/core/stock.h): stk_0x<address>, one absolute function symbol each.
arm-none-eabi-nm -u $OBJS out/munchi.o | awk '$2 ~ /^stk_0x/ {print $2}' | sort -u | awk 'BEGIN {print ".syntax unified\n.thumb"}
  {print ".global " $1 "\n.type " $1 ", %function\n.set " $1 ", " substr($1, 5) " + 1"}' > out/obj/stock_syms.s
arm-none-eabi-gcc -mcpu=cortex-m7 -mthumb -mfloat-abi=hard -mfpu=fpv5-d16 -c -o out/obj/stock_syms.o out/obj/stock_syms.s
OBJS="$OBJS out/obj/stock_syms.o"

arm-none-eabi-gcc -mcpu=cortex-m7 -mthumb -mfloat-abi=hard -mfpu=fpv5-d16 -nostdlib \
  -T out/cave.ld -Wl,-e,0 -Wl,-Map=out/cave.map -o out/cave.elf $OBJS out/munchi.o

arm-none-eabi-objcopy -O binary -j .cave out/cave.elf out/cave.bin
arm-none-eabi-objcopy -O binary -j .dead1 out/cave.elf out/dead1.bin      # patches/cave.py writes these two over
arm-none-eabi-objcopy -O binary -j .dead2 out/cave.elf out/dead2.bin      # stock's dead preset writer
for d in $(awk '$1 ~ /^dead/ {print $1}' src/link/dead.list); do arm-none-eabi-objcopy -O binary -j .$d out/cave.elf out/$d.bin; done
arm-none-eabi-objcopy -O binary -j .b2head -j .itcm -j .bank2 out/cave.elf out/bank2.raw   # .itcm at its bank-2 address

# Finish bank 2's header: length and a sum over everything after it, so bank 1 can tell intact from half-written.
# Padded to a whole 32-byte flash word, which is the unit the programming sequence writes.
python3 - "$B2_ID" <<'PY'
import struct, sys
raw = open("out/bank2.raw", "rb").read()
if raw:
    raw += b"\0" * (-len(raw) % 32)
    body = raw[16:]
    chk = 0
    for w in struct.unpack(f"<{len(body)//4}I", body):
        chk = (chk + w) & 0xFFFFFFFF
    hdr = struct.pack("<IIII", 0x21324242, int(sys.argv[1], 16), len(raw), chk)
    raw = hdr + raw[16:]
open("out/bank2.bin", "wb").write(raw)
print(f"bank2.bin: {len(raw)} bytes, id {sys.argv[1]}" if raw else "bank2.bin: empty")

# Bank 1 must know the sum of the bank 2 it was LINKED against (src/monitor/cpu.c: b2_expect_sum). The id cannot do this
# job - it hashes sources, and a payload linked against an older cave has the same sources.
import subprocess
sym = {l.split()[-1]: int(l.split()[0], 16) for l in subprocess.run(
    ["arm-none-eabi-nm", "out/cave.elf"], capture_output=True, text=True, check=True).stdout.splitlines() if len(l.split()) >= 3}
cave = bytearray(open("out/cave.bin", "rb").read())
at = sym["b2_expect_sum"] - 0x080F1E78
assert cave[at:at + 4] == b"\xff\xff\xff\xff", "b2_expect_sum is not where the symbol says it is"
cave[at:at + 4] = struct.pack("<I", chk if raw else 0)
open("out/cave.bin", "wb").write(cave)
PY

# THE CHECK THAT WOULD HAVE CAUGHT THE 3.2.m - 3.2.r CRASH ON DAY ONE. Bank 2 on the test unit is programmed once and
# survives every bank 1 install, so the bank 2 this build links MUST be the payload that is physically up there,
# byte for byte. If it is not, bank 2's own code changed: build with BANK2_NEW=1 and ship the new out/BBEXTRA.BIN
# beside BLACKBOX.bin - the card loader writes it. (Bank 2 calls nothing in the cave since 3.3.c; test_bank2.py
# fails the build if that ever stops being true.)
DEPLOYED_B2=card-backup/BANK2-3.3.z-payload.bin   # on the test unit since 3.3.z (10-21)
if [ ! -f "$DEPLOYED_B2" ]; then
  :   # no record here of what is on a unit (the public tree): the build ships its own bank 2 as out/BBEXTRA.BIN
elif ! cmp -s out/bank2.bin "$DEPLOYED_B2"; then
  if [ "${BANK2_NEW:-0}" = 1 ]; then
    echo "WARNING: out/bank2.bin differs from $DEPLOYED_B2 - this image needs bank 2 REPROGRAMMED before it is flashed"
  else
    echo "ERROR: the bank 2 this build expects is NOT the payload on the test unit ($DEPLOYED_B2)."
    echo "       Flashing it would call stale addresses, which is the crash that took three sessions to find."
    echo "       $(cmp -l out/bank2.bin "$DEPLOYED_B2" | wc -l | tr -d ' ') bytes differ. Build with BANK2_NEW=1 only if bank 2 is being reprogrammed."
    exit 1
  fi
fi

# The card file the loader (src/b2/b2load.c) looks for beside BLACKBOX.bin: the bank 2 payload under its card name.
cp out/bank2.bin out/BBEXTRA.BIN
arm-none-eabi-size -A out/cave.elf | grep -E 'cave|bank2|b2head|itcm|dead|data|bss'
