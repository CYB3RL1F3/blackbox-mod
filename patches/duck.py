"""Pad-1 ducking as modulation sources EXP1/EXP2/PUMP/LINR (see src/modulation/duck.c). Apply together with `cave`."""
import os
import struct

from thumb import ROOT, bl, symbols, word

sym = symbols(os.path.join(ROOT, "out", "cave.elf"))
BASE = 0x08040000
STOCK = open(os.path.join(ROOT, "firmware", "BLACKBOX-3.1.9.bin"), "rb").read()
NAMES, CODES = sym["duck_source_names"], sym["duck_source_codes"]


def hook(at, stock, name):
    return (at, bl(at, stock), bl(at, sym[name]))


PATCHES = [
    # engine: per-block envelope update in front of the engine process
    hook(0x0804CE74, 0x08053164, "duck_block"),
    # engine: every voice-start call, pad class A (8 sites) and class B (3 sites)
    *[hook(a, 0x08058548, "duck_voice_start_a") for a in
      (0x0805999C, 0x08059B3E, 0x0805A6F6, 0x0805A75C, 0x0805A800, 0x0805A910, 0x0805B6E4, 0x0805B9BA)],
    *[hook(a, 0x08065908, "duck_voice_start_b") for a in (0x080683AE, 0x08068656, 0x080686CC)],
    # ENV source (src/modulation/envmod.c): the pad slot setup and the voice attach
    hook(0x0805A138, 0x08056810, "env_mod_setup"),
    hook(0x08058C34, 0x0805623C, "env_mod_attach"),
    hook(0x0805A8DA, 0x0805623C, "env_mod_attach"),
    # UI: pad modulation Source list grows from 8 to 17 entries (LFO2, LFO3, MOD SEQ, KEY, ENV, 4 duck shapes; duck.c)
    (0x0808CCC0, word(0x080ECD0C), word(NAMES)),      # parameter registration: names
    (0x080B6964, word(0x080ECD0C), word(NAMES)),      # knob page: names
    (0x0809A69C, word(0x080ECCFC), word(CODES)),      # app: list index -> source code
    (0x080B696C, word(0x080ECCFC), word(CODES)),      # knob page: source code -> list index
    (0x080B7B00, word(0x080ECCFC), word(CODES)),      # modulation screen: source code -> list index
    (0x0808CB3E, bytes.fromhex("cdf800b0"), bytes.fromhex("11210091")),  # registration count: str fp(8),[sp] -> movs r1,#17; str r1,[sp]
    (0x080B67CC, bytes.fromhex("082b"), bytes.fromhex("112b")),          # knob page loop: cmp r3,#8 -> #17
    (0x080B7994, bytes.fromhex("0820"), bytes.fromhex("1120")),          # modulation screen loop: movne r0,#8 -> #17
    # MOD SEQ (V2.3's SEQ, seqsrc.c): a pad source (duck.c), and one of the delay / reverb list (param 0x54:
    # stock's none PTCH MODW MVOL MPAN CC, its table at 0x080eccd8 / names 0x080ecce4). That list's new tables go where
    # stock's pad tables were (0x080eccfc codes, 0x080ecd0c names: 48 bytes no code reads since the pad list moved
    # above), in the pad list's relative order (2.7, by request): none CC MOD SEQ PTCH MODW MVOL MPAN. "MOD SEQ", the one
    # string both lists point at, goes in the last two words of stock's delay / reverb name table (0x080eccf4: no code
    # reads that table since the registration below points at the new one); the four bytes after the new names (V2.3's
    # "SEQ") are stock's again
    *[(a, word(0x080ECCD8), word(0x080ECCFC)) for a in (0x0809A6A8, 0x080B7B18)],   # app: index -> code; MOD page: code -> index
    (0x0808CCC8, word(0x080ECCE4), word(0x080ECD0C)),                    # registration: names
    (0x0808CB52, bytes.fromhex("0622"), bytes.fromhex("0722")),          # registration count: movs r2,#6 -> #7
    (0x080B7996, bytes.fromhex("0620"), bytes.fromhex("0720")),          # modulation screen loop, FX cells: moveq r0,#6 -> #7
    (0x080ECCF4, STOCK[0x080ECCF4 - BASE:0x080ECD28 - BASE],
     b"MOD SEQ\0" + struct.pack("<7H", 0, 0x8000, 0x4000, 0x19, 0x1A, 0x1C, 0x1D) + bytes(2)
     + STOCK[0x080ECCE4 - BASE:0x080ECCE8 - BASE] + STOCK[0x080ECCF8 - BASE:0x080ECCFC - BASE] + struct.pack("<I", 0x080ECCF4)
     + STOCK[0x080ECCE8 - BASE:0x080ECCF8 - BASE]),   # none CC "MOD SEQ" PTCH MODW MVOL MPAN
    # the delay / reverb slot setup: a SEQ slot gets its state there (rename_thunk.S seq_fx: stock's without bank 2)
    hook(0x0805218C, 0x080519E0, "seq_fx"),
    # LFO 2 / 3 (lfo.c): pad defaults, the pad store's size (stock 64, of which it uses 59; JOEBOX 2 96, CYBERBOX 110: below), the tab bar, page 3
    hook(0x0809423C, 0x08093EF6, "lfo_defaults"),
    (0x08093F26, bytes.fromhex("4021"), bytes.fromhex("9021")),   # FUN_08093f20's own first create: 144 (below)
    # ... and where a cell is first created (FUN_080949e4): this is the one a pad's store really gets.
    # 3.1.C..F missed it, so a sample pad's store filled up at 64 and LFO 3's Rate / Trig / Offset had nowhere to live
    # (the report: those three knobs do not move).
    # 96 -> 110 (CYBERBOX): a Sample pad was at 94 of 96; colour + name (4), the Wavetable mode's settings (with Unison)
    # and the Oscillator's make 110 on every pad mode (type 3), 88 on an empty pad (0x4c; 94 on an empty Oscillator /
    # Wavetable pad, which also holds LFO 1: chopmode.c lfo1_add), 15 on each pattern layer (0x47), at most 31 on any
    # other cell type (test_stores.py).
    # A store's capacity is fixed by its first create, and a store's slot never changes kind. Stock copies stores with a
    # raw memcpy of the source's count into the destination, no capacity check (pad copy / paste, mode switches,
    # FUN_08090704's block copy, slot for slot), and a pad slot holds type 3 or 0x4c in turn: so EVERY store a pad's
    # settings can reach is 110 (the pads of the 3 blocks, the pad getter's dummy, the pad clipboard, the mode-change
    # snapshot, the 3 views: 66 stores), and every raw copy is pad to pad or non-pad to non-pad (test_storecopy.py runs
    # all 16 copy sites and fails on any copy from a 110-entry store into a smaller one). The other cell stores (layers,
    # sections, FX, seqmod, UNDO / scratch / clipboard layers: 366) are 96, JOEBOX 2's size: they hold 31 at most.
    # FUN_08093f20's own site (0x08093F26) stays 110, the fail-safe: today it first-creates only the 3 song cells
    # (336 B), and any store a future path first-creates there still holds a pad. The three global stores (comp.py
    # 0x08094820) stay 96: they are only ever copied among themselves. Cost against JOEBOX 2: +112 B a store, 69 stores,
    # 7,728 B of permanent SDRAM (every cell store at 110 cost 48,720 B; 128 everywhere did not let CYBERBOX finish
    # booting: research, 12-20). test_stores.py fails the build if any store_add is ever dropped (count reaching
    # capacity).
    # 110 -> 118 (2.6): the slices' Directions (slicedir.h), up to 8 words on a Slicer pad, added only when a slice
    # is not Forward: every store a pad's settings reach goes to 118 together (+64 B a store, 69 stores: 4,416 B).
    # 118 -> 126 (2.9): the pad filter's and pad delay's eight settings (src/padfx/padfx.h): the same, +4,416 B again.
    # 126 -> 127 (2.10): a ninth, the delay's Time in ms: +552 B.
    # 127 -> 144 (2.12): a Granular pad's seven settings (grain.h) and the Clip's speed and texture: a Slicer pad with eight
    # Directions and Main+'s nine was full at 127, and may then be made Granular or a Clip: 137. +136 B a store: 9,384 B.
    # FUN_080949e4 is rewritten in place with two entries: 0x080949e4 (stock's, so every caller not listed below: 144)
    # and 0x080949e8 (96). Same allocations in the same order; the 0x90-byte table zeroed by stock's memset instead of
    # its loop (the 8 bytes this frees are nops).
    (0x080949E4, bytes.fromhex("10b50446036933b10023a38240212046fff739fa10bd01219020aff7b5fc034600f1900100229a80da801a601a810c338b42f8d12061e7e7"),
     bytes.fromhex("902100e0602170b504460d46036943b901219020aff7b8fc20610021902234f0acf90023a38229462046fff72cfa70bd") + bytes.fromhex("00bf") * 4),
    # the creates of the 366 stores no pad's settings ever reach (block layers, sections, FX, seqmod; the disk object's
    # layer; the app's UNDO / scratch / clipboard layers and sections, 0x8dd8; the layer getter's dummy 0x8cc8, created
    # by FUN_08094a1c with type 0, which is FUN_080949e4 and nothing else) -> 96
    *[(a, bl(a, 0x080949E4), bl(a, 0x080949E8)) for a in (0x0808FDC2, 0x0808FE28, 0x0808FE76, 0x0808FECC, 0x0809059A,
                                                         0x0809A0B2, 0x0809A1A8, 0x0809A1F0, 0x0809A21E, 0x0809A24A,
                                                         0x0809A288, 0x0809A2BA)],
    (0x0809A054, bl(0x0809A054, 0x08094A1C), bl(0x0809A054, 0x080949E8)),
    hook(0x080B8844, 0x080B8724, "lfo_tabs"),
    hook(0x080B8BCC, 0x080B8724, "lfo_tabs"),
    (0x080EFCF0, bytes(16), struct.pack("<8H", *range(0x1A9, 0x1B1))),   # Sample pads, page 3
    (0x080EFB88, bytes(16), struct.pack("<8H", *range(0x1A9, 0x1B1))),   # Multisample pads, page 3
    (0x080EF948 + 3 * 0x48, bytes(16), struct.pack("<8H", *range(0x1A9, 0x1B1))),   # Clip pads, page 3
    (0x080EF7E0 + 3 * 0x48, bytes(16), struct.pack("<8H", *range(0x1A9, 0x1B1))),   # Slicer pads, page 3
    # the same pages exist a second time for pad cells of class type 0x4c (FUN_08098d40): Sample, Clip, Slicer there too
    *[(base + 3 * 0x48, bytes(16), struct.pack("<8H", *range(0x1A9, 0x1B1))) for base in (0x080EF3A8, 0x080EF240, 0x080EF0D8)],
    hook(0x080943B4, 0x08093EF6, "lfo_defaults"),   # ... and that cell type's defaults (its last add is 0xdc = 0 as well)
    # LFO 1 on an empty Oscillator / Wavetable pad (src/chop/chopmode.c lfo1_entry): the cell loader's walk of the store
    # (FUN_08095910) adds it at the store's end when the file has made the pad one, and applies its lfo* attributes
    hook(0x08095A40, 0x080947EC, "lfo1_entry"),
    # Clip / Slicer pads (engine class B): ENV, LFO2, LFO3 as sources
    hook(0x080685C4, 0x08067018, "env_mod_setup_b"),
]
