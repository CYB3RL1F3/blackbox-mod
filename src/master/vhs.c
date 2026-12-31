/*
 * VHS, Master FX type 1: the DSP (master.c has the settings, the list and the glue). Moved here from master.c in 3.3.y
 * so it lives in flash bank 2 (build.sh BANK2_SRCS): bank 1 was down to ~1.8 KB. Leaf DSP, no calls out of bank 2;
 * master.c only calls it when bank 2 is live (the backup SRAM clock is on by then), and passes through without it.
 *
 * Clean-room, after the Chase Bliss Generation Loss manual: a worn tape / VHS machine.
 *   Saturate -> short modulated delay (Wow slow + deep, Flutter fast + shallow) -> Dropout (random level dropouts, one
 *   or both channels) -> Hi Cut (12 dB) -> Lo Cut (6 dB) -> + Noise (hiss).
 * The delay line is 256 stereo 16-bit frames in the backup SRAM, so the wet path is 16-bit with 6 dB of headroom.
 */
#include <stdint.h>
#include "master/vhs.h"

#pragma GCC optimize("O2", "no-tree-loop-distribute-patterns")   /* bank 2: built for speed (3.3.y: -5 % instructions measured) */

#define FS        48000.0f
#define LINE      256                    /* frames, power of two */
#define LINE_GAIN 16384.0f               /* 16-bit store with 6 dB of headroom */
#define WOW_MAX   100.0f                 /* frames of swing each way (2.1 ms) */
#define FLUT_MAX  14.0f                  /* 0.29 ms */
#define BASE_DLY  2.0f

struct gl_state {
    uint32_t magic;
    uint32_t wpos, ph_wow, ph_flut, rng, timer;
    float dw, df;                        /* smoothed swing depths, frames */
    float lp1[2], lp2[2], hp[2];
    float g[2], gt[2];                   /* dropout gain and its target, per channel */
};
#define GL   ((volatile struct gl_state *)0x38800f20u)
#define GLBUF ((int16_t *)0x38800b20u)   /* LINE x 2 int16 = 0x400 bytes, up to 0x38800f20 */
#define MAGIC VHS_MAGIC                  /* "GL01" */

static inline float exp2_fast(float x)
{
    if (x < -30.0f)
        return 0.0f;
    int i = (int)x - (x < 0.0f);
    float f = x - (float)i, p = 1.0f + f * (0.6565f + f * 0.3435f);
    union { float f; uint32_t u; } v;
    v.u = (uint32_t)(i + 127) << 23;
    return v.f * p;
}

/* sin(2 pi phase / 2^32), parabola */
static inline float lfo(uint32_t ph)
{
    float x = (float)(int32_t)ph * (1.0f / 2147483648.0f);
    return 4.0f * x * (1.0f - (x < 0.0f ? -x : x));
}

static inline float softclip(float x)
{
    x = x < -3.0f ? -3.0f : x > 3.0f ? 3.0f : x;
    return x * (27.0f + x * x) / (27.0f + 9.0f * x * x);
}

static inline float rnd(uint32_t *s)
{
    *s = *s * 1664525u + 1013904223u;
    return (float)(*s >> 8) * (1.0f / 16777216.0f);
}

/* One channel of one frame: Saturate, the line, Dropout, Hi Cut, Lo Cut, Noise. Its state is the caller's locals. */
static inline __attribute__((always_inline)) float vhs_chan(float x, int c, uint32_t wpos, int di, float frac, float gt,
    float *g, float *lp1, float *lp2, float *hp, uint32_t *rng, float sat_mix, float drive, float makeup, float hicut,
    float lp_a, float locut, float hp_a, float hiss)
{
    x = (x + sat_mix * (softclip(x * drive) * makeup - x)) * LINE_GAIN;   /* Saturate 0 = clean */
    x = x > 32767.0f ? 32767.0f : x < -32767.0f ? -32767.0f : x;
    GLBUF[(wpos & (LINE - 1)) * 2 + c] = (int16_t)x;
    float a = (float)GLBUF[((wpos - (uint32_t)di) & (LINE - 1)) * 2 + c];
    float b = (float)GLBUF[((wpos - (uint32_t)di - 1) & (LINE - 1)) * 2 + c];
    float y = (a + (b - a) * frac) * (1.0f / LINE_GAIN);
    *g += (gt - *g) * 0.003f;
    y *= *g;
    if (hicut > 0.0f) {
        *lp1 += (y - *lp1) * lp_a;
        *lp2 += (*lp1 - *lp2) * lp_a;
        y = *lp2;
    }
    if (locut > 0.0f) {
        *hp += (y - *hp) * hp_a;
        y -= *hp;
    }
    return y + hiss * (2.0f * rnd(rng) - 1.0f);
}

