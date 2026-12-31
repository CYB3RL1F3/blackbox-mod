/*
 * The reverb's core call through rename_thunk.S's shared dispatcher (rn_hook): fx2.c fx2_core calls rv_core where it
 * called stock's plate core FUN_08074f50 (the reverb process method's bl @0x0806318e reaches fx2_core through
 * fx2_core_thunk). With bank 2 live it goes to fx2_room.c rv_core_b2 (Room or the plate, then the High Cut), without
 * it to the plate core, with every argument register, the stack (n, the fifth argument, is on it) and lr as fx2_core
 * left them. Its own file, so rename_thunk.S's numbered rn_pairs (test_rename.py, test_imagesize.py) stay as they are.
 */
    .syntax unified
    .thumb
    .text

    .global rv_core
    .thumb_func
    .type rv_core, %function
rv_core:
    adr.w   r12, .Lrv_core
    b.w     rn_hook

    .balign 4
.Lrv_core:
    .word   0x08074f51, rv_core_b2  /* stock's plate core; bank 2 adds Room and the High Cut (fx2_room.c) */
