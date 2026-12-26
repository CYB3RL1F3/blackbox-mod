/*
 * Bank 2 half of gran_thunk.S (CYBERBOX 2.5): one of stock's hot loops, done with fewer instructions and the same
 * result bit for bit (test_gran.py holds it against stock's on random input). Reached only with b2_live().
 */

/*
 * gran_rs_b2: the granular voice's two resampler calls (FUN_080603ec @0x08057f78 left, @0x08057f92 right) in one pass.
 * Both calls start from the same phase (the left one from a copy of the voice's [r4+0x20]) with the same rate (s0, the
 * voice's [r4+0x24]), limit (r1) and count, so the stepping is shared and only the four-point kernel runs twice - each
 * channel with stock's very operations in stock's order. Entered as the first call: r0 = left source, r1 = limit,
 * r2 = &left index, r3 = &left phase, [sp] = left output, [sp+4] = n; r4 = the voice; the caller's frame holds the
 * right source at [sp+0x28], the right output at [sp+0x30] and the right index at [sp+0x34]. Everything both calls
 * leave is left the same (both indexes, both phases, both outputs, the fifth-argument slot); then it returns to
 * 0x08057f96, after the second call, whose setup only loads registers that are dead there.
 *
 * CYBERBOX 2.6: the two channels' instructions are interleaved (each channel's operations, operands and order are
 * stock's; only independent instructions of the two channels are paired, so the M7's dual issue hides the FP
 * latencies), and the kernel's coefficients - which depend only on the four source samples at the index - are
 * computed once per index and reused while the index does not move (a pitched-down grain: rate < 1). The per-frame
 * part (t, t^2, the products and sums) is stock's, in stock's order, on the same values.
 * Both rely on the outputs not overlapping the samples the kernels read (in stock the left call ends before the right
 * call starts, and each frame reads the samples again). That is checked once per call: on any overlap, stock's
 * resampler runs as the first call with every argument as the call site left it (lr included), and stock's own
 * second call follows at 0x08057f92 - stock's result bit for bit whatever the buffers. The loop counts the frames left
 * down in n's register (no frame counter to increment), so no rate costs more instructions than the 2.5 loop.
 */
