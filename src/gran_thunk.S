/*
 * Granular pads (CYBERBOX 2.5, CPU only: the same output bit for bit; gran_b2.c, test_gran.py).
 * Through rename_thunk.S's rn_hook: with bank 2 live its body, without it stock's, every argument register,
 * the stack and lr as the call site left them.
 *
 * gran_rs: the first of the granular voice's two calls to the four-point resampler FUN_080603ec (bl @0x08057f78, left;
 * the second, @0x08057f92, is the right). Bank 2 does both channels in one pass and returns past the second call.
 * (The +0.0 fill FUN_0805f614 that every pad type and the mixer call is patches/cpu.py BUS's, in stock's own bytes.)
 */
    .syntax unified
    .thumb
    .text

    .global gran_rs
    .thumb_func
    .type gran_rs, %function
gran_rs:
    adr.w   r12, .Lgran_rs
    b.w     rn_hook

    .balign 4
.Lgran_rs:   .word 0x080603ed, gran_rs_b2        /* the resampler; bank 2: both channels, one pass */