void vhs_block(const struct vhs_params *p, float *l, float *r, int n)
{
    if (GL->magic != MAGIC) {
        for (int i = 0; i < LINE * 2; i++)
            GLBUF[i] = 0;
        for (unsigned i = 0; i < sizeof(struct gl_state) / 4; i++)
            ((volatile uint32_t *)GL)[i] = 0;
        GL->rng = 0x2545f491u;
        GL->g[0] = GL->g[1] = GL->gt[0] = GL->gt[1] = 1.0f;
        GL->magic = MAGIC;
    }
    float wow = p->wow, flut = p->flut, sat = p->sat, fail = p->fail, noise = p->noise;
    float hicut = p->hicut, locut = p->locut;

    float drive = 1.0f + 3.0f * sat, makeup = exp2_fast(-0.5f * 1.5850f * sat * (2.0f - sat));   /* ~1 / sqrt(drive) */
    float sat_mix = sat * 4.0f > 1.0f ? 1.0f : sat * 4.0f;
    float dw_t = wow * WOW_MAX, df_t = flut * FLUT_MAX;
    uint32_t inc_wow = (uint32_t)((0.4f + 1.6f * wow) * (4294967296.0f / FS));
    uint32_t inc_flut = (uint32_t)((6.0f + 8.0f * flut) * (4294967296.0f / FS));
    /* one-pole coefficients: 20 kHz .. 1 kHz, 20 Hz .. 800 Hz */
    float lp_a = 1.0f - exp2_fast(-1.4427f * 6.2832f * 20000.0f * exp2_fast(-4.32f * hicut) / FS);
    float hp_a = 1.0f - exp2_fast(-1.4427f * 6.2832f * 20.0f * exp2_fast(5.32f * locut) / FS);
    float hiss = noise * noise * 0.02f;

    /* 2.5: the state in true locals, not a local copy of the struct (whose address the word copies took, so every
       field went through memory each frame): the same values, the same operations in the same order */
    uint32_t wpos = GL->wpos, ph_wow = GL->ph_wow, ph_flut = GL->ph_flut, rng = GL->rng, timer = GL->timer;
    float dw = GL->dw, df = GL->df, lp1_0 = GL->lp1[0], lp1_1 = GL->lp1[1], lp2_0 = GL->lp2[0], lp2_1 = GL->lp2[1];
    float hp_0 = GL->hp[0], hp_1 = GL->hp[1], g_0 = GL->g[0], g_1 = GL->g[1], gt_0 = GL->gt[0], gt_1 = GL->gt[1];
    for (int i = 0; i < n; i++) {
        dw += (dw_t - dw) * 0.0002f;
        df += (df_t - df) * 0.0002f;
        ph_wow += inc_wow;
        ph_flut += inc_flut;
        float d = BASE_DLY + dw * (1.0f + lfo(ph_wow)) + df * (1.0f + lfo(ph_flut));
        int di = (int)d;
        float frac = d - (float)di;

        if (fail <= 0.0f) {
            gt_0 = gt_1 = 1.0f;
            timer = 0;
        } else if (timer) {
            timer--;
        } else if (gt_0 < 1.0f || gt_1 < 1.0f) {             /* a dropout ends; wait for the next */
            gt_0 = gt_1 = 1.0f;
            timer = (uint32_t)((0.1f + rnd(&rng) * (0.15f + 4.0f * (1.0f - fail))) * FS);
        } else {                                             /* a dropout starts: 20 .. 220 ms */
            float depth = 1.0f - fail * (0.4f + 0.6f * rnd(&rng)), side = rnd(&rng);
            gt_0 = side < 0.25f ? 1.0f : depth;
            gt_1 = side >= 0.25f && side < 0.5f ? 1.0f : depth;
            timer = (uint32_t)((0.02f + 0.2f * rnd(&rng)) * FS);
        }

        l[i] = vhs_chan(l[i], 0, wpos, di, frac, gt_0, &g_0, &lp1_0, &lp2_0, &hp_0, &rng, sat_mix, drive, makeup, hicut,
                        lp_a, locut, hp_a, hiss);
        r[i] = vhs_chan(r[i], 1, wpos, di, frac, gt_1, &g_1, &lp1_1, &lp2_1, &hp_1, &rng, sat_mix, drive, makeup, hicut,
                        lp_a, locut, hp_a, hiss);
        wpos++;
    }
    GL->wpos = wpos, GL->ph_wow = ph_wow, GL->ph_flut = ph_flut, GL->rng = rng, GL->timer = timer;
    GL->dw = dw, GL->df = df, GL->lp1[0] = lp1_0, GL->lp1[1] = lp1_1, GL->lp2[0] = lp2_0, GL->lp2[1] = lp2_1;
    GL->hp[0] = hp_0, GL->hp[1] = hp_1, GL->g[0] = g_0, GL->g[1] = g_1, GL->gt[0] = gt_0, GL->gt[1] = gt_1;
}