__attribute__((naked)) void gran_rs_b2(void)
{
    __asm__ volatile(
        "push    {r4-r9, lr}\n"
        "ldrd    r5, r9, [sp, #28]\n"         /* left output, n */
        "ldr     r6, [sp, #28 + 0x28]\n"      /* right source */
        "ldr     r7, [sp, #28 + 0x30]\n"      /* right output */
        "cmp     r9, #0\n"
        "ble     8f\n"                        /* nothing written */
        /* overlap check: outputs [r5, r5 + 4n), [r7, r7 + 4n) against the samples read, [src, src + 4 (max(limit, 0)
           + 4)) (a read is at index 0..3, or at index + 3 with index + 4 < limit); the four ends computed once */
        "bic     r8, r1, r1, asr #31\n"       /* max(limit, 0) */
        "add.w   r8, r8, #4\n"
        "add.w   r12, r0, r8, lsl #2\n"       /* the left source's end */
        "add.w   r8, r6, r8, lsl #2\n"        /* the right source's end */
        "add.w   lr, r5, r9, lsl #2\n"        /* the left output's end */
        "add.w   r4, r7, r9, lsl #2\n"        /* the right output's end */
        "cmp     r5, r12\n"                   /* left output vs left source */
        "bhs     7f\n"
        "cmp     r0, lr\n"
        "blo     5f\n"
    "7:\n"
        "cmp     r5, r8\n"                    /* left output vs right source */
        "bhs     7f\n"
        "cmp     r6, lr\n"
        "blo     5f\n"
    "7:\n"
        "cmp     r7, r12\n"                   /* right output vs left source */
        "bhs     7f\n"
        "cmp     r0, r4\n"
        "blo     5f\n"
    "7:\n"
        "cmp     r7, r8\n"                    /* right output vs right source */
        "bhs     6f\n"
        "cmp     r6, r4\n"
        "blo     5f\n"
    "6:\n"
        "str     r7, [sp, #28]\n"             /* the fifth-argument slot as the second call leaves it */
        "vldr    s13, [r3]\n"                 /* the phase */
        "movs    r8, #0\n"                    /* the index */
        "vmov.f32 s8, #1.0\n"
    "1:\n"                                    /* the coefficients at index r8, left (s12 s14 s15 s11) and right
                                                 (s3 s4 s5 s2): stock's operations on the four samples */
        "add.w   r12, r0, r8, lsl #2\n"
        "add.w   r4, r6, r8, lsl #2\n"
        "vldr    s12, [r12, #8]\n"
        "vldr    s3, [r4, #8]\n"
        "vldr    s14, [r12, #12]\n"
        "vldr    s4, [r4, #12]\n"
        "vldr    s10, [r12]\n"
        "vldr    s1, [r4]\n"
        "vsub.f32 s14, s14, s12\n"
        "vsub.f32 s4, s4, s3\n"
        "vldr    s11, [r12, #4]\n"
        "vldr    s2, [r4, #4]\n"
        "vsub.f32 s12, s12, s10\n"
        "vsub.f32 s3, s3, s1\n"
        "vsub.f32 s14, s14, s10\n"
        "vsub.f32 s4, s4, s1\n"
        "vsub.f32 s15, s10, s11\n"
        "vsub.f32 s5, s1, s2\n"
        "vadd.f32 s14, s14, s11\n"
        "vadd.f32 s4, s4, s2\n"
        "vsub.f32 s15, s15, s14\n"
        "vsub.f32 s5, s5, s4\n"
    "4:\n"                                    /* one frame: stock's products and sums at the phase s13 (stock's
                                                 s14 *= t, s15 *= t^2 go to s10 / s6, right s1 / s7) */
        "vmul.f32 s9, s13, s13\n"
        "vmul.f32 s10, s14, s13\n"
        "vmul.f32 s1, s4, s13\n"
        "vmul.f32 s6, s15, s9\n"
        "vmul.f32 s7, s5, s9\n"
        "vfma.f32 s6, s9, s10\n"
        "vfma.f32 s7, s9, s1\n"
        "vfma.f32 s6, s12, s13\n"
        "vfma.f32 s7, s3, s13\n"
        "vadd.f32 s13, s13, s0\n"             /* the shared step */
        "vadd.f32 s6, s6, s11\n"
        "vadd.f32 s7, s7, s2\n"
        "vcmpe.f32 s13, s8\n"
        "vstmia  r5!, {s6}\n"
        "vstmia  r7!, {s7}\n"
        "vmrs    APSR_nzcv, fpscr\n"
        "blt     2f\n"
        "vcvt.s32.f32 s15, s13\n"
        "vmov    r12, s15\n"
        "vcvt.f32.s32 s15, s15\n"
        "add     r8, r12\n"
        "vsub.f32 s13, s13, s15\n"
        "add.w   r12, r8, #4\n"
        "cmp     r12, r1\n"
        "bge     3f\n"
        "subs    r9, r9, #1\n"                /* frames left */
        "bne     1b\n"                        /* the index moved: new coefficients */
        "b       3f\n"
    "2:\n"
        "subs    r9, r9, #1\n"
        "bne     4b\n"                        /* the same index: the same coefficients */
    "3:\n"
        "str     r8, [r2]\n"                  /* left index and phase */
        "vstr    s13, [r3]\n"
        "str     r8, [sp, #28 + 0x34]\n"      /* right index */
        "pop     {r4-r9, lr}\n"
        "vstr    s13, [r4, #0x20]\n"          /* right phase: the voice's own */
        "ldr.w   pc, =0x08057f97\n"           /* after the second call */
    "5:\n"
        "pop     {r4-r9, lr}\n"               /* an overlap: stock's first call, then stock's second at 0x08057f92 */
        "ldr.w   pc, =0x080603ed\n"
    "8:\n"                                    /* n <= 0: nothing written, the index 0, the phase as it was */
        "str     r7, [sp, #28]\n"
        "vldr    s13, [r3]\n"
        "movs    r8, #0\n"
        "b       3b\n"
        ".ltorg\n");
}
