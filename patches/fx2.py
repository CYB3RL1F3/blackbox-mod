"""Reverb slot effect selector (Type: Plate / Room) and the Room algorithm (see src/fx2.c). Apply together with `cave`."""
import os

from thumb import ROOT, bl, symbols

sym = symbols(os.path.join(ROOT, "out", "cave.elf"))


def hook(at, stock, name):
    return (at, bl(at, stock), bl(at, sym[name]))


PATCHES = [
    hook(0x0808DEA4, 0x0808C0D8, "fx2_register"),     # param 0x198: "FX2" Delay/Reverb -> "Type:" Plate/Room
    hook(0x080944A2, 0x08093EF6, "fx2_defaults"),     # reverb cell defaults: Type first
    hook(0x080944B8, 0x08093EF6, "fx2_defaults_last"),  # ... and Room's Size / Mod / Early / Width last
    hook(0x0806318E, 0x08074F50, "fx2_core_thunk"),   # reverb process: the core call
]

# The reverb's pre-delay line at the size it can ever use (2.5). Stock builds it as a STEREO buffer of 65,536 floats
# a channel (FUN_0804d7e0: 2 x 256 KB of SDRAM) and uses one channel, mod 65,536. Its delay is
# 256 + 12,000 x the Predelay sum (@0x080630e2), and that sum is clamped to its 0..1 bounds (FUN_0806fb30; the sum's
# constructor FUN_0806faa0 sets them, so no modulation reaches past 1.0): at most 12,256 samples, and a block is at
# most 128 (the scratch bus FUN_0805f3a4(bufs, 0) it runs in). A ring of N >= 12,256 + 128 keeps every sample stock's
# ring returns (the newest write in a sample's class mod N is still that sample), so the output is the same bit for
# bit. N = 12,416 (0x3080, an immediate cmp / rsb / add can hold): one channel of 49,664 B, 474,624 B of SDRAM back.
# In place, in stock's own bytes (0x0806a464..0x0806a510: the constructor, the setter, the process, nothing else
# calls them, no pointer to them in the image):
#   0x0806a464 constructor: FUN_0804d7e0(obj, 0) (the object's fields, no channel, marked to be cleared), the one
#              channel from FUN_080443a8 (the allocator stock's own takes it from), [0] = N, [0x14] = 4000, [0x18] = 0,
#              then cleared at once (FUN_0804d904 fills [0] = N floats, the mark off), as fx2_predelay_ctor did in bank 1.
#   0x0806a492 process: stock's FUN_0806a488 with N for 65,536 (one conditional add for the read index, one wrap of
#              the write index) and its duplicate count register dropped.
#   0x080630ee the setter's one call (str r1, [r0, #0x14]; bx lr) becomes that store in line, so its 4 bytes can go.
# test_fxdr.py disassembles these bytes and runs them against stock's.
PREDELAY_N = 0x3080
_pd = bytes.fromhex("10b500210446e3f7b9f94cf20020d9f799ffa06043f28000206040f6a0700021c4e905012046e3f73bfa204610bd2de9f84f06460c46e3f733fa07462046e3f72ffa82462046e3f71dfa051e2bdd4ff00009b369c3f54254ac4288bf2c4671690aeb890b07eb8302b3eb010848bf08f54258c8f54251a14238bf0c46584621462d1bf5f76bf85a46214607eb8800f5f765f8b369a1442344b3f5425f08bf0023b361002dd5dc0120bde8f88f")
_stock = open(os.path.join(ROOT, "firmware", "BLACKBOX-3.1.9.bin"), "rb").read()
PATCHES += [
    (0x0806A464, _stock[0x0806A464 - 0x08040000:0x0806A510 - 0x08040000], _pd),
    (0x080630EE, bl(0x080630EE, 0x0806A484), bytes.fromhex("416100bf")),   # str r1, [r0, #0x14]; nop
    (0x08063154, bl(0x08063154, 0x0806A488), bl(0x08063154, 0x0806A492)),  # the process, 10 bytes on
]
