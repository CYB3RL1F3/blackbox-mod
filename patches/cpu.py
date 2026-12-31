"""Audio CPU meter in the middle label of the Tools bar: "avg/peak%" (see cpu.c). Apply together with `cave`."""
import os

from thumb import ROOT, bl, bw, symbols

sym = symbols(os.path.join(ROOT, "out", "cave.elf"))


def hook(at, stock, name):
    return (at, bl(at, stock), bl(at, sym[name]))


PATCHES = [
    # audio task: the queue wait between 256-frame blocks
    hook(0x080414E4, 0x08088756, "cpu_wait"),
    # global cell info (address 0x40): its name is the version text the screens show. The 10 bytes that copied
    # 6 bytes of "3.1.x" become: mov r0, r2; bl cpu_name; nop; nop
    (0x0809AD84, bytes.fromhex("6a4b18681060 9b889380".replace(" ", "")),
     bytes.fromhex("1046") + bl(0x0809AD86, sym["cpu_name"]) + bytes.fromhex("00bf00bf")),
    # Tools refresh: where it sets the free-space label, also put the load in the empty label beside it
    hook(0x080C52A4, 0x080A3DEC, "cpu_tools"),
    # MIDI manager's once-per-block pump: where it packs the "to USB" queue for the host jack, the USB device on the
    # power jack sends the same messages to the computer first (src/usb/usbdev.c)
    hook(0x08044B08, 0x08044896, "usbdev_midi_out"),
    # block function's last step, the three outputs' floats -> converter words (left, then right): also into the USB
    # audio ring
    hook(0x0804CF62, 0x0806002C, "usbaud_tap"),
    hook(0x0804CF7C, 0x0806002C, "usbaud_tap"),
    hook(0x0804CF8E, 0x0805FEB4, "usbaud_tap1"),
    hook(0x0804CFA0, 0x0805FEB4, "usbaud_tap1"),
    # the USB host's thread: its pass, USBH_Delay, and the port reset's 100 + 10 ms (src/usb/usbsleep.c)
    hook(0x08089B78, 0x0808953E, "usbh_step"),
    hook(0x080465BC, 0x08077958, "usbh_wait"),
    hook(0x08083B84, 0x08077958, "usbh_wait"),
    hook(0x08083B94, 0x08077958, "usbh_wait"),
    # vector 77 (OTG_HS): stock points it at a stub and never enables it
    (0x08040174, bytes.fromhex("89620408"), (sym["usbaud_isr"] | 1).to_bytes(4, "little")),
]

