/*
 * The delay's and the reverb's Type, as their audio blocks read it (munchi.cpp delay_slot, fx2.c fx2_core), through
 * rename_thunk.S's shared dispatcher (rn_hook): with bank 2 live, fx2_room.c fx_type_b2, which hands them the Type
 * that keeps playing while a switch fades the old one out (2.6: a Type change no longer cuts the sound dead); without
 * it, stock's settings lookup FUN_08093e9c with every argument register as the caller left it: the previous BIN's
 * behaviour. Its own file, so rename_thunk.S's numbered rn_pairs (test_rename.py, test_imagesize.py) stay as they are.
 */
    .syntax unified
    .thumb
    .text

    .global fx_type
    .thumb_func
    .type fx_type, %function
fx_type:
    adr.w   r12, .Lfx_type
    b.w     rn_hook

    .balign 4
.Lfx_type:
    .word   0x08093e9d, fx_type_b2  /* stock's settings lookup; bank 2: the Type to play this block */
