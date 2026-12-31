/*
 * The reverb process method's core call (bl FUN_08074f50 @0x0806318e): r0 state, r1 in, r2 outL, r3 outR, [sp] n.
 * The object (r4 there) is needed to find which reverb cell this is, so park it, then fall into fx2_core with the
 * call's own registers and stack untouched.
 */
    .syntax unified
    .thumb
    .text

    .global fx2_core_thunk
    .thumb_func
    .type fx2_core_thunk, %function
fx2_core_thunk:
    ldr     r12, =0x38800b00
    str     r4, [r12]
    b.w     fx2_core

/*
 * The pre-delay line's constructor (FUN_0806a464, called @0x08063468 in main at boot, before the reverb is linked in:
 * test_peak.py) now clears its line itself, as fx2_predelay_ctor here did until 2.5: patches/fx2.py rewrites it in
 * place with one channel of the size the line can use, so the first block that sends to the reverb still spends
 * nothing on clearing it.
 */
    .ltorg
