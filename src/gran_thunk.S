/*
 * Granular pads (CPU only: the same output bit for bit; gran_b2.c, test_gran.py).
 * Through rename_thunk.S's rn_hook: with bank 2 live its body, without it stock's, every argument register,
 * the stack and lr as the call site left them.
 *
 * gran_grain (2.8): the granular voice's one call of the grain renderer FUN_08057db8 (bl @0x08058086; one grain, one
 * block). It took the place of 2.5's gran_rs, which stood on the first of that function's two resampler calls
 * (@0x08057f78): bank 2 now does the whole function, and without bank 2 all of it is stock's again.
 * (The +0.0 fill FUN_0805f614 that every pad type and the mixer call is patches/cpu.py BUS's, in stock's own bytes.)
 */
    .syntax unified
    .thumb
    .text

    .global gran_grain
    .thumb_func
    .type gran_grain, %function
gran_grain:
    adr.w   r12, .Lgran_grain
    b.w     rn_hook

    .balign 4
.Lgran_grain:   .word 0x08057db9, gran_grain_b2     /* one grain, one block */