# ---- The audio block's stock bus helpers and the settings lookup, rewritten in place (CYBERBOX 2.5). Each does the same
# loads, float operations and stores on every element, in the same element order, so every output sample stays the same
# bits (test_busfast.py: each helper against stock for lengths 0-300 and in-place / overlapping buffers, and each block's
# output against the 2.4 image for every master setting). They use only the scratch registers AAPCS gives a callee;
# no stock caller reads one after the call (test_busfast.py checks the callers). No bank-1 cave byte: stock's own room.
BUS = [
    # FUN_080617c0 (b[i] += a[i]; r0 a, r1 n, r2 b; the pad -> bus mix, also FUN_0804da6c's tail): its 4-element group
    # with 2 multi-register loads, 4 adds and 1 store (was 8 loads, 4 stores, 4 adds, 4 pointer steps). Every load of
    # a group comes before its stores, as in stock, so overlapping buffers give stock's result too.
    #   1: vldmia r0!, {s8-s11}; vldmia r2, {s12-s15}; vadd s12..s15 = s12..s15 + s8..s11; vstmia r2!, {s12-s15}
    #      subs r4, #1; bne 1b; b.n 0x08061826 (stock's tail for n % 4)
    # and, in the 62 bytes that frees, the block copy that FUN_0805f5c0 (src, n, dst) reaches (was 0x080c7566, one word
    # a step): 4 words a step when both pointers are word-aligned and dst - src is not 4, 8 or 12 bytes (the overlaps
    # where reading 4 ahead would differ); otherwise, and for the last n % 4, stock's own word loop.
    #   orr r3, r0, r1; lsls r3, #30; bne 2f; subs r3, r1, r0; subs r3, #4; cmp r3, #12; bcc 2f; lsrs r3, r2, #2; beq 2f
    #   push {r4, r5, lr}; 1: ldmia r0!, {r4, r5, ip, lr}; stmia r1!, {r4, r5, ip, lr}; subs r3, #1; bne 1b
    #   pop {r4, r5, lr}; and r2, #3; 2: cbz r2, 4f; 3: ldr r3, [r0], #4; str r3, [r1], #4; subs r2, #1; bne 3b; 4: bx lr
    (0x080617C6, bytes.fromhex("10301032a646134684465ced034a10331ced025abef1010e5ced015a0cf1100c1ced084a13ed086a53ed076a"
                               "13ed067a36ee046a53ed057a76eea46a37ee057a77eea57a03ed086a43ed076a03ed067a43ed057ad9d1013c"
                               "02eb041200eb0410"),
     bytes.fromhex("b0ec044a92ec046a36ee046a76eea46a37ee057a77eea57aa2ec046a013cefd11ee0"
                   "40ea01039b0710d10b1a043b0c2b0cd393080ad030b5b0e83050a1e83050013bf9d1bde8304002f003022ab150f8043b"
                   "41f8043b013af9d1704700bf00bf")),
    (0x0805F5C6, bytes.fromhex("67f0cebf"), bw(0x0805F5C6, 0x080617E8)),      # FUN_0805f5c0's tail call: the copy above
    # 0x080c7550 (x[i] *= s0; r0 src, r1 dst, r2 n): its only caller, FUN_0805fd14, passes dst = src. Four elements a step
    # (stock one, 2.5 two), then the last n % 4 one by one (2.8). It takes 54 bytes: stock's own 22 and the two loops
    # after them that nothing reaches any more, the copy 0x080c7566 (FUN_0805f5c0's, above) and the fill 0x080c7578
    # (FUN_0805f614's, below). r2 leaves 0 (stock: n), r3 untouched (stock: 0) and s12-s14 hold products: scratch that no
    # caller of FUN_0805fd14, nor the callers of those that return right after it, reads (test_busgain.py).
    #   subs r2, #4; blt 2f
    #   1: vldmia r0!, {s12-s15}; vmul s12..s15, s12..s15, s0; subs r2, #4; vstmia r1!, {s12-s15}; bge 1b
    #   2: adds r2, #4; beq 4f; 3: vldmia r0!, {s15}; vmul s15, s15, s0; subs r2, #1; vstmia r1!, {s15}; bne 3b; 4: bx lr
    (0x080C7550, bytes.fromhex("13463ab1f0ec017a67ee807ae1ec017a013bf7d17047" "13462ab150f8042b41f8042b013bf9d17047"
                               "0b4619b1a0ec010a013bfbd17047"),
     bytes.fromhex("043a0ddbb0ec046a26ee006a66ee806a27ee007a67ee807a043aa1ec046af1da043207d0f0ec017a67ee807a013ae1ec017a"
                   "f7d17047")),
    # FUN_08093e9c, a store's setting (store, id; 0 when absent): the first entry whose u16 id equals r1, as before, in
    # 5 instructions an entry (was 7); r1 kept, as stock keeps it. Then, in the 22 bytes that frees, the zero fill that
    # FUN_0805f614 (dst, n) reaches with s0 = +0.0 (was 0x080c7578, one vstm a step): two zero words a step.
    #   ldrh r3, [r0, #10]; ldr r2, [r0, #4]; 1: subs r3, #1; bcc 2f; ldrh r0, [r2], #8; cmp r0, r1; bne 1b
    #   ldr r0, [r2, #-4]; bx lr; 2: movs r0, #0; bx lr
    #   0x08093eb6: movs r2, #0; lsrs r3, r1, #1; it cs; strcs r2, [r0], #4; cbz r3, 4f
    #   3: strd r2, r2, [r0], #8; subs r3, #1; bne 3b; 4: bx lr
    (0x08093E9C, bytes.fromhex("00b5b0f80ae0bef1000f0fd0d0f804c0624600233cf83300884205d0013308327345f7d1002000e0506800bd"
                               "7046fce7"),
     bytes.fromhex("43894268013b06d332f8080b8842f9d152f8040c70470020704700224b0828bf40f8042b1bb1e0e80222013bfbd1"
                   "7047")),
    (0x0805F618, bytes.fromhex("67f0aebf"), bw(0x0805F618, 0x08093EB6)),      # FUN_0805f614's tail call: the zero fill
    # FUN_08093e44, a store's reset (2.6): every entry up to the store's capacity (+0xc) gets its u16 id (+0) and its
    # value (+4) zeroed, then the type (+8) and the count (+0xa). The same stores, in the same order (id, then value,
    # entry by entry upwards; bytes +2..+3 of an entry never written), in 4 instructions an entry (was 8). The pad
    # stores' capacity went 110 -> 118 for the slices' Directions, and the GUI's periodic frame resets the pad getter's
    # dummy store about 80 times: at 8 an entry, +5,120 instructions against 110 entries. Now a reset over 118 costs
    # less than stock's over 110. Every register leaves as stock's leaves it (r0 kept; r1 0, r2 the capacity, r3 0,
    # ip the last entry; the flags of stock's last movs) and with capacity 0 nothing but the header is touched
    # (test_storereset.py).
    #   ldrh r3, [r0, #12]; cbz r3, 2f; ldr r2, [r0, #4]; movs r1, #0; adds r2, #4
    #   1: strh r1, [r2, #-4]; str r1, [r2], #8; subs r3, #1; bne 1b; sub ip, r2, #12; ldrh r2, [r0, #12]
    #   2: movs r3, #0; strb r3, [r0, #8]; strh r3, [r0, #10]; bx lr; nop
    (0x08093E44, bytes.fromhex("838963b1002319464268" "02ebc30c22f83310ccf80410" "013382899a42f4d8002303724381" "7047"),
     bytes.fromhex("83895bb142680021043222f8041c42f8081b013bf9d1a2f10c0c8289002303724381704700bf")),
]
PATCHES += BUS

