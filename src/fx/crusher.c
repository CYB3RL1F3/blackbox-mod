/*
 * FX3: the crusher, one block of wet in place. Original 1010music Blackbox, firmware 3.1.9. Flash bank 2 (fx34.c calls
 * it only with bank 2 live); no firmware calls, so the Mac builds it as it is for the tests (test_fx34.py).
 *
 * Order: Drive -> Crush (sample and hold) -> Bits (quantise) -> Gain. Aliasing is intended: no anti-alias filter.
 *   Drive  0..100 %: 0..+36 dB into a soft clipper (insert_dsp.c's sat). 0 % bypasses it; leaving or reaching 0 % fades
 *          the clipper in or out across the block, so the knob never clicks there either.
 *   Crush  0..100 %: the hold rate 48 kHz down to 1 kHz, log. 0 % holds every sample (bypass, exactly). The hold's
 *          phase carries over between blocks.
 *   Bits   16..1, whole steps: round to the nearest of 2^(bits-1) levels a side. 16 bypasses. It steps (no ramp).
 *   Gain   -24..+12 dB.
 * Drive's gain, Crush's rate and Gain ramp from where the last block ended to their new values across the block.
 * Silence in gives exact silence out (every stage maps 0 to 0).
 */
#pragma GCC optimize("O2", "no-tree-loop-distribute-patterns")
#include "fx/fx34.h"

static inline float clampf(float x, float lo, float hi)
{
    return x < lo ? lo : x > hi ? hi : x;
}

static inline int clampi(int x, int lo, int hi)
{
    return x < lo ? lo : x > hi ? hi : x;
}

/* 2^x, within 0.3 % (insert_dsp.c's) */
static float exp2_f(float x)
{
    if (x < -30.0f)
        return 0.0f;
    int i = (int)x - (x < 0.0f);
    float f = x - (float)i, p = 1.0f + f * (0.6565f + f * 0.3435f);
    union { float f; uint32_t u; } v;
    v.u = (uint32_t)(i + 127) << 23;
    return v.f * p;
}

/* soft clip: unity at zero, flat from |x| = 1.5, ceiling 1 (insert_dsp.c's) */
static inline float sat(float x)
{
    x = clampf(x, -1.5f, 1.5f);
    return x * (1.0f - 0.148148f * x * x);
}

static inline float quant(float x, float q, float iq)
{
    float v = clampf(x * q, -1.0e9f, 1.0e9f);
    return (float)(int32_t)(v + (v < 0.0f ? -0.5f : 0.5f)) * iq;
}

void crusher_reset(struct crush_state *s)
{
    s->phase = s->held[0] = s->held[1] = 0.0f;
    s->step = s->drive_g = s->gain = 1.0f;
    s->drive_mix = 0.0f;
    s->primed = 0;
}

void crusher_run(struct crush_state *s, const struct crush_knobs *k, float *l, float *r, int n)
{
    if (n <= 0)
        return;
    int bits = clampi(k->bits, 1, 16), gain = clampi(k->gain, -24000, 12000);
    float c = (float)clampi(k->crush, 0, 1000) * 0.001f, dr = (float)clampi(k->drive, 0, 1000) * 0.001f;
    float step1 = c > 0.0f ? exp2_f(-5.5849625f * c) : 1.0f;          /* log2(48 kHz / 1 kHz) = 5.585 */
    float dg1 = exp2_f(dr * 36.0f * 0.16609640f);                     /* 10^(dB / 20) */
    float mix1 = dr > 0.0f ? 1.0f : 0.0f;
    float g1 = gain == 0 ? 1.0f : exp2_f((float)gain * 1.66096405e-4f);
    if (!s->primed || !(s->phase >= 0.0f && s->phase < 1.0f)) {       /* also catches a NaN left in the state */
        s->phase = 0.0f;
        s->held[0] = s->held[1] = 0.0f;
        s->step = step1;
        s->drive_g = dg1;
        s->drive_mix = mix1;
        s->gain = g1;
        s->primed = 1;
    }
    float inv = 1.0f / (float)n;
    float st = s->step, dst = (step1 - st) * inv;
    float dg = s->drive_g, ddg = (dg1 - dg) * inv;
    float m = s->drive_mix, dm = (mix1 - m) * inv;
    float g = s->gain, dgg = (g1 - g) * inv;
    float ph = s->phase, hl = s->held[0], hr = s->held[1];
    float q = (float)(1u << (bits - 1)), iq = 1.0f / q;
    int drive = m > 0.0f || mix1 > 0.0f, quantise = bits < 16;
    for (int i = 0; i < n; i++) {
        float xl = l[i], xr = r[i];
        st += dst;
        g += dgg;
        if (drive) {
            dg += ddg;
            m += dm;
            xl += m * (sat(xl * dg) - xl);
            xr += m * (sat(xr * dg) - xr);
        }
        ph += st;
        if (ph >= 1.0f) {
            ph -= 1.0f;
            hl = xl;
            hr = xr;
        }
        float yl = hl, yr = hr;
        if (quantise) {
            yl = quant(yl, q, iq);
            yr = quant(yr, q, iq);
        }
        l[i] = yl * g;
        r[i] = yr * g;
    }
    s->phase = ph >= 0.0f && ph < 1.0f ? ph : 0.0f;
    s->held[0] = hl;
    s->held[1] = hr;
    s->step = step1;
    s->drive_g = dg1;
    s->drive_mix = mix1;
    s->gain = g1;
}
