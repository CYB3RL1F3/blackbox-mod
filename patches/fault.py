"""Point the four fault vectors at src/core/fault.c's recorder, and IRQ 0 at its watchdog early-wakeup handler.

Stock's HardFault / MemManage / BusFault / UsageFault handlers are stubs that spin, so a crash resets the unit and
leaves nothing to look at. The recorder latches the faulting PC, the stacked registers and the fault status
registers into backup SRAM, then asks for the reset itself - so recovery is as quick as before, but the crash can
be read out afterwards over the USB peek at 0x38800fd0. Apply together with `cave`.
"""
import os
import struct

from thumb import ROOT, bl, symbols

sym = symbols(os.path.join(ROOT, "out", "cave.elf"))
H = struct.pack("<I", sym["fault_handler"] | 1)     # thumb
W = struct.pack("<I", sym["wdg_handler"] | 1)

PATCHES = [
    (0x0804000C, struct.pack("<I", 0x08046267), H),   # HardFault
    (0x08040010, struct.pack("<I", 0x08046269), H),   # MemManage
    (0x08040014, struct.pack("<I", 0x0804626B), H),   # BusFault
    (0x08040018, struct.pack("<I", 0x0804626D), H),   # UsageFault
    # IRQ 0 = WWDG1. Stock leaves EWI off and the vector at its default stub (0x080402ab); instrument_boot arms the
    # interrupt, and it only ever fires one watchdog tick before a reset that was going to happen anyway.
    (0x08040040, struct.pack("<I", 0x080402AB), W),
    # The WAV reader (FUN_08076af4) on a damaged file: its two loops' step to the next chunk (adds r7, #1; bic r7, r7, #1;
    # add r5, r7) becomes bl wav_next; bcs.w 0x08076dbc, the way out stock takes at the end of the file (wavnext_thunk.S)
    *[(at, bytes.fromhex("013727f001073d44"), bl(at, sym["wav_next"]) + bytes.fromhex(out))
      for at, out in ((0x08076BA6, "80f00781"), (0x08076EAE, "bff483af"))],
    # ...and a frame of 32 KB or more (nBlockAlign; stock refuses 0 here): above 0xc000 the disk's fill (FUN_080713bc)
    # reads 0xc000 / nBlockAlign = 0 frames a turn, for ever. cmp r3, #0; beq -> lsls r3, r3, #16; ble (V is clear since
    # the cmp r3, #0 before it), the same way out as the 0
    (0x08076C20, bytes.fromhex("002ba6d0"), bytes.fromhex("1b04a6dd")),
    (0x08076EDC, bytes.fromhex("002b3ff448ae"), bytes.fromhex("1b047ff748ae")),
]
