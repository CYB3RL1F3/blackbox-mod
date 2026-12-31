/*
 * FX4: the flanger, one block of wet in place. Original 1010music Blackbox, firmware 3.1.9. Flash bank 2 (fx34.c calls
 * it only with bank 2 live); no firmware calls, so the Mac builds it as it is for the tests (test_fx34.py).
 *
 * The pad insert's flanger (insert_dsp.c flanger()) is the model: the same fractional delay line read with linear
 * interpolation (FL_LINE samples a channel), the same soft clip in the feedback path, its own state here. A sine LFO (insert_dsp.c's parabola),
 * the right channel 90 degrees ahead. The delay sweeps between Delay x (1 - Depth) and Delay:
 *   d = Delay x (1 - Depth x (1 + lfo) / 2), at least one sample, at most the line.
 *   Rate     0.02 .. 10 Hz, log (FL_RATES steps; the knob shows the value used)
 *   Depth    0 .. 100 % of Delay
 *   Feedback -95 .. +95 % (negative inverts), soft-clipped: the loop stays bounded and decays once the input stops
 *   Delay    0.1 .. 15 ms, log (FL_DELAYS steps)
 * No dry inside the effect: the output is the delayed signal only. Delay, Depth and Feedback ramp across the block from
 * where the last one ended; Rate only changes the LFO's speed (its phase runs on). The read positions are worked out at
 * each block's two ends and joined by a straight line (the cost: ~50 instructions a frame for both channels).
 */
#pragma GCC optimize("O2", "no-tree-loop-distribute-patterns")
#include "fx/fx34.h"
#include "fx/fl_tables.inc"

#define FS 48000.0f

static inline float clampf(float x, float lo, float hi)
{
    return x < lo ? lo : x > hi ? hi : x;
}

static inline int clampi(int x, int lo, int hi)
{
    return x < lo ? lo : x > hi ? hi : x;
}

static inline float sat(float x)
{
    x = clampf(x, -1.5f, 1.5f);
    return x * (1.0f - 0.148148f * x * x);
}

/* one cycle over 2^32, -1 .. 1 (insert_dsp.c's) */
static inline float sine(uint32_t phase)
{
    float y = (float)(int32_t)phase * (1.0f / 2147483648.0f);
    return 4.0f * y * (1.0f - (y < 0.0f ? -y : y));
}

void flanger_reset(struct flange_state *s)
{
    s->w = s->phase = 0;
    s->base = s->depth = s->fb = 0.0f;
    s->loop[0] = s->loop[1] = 0.0f;
    s->primed = 0;
    for (int c = 0; c < 2; c++)
        for (int i = 0; i < FL_LINE; i++)
            s->line[c][i] = 0.0f;
}

void flanger_run(struct flange_state *s, const struct flange_knobs *k, float *l, float *r, int n)
{
    if (n <= 0)
        return;
    float hz = fl_rate_hz[clampi(k->rate, 0, FL_RATES - 1)];
    uint32_t inc = (uint32_t)(hz * (4294967296.0f / FS));
    float base1 = fl_delay_ms[clampi(k->delay, 0, FL_DELAYS - 1)] * (FS / 1000.0f);
    float depth1 = (float)clampi(k->depth, 0, 1000) * 0.001f, fb1 = (float)clampi(k->fb, -950, 950) * 0.001f;
    if (!s->primed || !(s->loop[0] == s->loop[0]) || !(s->loop[1] == s->loop[1])) {   /* a NaN: start clean */
        s->loop[0] = s->loop[1] = 0.0f;
        s->base = base1;
        s->depth = depth1;
        s->fb = fb1;
        s->primed = 1;
    }
    /* the two read positions at the block's start and end (the LFO, Delay and Depth there), then a straight line
       between: at 10 Hz a block of 128 frames is 10 degrees of the LFO, and the line is within 0.4 % of it */
    float inv = 1.0f / (float)n;
    uint32_t ph = s->phase, ph1 = ph + inc * (uint32_t)n;
    float h0 = 0.5f * s->depth * s->base, h1 = 0.5f * depth1 * base1;
    float dl = clampf(s->base - h0 * (1.0f + sine(ph)), 1.0f, (float)(FL_LINE - 4));
    float dr = clampf(s->base - h0 * (1.0f + sine(ph + 0x40000000u)), 1.0f, (float)(FL_LINE - 4));
    float dl1 = clampf(base1 - h1 * (1.0f + sine(ph1)), 1.0f, (float)(FL_LINE - 4));
    float dr1 = clampf(base1 - h1 * (1.0f + sine(ph1 + 0x40000000u)), 1.0f, (float)(FL_LINE - 4));
    float ddl = (dl1 - dl) * inv, ddr = (dr1 - dr) * inv;
    float fb = s->fb, dfb = (fb1 - fb) * inv;
    float ll = s->loop[0], lr = s->loop[1];
    float *linel = s->line[0], *liner = s->line[1];
    uint32_t w = s->w;
    for (int i = 0; i < n; i++) {
        dl += ddl;
        dr += ddr;
        fb += dfb;
        linel[w & (FL_LINE - 1)] = l[i] + fb * sat(ll);
        liner[w & (FL_LINE - 1)] = r[i] + fb * sat(lr);
        int wl = (int)dl, wr = (int)dr;
        float fl = dl - (float)wl, fr = dr - (float)wr;
        float a0 = linel[(w - (uint32_t)wl) & (FL_LINE - 1)], a1 = linel[(w - (uint32_t)wl - 1u) & (FL_LINE - 1)];
        float b0 = liner[(w - (uint32_t)wr) & (FL_LINE - 1)], b1 = liner[(w - (uint32_t)wr - 1u) & (FL_LINE - 1)];
        ll = a0 + fl * (a1 - a0);
        lr = b0 + fr * (b1 - b0);
        l[i] = ll;
        r[i] = lr;
        w++;
    }
    ph = ph1;
    s->w = w;
    s->phase = ph;
    s->loop[0] = ll;
    s->loop[1] = lr;
    s->base = base1;
    s->depth = depth1;
    s->fb = fb1;
}
