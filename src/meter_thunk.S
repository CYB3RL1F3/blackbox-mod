/*
 * Live meters (meter.c): in place of the two "pad mix -> output bus" calls, bl FUN_0804da6c @0x0805aa12 (Sample /
 * Multi pads) and @0x08068c0e (Clip / Slicer). r0 = the bus, r1 = the pad's mix buffer, r4 = the pad. Record the
 * buffer's peak, then go on into FUN_0804da6c with r0 / r1 as they were. An AAPCS call boundary, so meter_peak may
 * use the float registers. FUN_0804da6c is reached through fx34_mix (rename_thunk.S: stock's without bank 2), with the
 * pad in r2, which FX3 / FX4's sends need (fx34.c); r2 is free here (stock's call takes two arguments).
 */
    .syntax unified
    .thumb
    .text

    .global meter_add
    .thumb_func
    .type meter_add, %function
meter_add:
    push    {r0, r1, r4, lr}
    mov     r0, r4                  @ pad
    bl      meter_peak              @ (pad, buffer in r1)
    pop     {r0, r1, r4, lr}
    mov     r2, r4                  @ the pad, for fx34_mix_b2
    b.w     fx34_mix
