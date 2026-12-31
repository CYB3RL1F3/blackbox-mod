/*
 * ChopShop's placement: where the chops go, from the beat grid and the attack scan's hits. Original 1010music Blackbox,
 * firmware 3.1.9. Flash bank 2 (CYBERBOX: moved out of chop.c to make room in bank 1), leaf code: it calls nothing.
 * chop.c's driver reaches it only with bank 2 live (b2_live), and the Mac build (host/build.sh, libchop) takes it as
 * it is.
 */
#include <stdint.h>
#include "chop/chop.h"

#define CHOP_MAX 128
#define PICKUP_MIN 64 /* frames: beat one later than this gets a pickup slice at 0 */

/* Slice points every unit_beats beats from anchor (beat one, frames) over a file of len frames at fpb frames a beat.
   Returns the count written to out (at most max). */
int chop_beats(int32_t *out, int max, int32_t len, int32_t anchor, float fpb, float unit_beats)
{
    double step = (double)fpb * (double)unit_beats;
    int n = 0;
    if (!(step >= 16.0) || len <= 0 || max <= 0)
        return 0;
    if (anchor < 0 || anchor >= len)
        anchor = 0;
    if (anchor > PICKUP_MIN)
        out[n++] = 0;
    for (int k = 0; n < max; k++)
    {
        double p = (double)anchor + (double)k * step;
        if (p >= (double)len)
            break;
        out[n++] = (int32_t)(p + 0.5);
    }
    return n;
}

/*
 * Every chop on a hit of the attack scan (chop_dsp.c; asked 10-27: the markers must land on the real hits, the way
 * stock's transient Scan does). Hits quieter than ON_FLOOR x the loudest are never used (silence, fades, noise).
 *   Grid chops (chop_onto_hits): each point to the nearest hit within half a step either way, among those no more
 *         than 10 dB under the loudest there (a click in a gap does not win over the snare beside it); a point with
 *         none there is dropped. The file start stays a slice (the audio before the first hit must stay playable).
 *   Find: the file cut into `want` equal stretches; in each, the loudest, sharpest hit, nudged by a seeded random
 *         0.6..1.4 so another roll (another seed) finds other chops.
 *   Random: `want` different hits at random.
 * Unsorted out[] (chop_poll tidies). Returns the count (fewer when the file has fewer hits).
 */
#define ON_FLOOR 0.001f /* -30 dB (plain energy) */
#define ON_NEAR 0.1f    /* grid chops: hits within 10 dB of the loudest in reach */

static uint32_t rnd(uint32_t *s)
{
    uint32_t x = *s ? *s : 0x9e3779b9u;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    *s = x;
    return x;
}

static float sqrt_(float x)
{
#ifdef STR_HOST
    return __builtin_sqrtf(x);
#else
    float r;
    __asm__("vsqrt.f32 %0, %1" : "=t"(r) : "t"(x));
    return r;
#endif
}

static float floor_of(const struct chop_job *j)
{
    float m = 0.0f;
    for (int i = 0; i < j->n; i++)
        if (j->level[i] > m)
            m = j->level[i];
    return m * ON_FLOOR;
}

int chop_onto_hits(int32_t *pos, int n, float step, const struct chop_job *j)
{
    float floor = floor_of(j);
    int32_t half = (int32_t)(step * 0.5f);
    int m = 0;
    for (int i = 0; i < n; i++)
    {
        int32_t p = pos[i], best = -1, bd = half + 1;
        if (p <= 0)
        { /* the pickup slice stays at the file start */
            pos[m++] = 0;
            continue;
        }
        float top = floor;
        for (int k = 0; k < j->n; k++)
        {
            int32_t d = j->at[k] - p;
            if ((d < 0 ? -d : d) <= half && j->level[k] > top)
                top = j->level[k];
        }
        for (int k = 0; k < j->n; k++)
        {
            int32_t d = j->at[k] - p;
            if (d < 0)
                d = -d;
            if (d < bd && j->level[k] > floor && j->level[k] >= top * ON_NEAR)
            {
                bd = d;
                best = j->at[k];
            }
        }
        if (best >= 0)
            pos[m++] = best;
    }
    int lo = 0;
    for (int i = 1; i < m; i++)
        if (pos[i] < pos[lo])
            lo = i;
    if (m < CHOP_MAX && (!m || pos[lo] > PICKUP_MIN))
        pos[m++] = 0;
    return m;
}

int chop_find(int32_t *out, int want, const struct chop_job *j, uint32_t seed)
{
    if (j->state != CHOP_DONE || j->n <= 0 || want <= 0)
        return 0;
    float floor = floor_of(j);
    int32_t span = j->len / want;
    int n = 0;
    for (int s = 0; s < want; s++)
    {
        int32_t lo = s * span, hi = s == want - 1 ? j->len : lo + span;
        int best = -1;
        float bs = 0.0f;
        for (int k = 0; k < j->n; k++)
        {
            if (j->at[k] < lo || j->at[k] >= hi || j->level[k] <= floor)
                continue;
            float sc = (float)(rnd(&seed) >> 8) * (0.8f / 16777216.0f) + 0.6f;
            sc *= sqrt_(j->level[k]) * (1.0f - 1.0f / j->score[k]) + 1e-9f; /* loud x sharp */
            if (sc > bs)
            {
                bs = sc;
                best = k;
            }
        }
        if (best >= 0)
            out[n++] = j->at[best];
    }
    return n;
}

int chop_random(int32_t *out, int want, const struct chop_job *j, uint32_t seed)
{
    if (j->state != CHOP_DONE || j->n <= 0 || want <= 0)
        return 0;
    float floor = floor_of(j);
    int usable = 0;
    for (int k = 0; k < j->n; k++)
        usable += j->level[k] > floor;
    if (want > usable)
        want = usable;
    int n = 0;
    for (int k = 0; k < j->n && n < want; k++)
    { /* selection sampling: each usable hit with p = left / remaining */
        if (j->level[k] <= floor)
            continue;
        if ((int)(rnd(&seed) % (uint32_t)usable) < want - n)
            out[n++] = j->at[k];
        usable--;
    }
    return n;
}
