/*
 * Pitch (bank 2): both channels of a stereo sample voice resampled in one pass.
 *
 * Off its root note a stereo Sample / Multisample voice reads through stock's FUN_08055f0c, which runs its kernel
 * twice, left then right (Normal FUN_080619d0 @0x0805619a / 0x080561be, HighQ FUN_08061a64 @0x08056098 /
 * 0x080560bc), with the same rate, start position and fraction. The reading point, its whole part and its fraction
 * are therefore the same for both channels: this works them out once and applies each channel's curve to them.
 * When the reading point stays between the same four source samples (pitch down), the curve terms that depend only
 * on those samples are kept instead of worked out again.
 * Every float and double operation is stock's own, in stock's order, with stock's fused multiply-adds and nothing
 * else fused (built -ffp-contract=off, build.sh): the output is bit for bit the two stock calls' (test_pitchpair.py).
 *
 * Called by read_kernel (filter.c) at the left call, only with bank 2 live and no machine Fidelity. frame = the stock
 * reader's sp at that call: [0] left fraction pointer, [1] left output, [2] frames, +0x1c the right fraction,
 * +0x24 the right source, +0x2c the right output buffer, +0x6c the output offset. The shared new position goes back
 * bit-inverted (negative): read_kernel sees it at the right call, restore it and do nothing else.
 */
#include <stdint.h>

#include "filters/filter.h"

#define FRAME(t, o) (*(t *)(frame + (o)))

void pair_read(float rate, const float *src, int pos, int *newpos, float **fp)
{
    uint8_t *frame = (uint8_t *)fp;
    float *dl = FRAME(float *, 4), *dr = FRAME(float *, 0x2c) + FRAME(int, 0x6c);
    int n = FRAME(int, 8);
    const float *pl = src + pos - 1, *pr = FRAME(const float *, 0x24) + pos - 1;
    float f = *FRAME(float *, 0);

    if (n > 0 && !*(const int32_t *)(PARK->pad + 0x578)) { /* Normal: stock's 4-point cubic */
        for (;;) {
            float l1 = pl[1], la = ((pl[3] - pl[2]) - pl[0]) + l1, ld = pl[2] - pl[0], lb = (pl[0] - l1) - la;
            float r1 = pr[1], ra = ((pr[3] - pr[2]) - pr[0]) + r1, rd = pr[2] - pr[0], rb = (pr[0] - r1) - ra;
            int k;
            do {
                float f2 = f * f, s = rate + f;
                k = (int)s;
                *dl++ = __builtin_fmaf(ld, f, __builtin_fmaf(la * f, f2, lb * f2)) + l1;
                *dr++ = __builtin_fmaf(rd, f, __builtin_fmaf(ra * f, f2, rb * f2)) + r1;
                f = s - (float)k;
            } while (--n && !k);
            pl += k;
            pr += k;
            if (!n)
                break;
        }
    } else if (n > 0) { /* HighQ: stock's Hermite, partly in double */
        for (;;) {
            double l0 = pl[0], l1 = pl[1], l2 = pl[2], l3 = pl[3];
            double l6 = __builtin_fma(l0, -0.5, l1 * 1.5), l7 = __builtin_fma(-l1, 2.5, l0) + (double)(pl[2] + pl[2]);
            double ld = __builtin_fma(l0, -0.5, l2 * 0.5);
            float lc2 = (float)__builtin_fma(l3, 0.5, __builtin_fma(-l2, 1.5, l6)), lc3 = (float)__builtin_fma(-l3, 0.5, l7);
            double r0 = pr[0], r1 = pr[1], r2 = pr[2], r3 = pr[3];
            double r6 = __builtin_fma(r0, -0.5, r1 * 1.5), r7 = __builtin_fma(-r1, 2.5, r0) + (double)(pr[2] + pr[2]);
            double rd = __builtin_fma(r0, -0.5, r2 * 0.5);
            float rc2 = (float)__builtin_fma(r3, 0.5, __builtin_fma(-r2, 1.5, r6)), rc3 = (float)__builtin_fma(-r3, 0.5, r7);
            int k;
            do {
                float f2 = f * f, s = rate + f;
                double df = f;
                k = (int)s;
                *dl++ = (float)(__builtin_fma(ld, df, (double)__builtin_fmaf(lc2 * f, f2, lc3 * f2)) + l1);
                *dr++ = (float)(__builtin_fma(rd, df, (double)__builtin_fmaf(rc2 * f, f2, rc3 * f2)) + r1);
                f = s - (float)k;
            } while (--n && !k);
            pl += k;
            pr += k;
            if (!n)
                break;
        }
    }
    *FRAME(float *, 0) = f;
    FRAME(float, 0x1c) = f;
    *newpos = ~((int)(pl - src) + 1);
}