# ---- The block's output conversion and the amp envelope's smoothing loop, rewritten in place (CYBERBOX 2.6). The same
# float operations on the same values in the same order (operands too), the same loads and stores in the same order,
# so every converter word and every sample is the same bits (test_dacenv.py: each kernel against stock's own bytes on
# random and edge inputs, NaN / Inf / denormals / -0.0 / saturation both ways, both FPSCR modes). No bank-1 cave byte.
DACENV = [
    # FUN_0806002c (a r0, b r1, c r2, n r3, dst [sp], stride [sp+4] words): three 20-bit converter samples per pair of
    # words. vcvt #19 as before, then ssat #20 and one floor at -0x7ffff (was two compares a sample against 0x7ffff and
    # -0x7ffff: the same integers). The callee-saved registers it uses are pushed; r1-r3 and s14 leave with other
    # values than stock's, and s15 untouched (no caller reads them: test_dacenv.py).
    #   cmp r3, #0; push {r4-r9, lr}; ble 9f; ldr r4, [sp, #28]; ldr r5, [sp, #32]; add r3, r0, r3, lsl #2
    #   lsls r5, #2; ldr r6, =0xfff80001; ldr r8, =0x00fffff0
    #   1: vldmia r1!, {s12}; vldmia r2!, {s13}; vldmia r0!, {s14}; vcvt.s32.f32 s12..s14, #19; vmov ip, r7, lr
    #   ssat ip / r7 / lr, #20; cmp x, r6; it lt; movlt x, r6 (each); ubfx r9, ip, #8, #12; and r7, r8, r7, lsl #4
    #   orr lr, r9, lr, lsl #12; orr r7, r7, ip, lsl #24; cmp r3, r0; strd lr, r7, [r4]; add r4, r5; bne 1b
    #   9: pop {r4-r9, pc}
    (0x0806002C, bytes.fromhex("002b2de9f047ddf8248041dd00eb8307089b0e4615461f4c1a1d1f49dff87c90f6ec016af5ec017ab0ee666a"
                               "b0ec017af0ee676af0ee477abeeee66afeeee66afeeee67a16ee10ca16ee903aa44517ee90eaa8bfa446a342"
                               "a8bf2346a645a8bfa6468c45b8bf8c468b42b8bf0b468e45ccf30b2ab8bf8e4609ea031387424aea"),
     bytes.fromhex("002b2de9f04335dd079c089d00eb8303ad00194edff86480b1ec016af2ec016ab0ec017abeeee66afeeee66a"
                   "beeee67a16ee10ca16ee907a17ee10ea0cf3130c07f313070ef3130eb445b8bfb446b742b8bf3746b645b8bf"
                   "b646ccf30b2908ea071749ea0e3e47ea0c678342c4e900e72c44d1d1bde8f0830100f8fff0ffff00")),
    # FUN_0805feb4's path for zero == 0, stride != 1 (0x0805ff9c, the one the block takes): the same conversion, one
    # word a sample. r5 is no longer loaded (callee-saved, popped); s15 untouched, s14 the integer (was the float).
    #   add lr, r0, lr, lsl #2; ldr r4, =0xfff80001; 1: vldmia r0!, {s14}; ldr r3, [r2]; vcvt.s32.f32 s14, s14, #19
    #   ubfx r1, r3, #0, #12; vmov r3, s14; ssat r3, #20, r3; cmp r3, r4; it lt; movlt r3, r4; cmp lr, r0
    #   orr r3, r1, r3, lsl #12; str r3, [r2]; add r2, r2, ip, lsl #2; bne 1b; pop {r4, r5, r6, pc}
    (0x0805FF9C, bytes.fromhex("1e4d00eb8e0e1e4cf0ec017a1368b0ee677ac3f30b01beeee67a17ee103aab42a8bf2b46a342b8bf2346"
                               "864541ea0333136002eb8c02e7d1"),
     bytes.fromhex("00eb8e0e0b4cb0ec017a1368beeee67ac3f30b0117ee103a03f31303a342b8bf2346864541ea0333136002eb8c02"
                   "ead170bd00bf0100f8ff")),
    # FUN_0806a6c0's stereo smoothing loop (0x0806a82c-0x0806a88e; r0 L, sb R, r4 the envelope, s16 target, s17 coef,
    # s18 the snap threshold, s15 the level): per frame the same vsub / vfma / vabs / vcmpe, then L *= level and
    # R *= level with stock's operand order, each load before its store and L before R as stock. The target, the
    # coefficient and the level stay in registers (stock stored them and loaded them back each frame: the same bits);
    # the level is stored once on the way out, and the snap path (0x0806a88e) overwrites it with the target as before.
    # Scratch is s19, which the function pushes at entry, pops at exit and reads nowhere else; at both exits every
    # other register holds stock's value (s14 the last R sample, s15 level * R), so nothing after it changes.
    #   cmp r5, #0; ble.w 0x0806a780; add r2, sb, r3; vmov s13, s16; vmov s12, s17; mov.w lr, #0; mov ip, r2
    #   1: vsub s14, s13, s15; vfma s15, s14, s12; vabs s14, s14; vcmpe s14, s18; vmrs; bmi.w 0x0806a88e
    #   vldr s19, [r0]; vmul s19, s15, s19; vstmia r0!, {s19}; vldr s14, [ip]; vmul s19, s15, s14; add lr, #1
    #   vstmia ip!, {s19}; cmp r5, lr; bne 1b; vstr s15, [r4, #0x1c]; vmul s15, s15, s14; b.w 0x0806a780; nop x3
    (0x0806A82C, bytes.fromhex("002da7dd09eb0302f0ee486ab0ee686a4ff0000e944617e090ed007a0ef1010e67ee877a7545e0ec017a"
                               "9ced007ad4ed077a67ee877aecec017a8bd0d4ed086ad4ed077a94ed096a36eee77ae7ee067ab0eec77a"
                               "b4eec97ac4ed077af1ee10fadad5"),
     bytes.fromhex("002d7ff7a7af09eb0302f0ee486ab0ee686a4ff0000e944636eee77ae7ee067ab0eec77ab4eec97af1ee10fa"
                   "00f11980d0ed009a67eea99ae0ec019a9ced007a67ee879a0ef1010eecec019a7545e3d1c4ed077a67ee877a"
                   "fff77cbf00bf00bf00bf")),
]
PATCHES += DACENV
