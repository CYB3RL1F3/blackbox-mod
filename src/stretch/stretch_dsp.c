/*
 * Clip time-stretch models, the DSP (stretch.h). Flash bank 2; also built for the Mac (host/render_stretch.py).
 *
 * All work inside one stock slice (stretch.h): a REFERENCE head walks the slice's source at ref_rate (it reaches
 * the next slice's first frame exactly when the grid does) and the audio is read at the pad's pitch near it.
 *
 * SMOOTH  WSOLA: 1024-frame grains, a new one every 512 output frames, sin^2 crossfades (they sum to one). Each new
 *         grain is taken within +-256 frames of the reference, where it best matches what the old grain is about to
 *         play (normalised cross-correlation on (L + R) / 2: coarse every 8 lags, then every lag +-7 around the best,
 *         every 4th frame of a 512-frame window).
 * CYCLIC  The S-series "cyclic" colour: 2400-frame (50 ms) grains taken AT the reference, no matching, 96-frame linear
 *         joins. The repeats / skips are the sound.
 * KEYFRAME After "Keyframe Time Stretching via Extrema Sampling" (M. Nielsen, DAFx26, CC-BY-4.0). Adapted from
 *         research/stretch/keyframe.c, a clean-room version written from the paper only. Live changes: keyframes are
 *         analysed as the slice plays into a 512-entry ring per channel instead of for the whole file; the
 *         timing decisions (leash, splice length, alignment) are taken on L's keyframes, not on a third (L + R) / 2
 *         set (a third of the analysis, measured: test_stretch.py); the onset lock is left out (each stock slice
 *         already starts on time). Kept: zero-tangent Hermite reconstruction,
 *         the K = 64 keyframe leash, splice length from the span of K keyframes, the polarity / spacing alignment.
 *
 * TEXTURE (2.12) Grains taken at the reference like Cyclic's, but always two at a time, half a grain apart, each moved by a random part
 *         of Scatter: a cloud at long sizes, a buzz at short ones. Beside str_render (str_tx), which stays as it was.
 *
 * Calls out of bank 2: only src->fetch (stock's sample fetch, passed in).
 */
#include <stdint.h>
#include "stretch/stretch.h"
#ifndef STR_HOST
#include "filters/filter.h"
#include "pads/padshape.h"
#include "chop/slicedir.h"
#endif

#ifndef STR_HOST
#pragma GCC optimize("O2", "no-tree-loop-distribute-patterns")
#endif

#define CHUNK 240                /* output frames per inner pass: CHUNK x rate + 4 must fit half the scratch */
#define RATE_MAX 8.0f
#define HALF (STR_SCRATCH / 2)

/* ---------------------------------------------------------------- grain engine (Smooth, Cyclic) */

#define SM_N 1024
#define SM_F 512
#define SM_D STR_SM_REACH
#ifndef SM_DEC
#define SM_DEC 16                /* search: every 16th frame of the window in the coarse passes */
#endif
#ifndef SM_STEP
#define SM_STEP 8                /* coarse lag step (16 misses the match: host/lsd.py, 10-24) */
#endif
#ifndef SM_DEC2
#define SM_DEC2 2                /* the last pass's frames */
#endif
#define CY_N 2496
#define CY_F 96

/* the incoming grain's gain; the outgoing one gets 1 - this, so any shape sums to one. Smooth: smoothstep (~sin^2). */
static float fade_in(int model, int a, int F)
{
    float x = (float)a / (float)F;
    return model == STR_CYCLIC ? x : x * x * (3.0f - 2.0f * x);
}

/*
 * Read n frames from head h at rate into dl / dr with gains g0 + k x dg added (add = 1) or stored, and move h on.
 * 4-point Hermite between source frames; a plain copy when the head sits on a frame at rate 1.
 */
/*
 * head_read's bulk case, a head at rate 1 with gain 1 stored (every frame of a grain outside its join), off a frame
 * (h->f > 0): the very same float operations as the general loop gives each frame, so the very same samples. At rate 1
 * the general loop's p += 1 is exact except where p enters a new power of two, so j steps by one and t stays put between
 * those points; there p, j and t are worked out as the loop does. Each frame reuses the previous frame's x1 - x2 as its
 * x0 - x1 and loads one new source frame per channel instead of four; the gain (1, exact) is left out.
 */
#define HERM(X0, X1, X2, X3, D01, T, OUT, D12)                                                               \
    do {                                                                                                     \
        float d30_ = X3 - X0, d20_ = X2 - X0;                                                                \
        D12 = X1 - X2;                                                                                       \
        float c3_ = __builtin_fmaf(D12, 1.5f, d30_ * 0.5f);                                                  \
        float v_ = __builtin_fmaf(d20_, 0.5f, D01) - c3_;                                                    \
        v_ = __builtin_fmaf(T, c3_, v_) * T;                                                                 \
        OUT = __builtin_fmaf(__builtin_fmaf(d20_, 0.5f, v_), T, X1);                                         \
    } while (0)

static void head_read_r1(const struct str_src *src, struct str_grain *h, int n, float *dl, float *dr, float *scratch)
{
    const float *sl = scratch, *sr = scratch + HALF;
    int stereo = src->stereo;
    int need = (int)((float)n * 1.0f + h->f) + 4;
    src->fetch(src, (float *)sl, stereo ? (float *)sr : 0, need, h->i - 1);
    float p = h->f;
    int j = (int)p, k = 0;
    float t = p - (float)j;
    for (;;) {
        int b = 1;                                        /* frames at j, j + 1, ... before the next power of two */
        while (b <= j)
            b <<= 1;
        int m = b - j < n - k ? b - j : n - k;
        const float *x = sl + j, *y = sr + j;
        float l0 = x[0], l1 = x[1], l2 = x[2], ld = l0 - l1, l3, a, d;
        if (stereo) {
            float r0 = y[0], r1 = y[1], r2 = y[2], rd = r0 - r1, r3, c, e;
            for (int i = 0; i < m; i++) {
                l3 = x[i + 3];
                r3 = y[i + 3];
                HERM(l0, l1, l2, l3, ld, t, a, d);
                HERM(r0, r1, r2, r3, rd, t, c, e);
                dl[k + i] = a;
                if (dr) dr[k + i] = c;
                l0 = l1; l1 = l2; l2 = l3; ld = d;
                r0 = r1; r1 = r2; r2 = r3; rd = e;
            }
        } else {
            for (int i = 0; i < m; i++) {
                l3 = x[i + 3];
                HERM(l0, l1, l2, l3, ld, t, a, d);
                dl[k + i] = a;
                if (dr) dr[k + i] = a;
                l0 = l1; l1 = l2; l2 = l3; ld = d;
            }
        }
        k += m;
        j += m - 1;                                       /* the last frame's j: p is j + t, exactly */
        p = (float)j + t;
        p = p + 1.0f;                                     /* the general loop's p += rate */
        j = (int)p;
        t = p - (float)j;
        if (k >= n)
            break;
    }
    h->i += j;
    h->f = t;
}

static void head_read(const struct str_src *src, struct str_grain *h, float rate, int n, float *dl, float *dr,
                      float g0, float dg, int add, float *scratch)
{
    float *sl = scratch, *sr = scratch + HALF;
    if (n <= 0)
        return;
    int unit = rate == 1.0f && !add && g0 == 1.0f && dg == 0.0f;   /* gain 1 stored: x * 1 is x */
    if (unit && h->f != 0.0f) {
        head_read_r1(src, h, n, dl, dr, scratch);
        return;
    }
    if (unit && (dr || !src->stereo)) {                   /* on a frame: the fetch straight into the output */
        src->fetch(src, dl, src->stereo ? dr : 0, n, h->i);
        if (dr && !src->stereo)
            for (int k = 0; k < n; k++)
                dr[k] = dl[k];
        h->i += n;
        return;
    }
    if (rate == 1.0f && h->f == 0.0f) {
        src->fetch(src, sl, src->stereo ? sr : 0, n, h->i);
        for (int k = 0; k < n; k++) {
            float g = g0 + dg * (float)k;
            float a = sl[k] * g, b = (src->stereo ? sr[k] : sl[k]) * g;
            if (add) { dl[k] += a; if (dr) dr[k] += b; }
            else     { dl[k] = a;  if (dr) dr[k] = b; }
        }
        h->i += n;
        return;
    }
    int need = (int)((float)n * rate + h->f) + 4;
    src->fetch(src, sl, src->stereo ? sr : 0, need, h->i - 1);
    float p = h->f;                                      /* sl[1] is frame h->i */
    for (int k = 0; k < n; k++) {
        int j = (int)p;
        float t = p - (float)j, g = g0 + dg * (float)k;
        const float *x = sl + j;
        float c1 = 0.5f * (x[2] - x[0]), c3 = 1.5f * (x[1] - x[2]) + 0.5f * (x[3] - x[0]);
        float c2 = x[0] - x[1] + c1 - c3;
        float a = ((c3 * t + c2) * t + c1) * t + x[1];
        float b = a;
        if (src->stereo) {
            x = sr + j;
            c1 = 0.5f * (x[2] - x[0]); c3 = 1.5f * (x[1] - x[2]) + 0.5f * (x[3] - x[0]);
            c2 = x[0] - x[1] + c1 - c3;
            b = ((c3 * t + c2) * t + c1) * t + x[1];
        }
        if (add) { dl[k] += a * g; if (dr) dr[k] += b * g; }
        else     { dl[k] = a * g;  if (dr) dr[k] = b * g; }
        p += rate;
    }
    int adv = (int)p;
    h->i += adv;
    h->f = p - (float)adv;
}

/* (L + R) / 2 of n frames from pos into m and, with s, (L - R) / 2 into s (stereo only). R stays in the fetch area's
   second half until the next fetch. */
static void fetch_ms(const struct str_src *src, float *m, float *s, int n, int32_t pos, float *scratch)
{
    float *sr = scratch + HALF;
    src->fetch(src, m, src->stereo ? sr : 0, n, pos);
    if (!src->stereo)
        return;
    if (s)
        for (int k = 0; k < n; k++) {
            float l = m[k], r = sr[k];
            m[k] = 0.5f * (l + r);
            s[k] = 0.5f * (l - r);
        }
    else
        for (int k = 0; k < n; k++)
            m[k] = 0.5f * (m[k] + sr[k]);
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

/* normalised correlation of the side windows xs and (ym - yr) (= (L - R) / 2) over n points of stride 2, clamped
   to 0..1 (an anti-phase join counts as none) */
static float side_match(const float *xs, const float *ym, const float *yr, int n)
{
    float xy = 0.0f, xx = 1e-9f, yy = 1e-9f;
    for (int k = 0; k < 2 * n; k += 2) {
        float v = ym[k] - yr[k];
        xy += xs[k] * v;
        xx += xs[k] * xs[k];
        yy += v * v;
    }
    float c = xy / sqrt_(xx * yy);
    return c < 0.0f ? 0.0f : c > 1.0f ? 1.0f : c;
}

/* x . y and y . y over n points of stride S (n a multiple of 4): unrolled, the stride a constant */
#define DOT(NAME, S)                                                                                                   \
    static void NAME(const float *x, const float *y, int n, float *xy, float *ee)                                     \
    {                                                                                                                  \
        float a0 = 0.0f, a1 = 0.0f, e0 = 1e-9f, e1 = 0.0f;                                                            \
        for (int k = 0; k < n * (S); k += 4 * (S)) {                                                                   \
            float v0 = y[k], v1 = y[k + (S)], v2 = y[k + 2 * (S)], v3 = y[k + 3 * (S)];                                \
            a0 += x[k] * v0 + x[k + 2 * (S)] * v2;                                                                     \
            a1 += x[k + (S)] * v1 + x[k + 3 * (S)] * v3;                                                               \
            e0 += v0 * v0 + v2 * v2;                                                                                   \
            e1 += v1 * v1 + v3 * v3;                                                                                   \
        }                                                                                                              \
        *xy = a0 + a1;                                                                                                 \
        *ee = e0 + e1;                                                                                                 \
    }
DOT(dot_coarse, SM_DEC)
DOT(dot_fine, SM_DEC2)

/*
 * The best grain start within +-SM_D of target, matched against the natural continuation at nat: normalised
 * cross-correlation on (L + R) / 2. Lags every SM_STEP frames on every SM_DEC-th frame of the window, then every 4
 * around the best, then every 1 on every SM_DEC2-th frame. Settings from a sweep against the Signalsmith renders
 * (host/lsd.py, 10-24): a coarse lag step of 16 misses the match; 1-in-16 frames in the coarse passes costs nothing.
 * SM_D 640 (was 256): a 41-55 Hz cycle is longer than +-256, so past ~-5 BPM the joins landed off phase (tester
 * clicks, 10-25). Searching +-256 first and widening only on a poor match does NOT fix it: a near, slightly off-phase
 * match still scores > 0.95 and still clicks (host, 10-26).
 */
static int32_t wsola_search(struct str_seg *g, const struct str_src *src, int32_t nat, int32_t target, float *scratch)
{
    enum { W = SM_F, SPAN = 2 * SM_D + W };
    _Static_assert(SPAN <= HALF, "y's R channel stays in the fetch area's second half");
    float *x = scratch + 2 * HALF, *y = x + W;           /* behind the fetch area (STR_SCRATCH_ALL) */
    float *xs = scratch, *yr = scratch + HALF;           /* x's side; y's R (left there by the fetch) */
    fetch_ms(src, x, xs, W, nat, scratch);
    fetch_ms(src, y, 0, SPAN, target - SM_D, scratch);
    float best = -1e30f;
    int bl = SM_D;
    for (int l = 0; l <= 2 * SM_D; l += SM_STEP) {      /* coarse */
        float xy, ee;
        dot_coarse(x, y + l, W / SM_DEC, &xy, &ee);
        float c = xy * (xy < 0.0f ? -xy : xy) / ee;
        if (c > best) { best = c; bl = l; }
    }
    static const int8_t steps[2] = {4, 1}, reach[2] = {SM_STEP - 4, 3};
    for (int pass = 0; pass < 2; pass++) {
        int st = steps[pass], lo = bl - reach[pass], hi = bl + reach[pass];
        if (lo < 0) lo = 0;
        if (hi > 2 * SM_D) hi = 2 * SM_D;
        if (pass == 1) best = -1e30f;                    /* finer points: a new scale for the scores */
        for (int l = lo; l <= hi; l += st) {
            float xy, ee;
            if (pass == 0) dot_coarse(x, y + l, W / SM_DEC, &xy, &ee);
            else           dot_fine(x, y + l, W / SM_DEC2, &xy, &ee);
            float c = xy * (xy < 0.0f ? -xy : xy) / ee;
            if (c > best) { best = c; bl = l; }
        }
    }
    g->cs = src->stereo ? side_match(xs, y + bl, yr + bl, W / 2) : 1.0f;
    return target - SM_D + bl;
}

/* Smooth's side gain for a join whose side matched c: incoming a, outgoing 1 - a, scaled so the power holds (c 1 =
   1). Side only: lifting the mid the same way overshot drum peaks by up to 1.4 dB for 0.1 dB (host, 10-26). */
static float join_gain(float a, float c)
{
    float b = 1.0f - a;
    return 1.0f / sqrt_(a * a + b * b + 2.0f * a * b * c);
}

static void grain_render(struct str_seg *g, int model, const struct str_src *src, float rate, float ref_rate,
                         float *ol, float *orr, int n, float *scratch)
{
    const int N = model == STR_CYCLIC ? CY_N : SM_N, F = model == STR_CYCLIC ? CY_F : SM_F, hop = N - F;
    if (g->fresh) {
        g->cur.i = g->start;                             /* the first grain fades against itself: plain */
        g->cur.f = 0.0f;
        g->old = g->cur;
        /* Smooth: every synced clip starts its slices on the same frame, so without this all their searches land in
           the same engine block (tester peaks 10-25); about half the slices (by where they start in their file) run
           half a hop ahead. The first grain is plain, so nothing is heard. */
        g->age = model == STR_SMOOTH && (((uint32_t)g->start >> 6) & 1) ? hop / 2 : 0;
        g->cs = 1.0f;
        g->fresh = 0;
    }
    int o = 0;
    while (o < n) {
        if (g->age >= hop) {                             /* next grain */
            float r = (float)g->start + (float)g->t * ref_rate;
            int32_t target = (int32_t)r;
            if (model == STR_CYCLIC)
                target -= (int32_t)((float)(F / 2) * rate);   /* centre the join on the grain's nominal start */
            g->old = g->cur;
            if (model == STR_SMOOTH)
                target = wsola_search(g, src, g->cur.i, target, scratch);
            g->cur.i = target;
            g->cur.f = model == STR_SMOOTH ? g->cur.f : r - (float)(int32_t)r;   /* Smooth: keep the matched phase */
            g->age = 0;
        }
        int c = n - o;
        if (c > CHUNK) c = CHUNK;
        if (c > hop - g->age) c = hop - g->age;
        float *dl = ol + o, *dr = orr ? orr + o : 0;
        if (g->age < F) {
            int cf = F - g->age < c ? F - g->age : c;
            float a0 = fade_in(model, g->age, F), a1 = fade_in(model, g->age + cf, F);
            float dg = (a1 - a0) / (float)cf;
            /* a linear segment of the fade per chunk: Smooth's sin^2 over <= 240 of 512 frames, < 0.5 % off */
            head_read(src, &g->cur, rate, cf, dl, dr, a0, dg, 0, scratch);
            head_read(src, &g->old, rate, cf, dl, dr, 1.0f - a0, -dg, 1, scratch);
            if (model == STR_SMOOTH && dr && g->cs < 0.9f) {   /* above 0.9 the lift is < 0.2 dB: skip */
                /* the search aligns the mid; the side's unmatched part adds as power, not amplitude (tester: "the
                   stereo field becomes more constricted", 10-25): lift the side by its own match */
                float s0 = join_gain(a0, g->cs), ds = (join_gain(a1, g->cs) - s0) / (float)cf;
                for (int k = 0; k < cf; k++) {
                    float m = 0.5f * (dl[k] + dr[k]), s = 0.5f * (dl[k] - dr[k]) * (s0 + ds * (float)k);
                    dl[k] = m + s;
                    dr[k] = m - s;
                }
            }
            if (cf < c)
                head_read(src, &g->cur, rate, c - cf, dl + cf, dr ? dr + cf : 0, 1.0f, 0.0f, 0, scratch);
        } else {
            head_read(src, &g->cur, rate, c, dl, dr, 1.0f, 0.0f, 0, scratch);
        }
        g->age += c;
        g->t += (uint32_t)c;
        o += c;
    }
}

/* ---------------------------------------------------------------- Texture (2.12)
 * Grains read at the pad's pitch from the reference, not lined up: each starts where the reference is, moved by a random
 * part of Scatter, and overlaps the next by half. Two sound at any time, and for the price of one: both heads keep the same
 * fraction of a frame, so the two are mixed as they come from the source, under their fades, and one 4-point Hermite reads the
 * mix (at rate 1 none: whole frames). Two heads on the same frames (Speed x1, Scatter 0) are one plain read.
 * Level: the fades sum to one where the two grains are alike and hold the power where they are not. How alike they are is
 * measured on the frames as they are mixed (every TX_DEC-th), from the start of each grain on, so it is known by the middle of
 * the fade, where it counts.
 * A slice's first grain is plain and on time (its attack is the slice's).
 */
#define TX_RUN 128               /* output frames an inner pass: x RATE_MAX + 4 fit TX_BUF */
#define TX_BUF 1088
#define TX_DEC 8
#define TX_LOW (-0.25f)          /* two grains that cancel are not lifted further than this asks */
_Static_assert(4 * TX_BUF <= STR_SCRATCH_ALL, "Texture's four source buffers");

/* a and b (and c and d) n frames each, mixed into a (and c): gains ga, gb, moving by da, db a frame. Four frames a turn:
   eight instructions a stereo frame */
static void tx_mix(float *a, const float *b, float *c, const float *d, int n, float ga, float da, float gb, float db)
{
#ifndef STR_HOST
    if (c && n >= 4) {
        register float a0 __asm__("s16") = ga, a1 __asm__("s17") = ga + da, a2 __asm__("s18") = ga + 2.0f * da, a3 __asm__("s19") = ga + 3.0f * da;
        register float b0 __asm__("s20") = gb, b1 __asm__("s21") = gb + db, b2 __asm__("s22") = gb + 2.0f * db, b3 __asm__("s23") = gb + 3.0f * db;
        int m = n >> 2;
        const float ka = 4.0f * da, kb = 4.0f * db;
        __asm__ volatile("1:\n\t"
            "vldmia %[b]!, {s4-s7}\n\t"
            "vldmia %[d]!, {s12-s15}\n\t"
            "vldmia %[a], {s0-s3}\n\t"
            "vmul.f32 s4, s4, s20\n\t vmul.f32 s5, s5, s21\n\t vmul.f32 s6, s6, s22\n\t vmul.f32 s7, s7, s23\n\t"
            "vldmia %[c], {s8-s11}\n\t"
            "vmul.f32 s12, s12, s20\n\t vmul.f32 s13, s13, s21\n\t vmul.f32 s14, s14, s22\n\t vmul.f32 s15, s15, s23\n\t"
            "vfma.f32 s4, s0, s16\n\t vfma.f32 s5, s1, s17\n\t vfma.f32 s6, s2, s18\n\t vfma.f32 s7, s3, s19\n\t"
            "subs %[m], %[m], #1\n\t"
            "vfma.f32 s12, s8, s16\n\t vfma.f32 s13, s9, s17\n\t vfma.f32 s14, s10, s18\n\t vfma.f32 s15, s11, s19\n\t"
            "vstmia %[a]!, {s4-s7}\n\t"
            "vadd.f32 s16, s16, %[ka]\n\t vadd.f32 s17, s17, %[ka]\n\t vadd.f32 s18, s18, %[ka]\n\t vadd.f32 s19, s19, %[ka]\n\t"
            "vstmia %[c]!, {s12-s15}\n\t"
            "vadd.f32 s20, s20, %[kb]\n\t vadd.f32 s21, s21, %[kb]\n\t vadd.f32 s22, s22, %[kb]\n\t vadd.f32 s23, s23, %[kb]\n\t"
            "bne 1b"
            : [a] "+r"(a), [b] "+r"(b), [c] "+r"(c), [d] "+r"(d), [m] "+r"(m),
              "+t"(a0), "+t"(a1), "+t"(a2), "+t"(a3), "+t"(b0), "+t"(b1), "+t"(b2), "+t"(b3)
            : [ka] "t"(ka), [kb] "t"(kb)
            : "s0", "s1", "s2", "s3", "s4", "s5", "s6", "s7", "s8", "s9", "s10", "s11", "s12", "s13", "s14", "s15", "cc", "memory");
        ga = a0;
        gb = b0;
        n &= 3;
    }
#endif
    for (int k = 0; k < n; k++) {
        a[k] = a[k] * ga + b[k] * gb;
        if (c) c[k] = c[k] * ga + d[k] * gb;
        ga += da;
        gb += db;
    }
}

/* n frames at rate from fraction f of s[1] (and z[1]): the same 4-point Hermite as head_read, as four weights that both
   channels share (a stereo frame: 19 float operations for 26). -> where it stopped */
#define TX_W                                                                                                                \
    int j = (int)p;                                                                                                         \
    float t = p - (float)j, t2 = t * t, u = 0.5f * t2, h = 0.5f * t, w3 = u * t - u, w0 = u - h - w3, w1 = 1.0f - t2 + 3.0f * w3, \
          w2 = u + h - 3.0f * w3
static float tx_read(const float *s, float *__restrict o, int n, float p, float rate)
{
    do {
        TX_W;
        const float *x = s + j;
        *o++ = x[0] * w0 + x[1] * w1 + x[2] * w2 + x[3] * w3;
        p += rate;
    } while (--n);
    return p;
}
static float tx_read2(const float *s, const float *z, float *__restrict o, float *__restrict q, int n, float p, float rate)
{
    do {
        TX_W;
        const float *x = s + j, *y = z + j;
        *o++ = x[0] * w0 + x[1] * w1 + x[2] * w2 + x[3] * w3;
        *q++ = y[0] * w0 + y[1] * w1 + y[2] * w2 + y[3] * w3;
        p += rate;
    } while (--n);
    return p;
}

#ifdef STR_HOST
static int tx_ask(struct str_seg *g) { (void)g; return 0; }
#else
static int tx_ask(struct str_seg *g);       /* clipspd.inc */
#endif
static void tx_render(struct str_seg *g, const struct str_src *src, float rate, float ref_rate, float *ol, float *orr, int n,
                      float *scratch)
{
    float *al = scratch, *ar = scratch + TX_BUF, *bl = scratch + 2 * TX_BUF, *br = scratch + 3 * TX_BUF;
    const int st = src->stereo;
    if (g->fresh) {
        const int first = g->fresh == 1;
        if (first) {
            g->cur.i = g->old.i = g->start;
            g->cur.f = 0.0f;
            g->age = 0;
            TX(g)->ga = 1.0f;
            TX(g)->gb = 0.0f;
            TX(g)->xy = TX(g)->xx = TX(g)->yy = 0.0f;
            if (!TX(g)->rng) TX(g)->rng = 0x2545f491u;
        }
        /* with a source, the first grain asks once more a read on: what starts with the note (its envelope, LFOs, a step) is there
           then. It sounds alone: no joint moves */
        g->fresh = tx_ask(g) && first ? 2 : 0;
        TX(g)->hop = (int32_t)TX(g)->ms * 24;
    }
    for (int o = 0; o < n;) {
        if (g->age >= TX(g)->hop) {                       /* the next grain */
            uint32_t x = TX(g)->rng;
            x ^= x << 13; x ^= x >> 17; x ^= x << 5;
            TX(g)->rng = x;
            tx_ask(g);
            TX(g)->hop = (int32_t)TX(g)->ms * 24;
            float r = (float)(int32_t)x * (1.0f / 2147483648.0f) * (float)TX(g)->scat * 0.048f * (float)TX(g)->ms;
            int32_t to = g->start + (int32_t)((float)g->t * ref_rate + r), hi = src->len - (int32_t)((float)(2 * TX(g)->hop) * rate) - 4;
            if (to > hi) to = hi;
            if (to < src->lo) to = src->lo;
            g->old.i = g->cur.i;
            g->cur.i = to;
            g->age = 0;
            TX(g)->gb = TX(g)->ga;
            TX(g)->ga = 0.0f;
            TX(g)->xy = TX(g)->xx = TX(g)->yy = 0.0f;
        }
        int c = n - o;
        if (c > TX_RUN) c = TX_RUN;
        if (c > TX(g)->hop - g->age) c = TX(g)->hop - g->age;
        const int two = g->old.i != g->cur.i;
        float *dl = ol + o, *dr = orr ? orr + o : 0, step = rate, f = g->cur.f;
        if (rate == 1.0f && f != 0.0f)                   /* on to whole frames, within this run (under a frame in 128) */
            step = 1.0f + (1.0f - f) / (float)c;
        const int whole = rate == 1.0f && f == 0.0f, need = whole ? c : (int)((float)c * step + f) + 4, at = whole ? 0 : 1;
        float *xl = whole ? dl : al, *xr = !st ? 0 : whole && dr ? dr : ar;
        src->fetch(src, xl, xr, need, g->cur.i - at);
        g->age += c;
        if (two) {
            src->fetch(src, bl, st ? br : 0, need, g->old.i - at);
            float xy = TX(g)->xy, xx = TX(g)->xx, yy = TX(g)->yy;
            const int dec = need > 160 ? 2 * TX_DEC : TX_DEC;
            for (int k = 0; k < need; k += dec) {
                xy += xl[k] * bl[k]; xx += xl[k] * xl[k]; yy += bl[k] * bl[k];
            }
            if (st)
                for (int k = dec / 2; k < need; k += dec) {
                    xy += xr[k] * br[k]; xx += xr[k] * xr[k]; yy += br[k] * br[k];
                }
            TX(g)->xy = xy; TX(g)->xx = xx; TX(g)->yy = yy;
            float a = fade_in(STR_TEXTURE, g->age, TX(g)->hop), b = 1.0f - a, w = xx * yy, r = w > 1e-20f ? xy / sqrt_(w) : 1.0f;
            r = r > 1.0f ? 1.0f : r < TX_LOW ? TX_LOW : r;
            r = 1.0f / sqrt_(a * a + b * b + 2.0f * a * b * r);
            a *= r;
            b *= r;
            const float inv = 1.0f / (whole ? (float)c : (float)c * step), ga = TX(g)->ga, gb = TX(g)->gb;
            const float da = (a - ga) * inv, db = (b - gb) * inv;
            tx_mix(xl, bl, xr, br, need, ga - (float)at * da, da, gb - (float)at * db, db);
            TX(g)->ga = a;
            TX(g)->gb = b;
        } else {
            TX(g)->ga = 1.0f;
            TX(g)->gb = 0.0f;
        }
        int adv = c;
        if (!whole) {
            float p = st && dr ? tx_read2(xl, xr, dl, dr, c, f, step) : tx_read(xl, dl, c, f, step);
            adv = (int)p;
            g->cur.f = step == rate ? p - (float)adv : 0.0f;
            if (step != rate) adv = c + 1;
        }
        if (dr && !st)
            for (int k = 0; k < c; k++) dr[k] = dl[k];
        g->cur.i += adv;
        g->old.i += adv;
        g->t += (uint32_t)c;
        o += c;
    }
}

/* a segment on Texture (str_render's part) */
int32_t str_tx(struct str_seg *g, const struct str_src *src, int32_t start, float span, float rate, float ref_rate, float *out_l, float *out_r,
               int n, float *scratch)
{
    if (rate > RATE_MAX) rate = RATE_MAX;
    if (ref_rate > RATE_MAX) ref_rate = RATE_MAX;
    if (g->magic != STR_MAGIC || g->start != start || g->model != STR_TEXTURE) {
        g->magic = STR_MAGIC;
        g->start = start;
        g->span = span;
        g->model = STR_TEXTURE;
        g->stereo = (uint8_t)src->stereo;
        g->t = 0;
        g->splicing = 0;
        g->fresh = 1;
    }
    tx_render(g, src, rate, ref_rate, out_l, out_r, n, scratch);
    return g->cur.i;
}

/* ---------------------------------------------------------------- keyframe engine */

#define KF_K 64
#define KF_EPS 0.001f
#define KF_GAP 512
#define KF_LMIN 128.0f
#define KF_LMAX 4800.0f
#define KF_DMAX 9600.0f
#define KF_RADIUS 8
#define KF_MAXSHIFT 480.0f
#define KF_LOOK 1200             /* frames analysed ahead of the furthest head when there is time */
#define KF_CHECK 16              /* frames between leash checks */
#define KF_BUDGET 3              /* analysis frames per output frame when catching up */
#define MASK (STR_KF_RING - 1)
#define FX_INV (1.0f / 256.0f)
#define SL 0
#define SR 1
#define ST SL                    /* the set the timing decisions read */

static void copy_words(void *dst, const void *src, unsigned bytes)
{
    uint32_t *d = dst;
    const uint32_t *q = src;
    for (unsigned i = 0; i < bytes / 4; i++)
        d[i] = q[i];
}

static int sgnf(float v) { return (v > 0.0f) - (v < 0.0f); }
static float fabsf_(float v) { return v < 0.0f ? -v : v; }

/* The extremum's value: Catmull-Rom between p0 and p1 at t. The paper's cubic B-spline APPROXIMATES (it shrinks
   sample-rate peaks: -1.5..-2.2 dB above 4 kHz on drum loops, tester 10-25); this passes through the samples. */
static float bspline(float pm1, float p0, float p1, float p2, float t)
{
    float c1 = 0.5f * (p1 - pm1), c3 = 1.5f * (p0 - p1) + 0.5f * (p2 - pm1), c2 = pm1 - p0 + c1 - c3;
    return ((c3 * t + c2) * t + c1) * t + p0;
}

static uint32_t *kcount(struct str_seg *g, int s) { return s == SL ? &g->kf.m_l : &g->kf.m_r; }

static void kf_put(struct str_seg *g, int s, uint32_t p, float v)
{
    uint32_t *m = kcount(g, s);
    g->set[s].pos[*m & MASK] = p;
    g->set[s].val[*m & MASK] = v;
    (*m)++;
    g->kf.last[s] = p;
    g->kf.vprev[s] = v;
}

/* Algorithm 1 for frames n in [n0, n1) of set s. x[k] = source frame base + k; needs x[n - 2 .. n + 1]. */
static void kf_analyse(struct str_seg *g, int s, const float *x, int32_t base, int32_t n0, int32_t n1, int32_t len)
{
    float vprev = g->kf.vprev[s], dprev = g->kf.dprev[s];
    int sprev = g->kf.sprev[s];
    int32_t last_n = g->kf.last_n[s];
    const float *q = x + (n0 - base);
    for (int32_t n = n0; n < n1; n++, q++) {
        float x1 = q[-1], x3 = q[1];
        float d = 0.5f * (x3 - x1);
        int sn = (d > 0.0f) - (d < 0.0f);
        if (sn == 0 || sn == sprev || sprev == 0) {      /* the common case: no turn of the slope */
            if (sn != 0)
                sprev = sn;
            dprev = d;
            if (n - last_n >= KF_GAP && n < len - 1) {   /* gap keyframe */
                uint32_t p = (uint32_t)n << 8;
                if (p > g->kf.last[s]) {
                    vprev = q[0];                       /* the sample itself (was B-spline smoothed) */
                    kf_put(g, s, p, vprev);
                    last_n = n;
                }
            }
            continue;
        }
        float x0 = q[-2], x2 = q[0];
        int saved = 0;
        if (fabsf_(x2 - vprev) > KF_EPS) {
            float den = fabsf_(dprev) + fabsf_(d);
            float al = den > 0.0f ? fabsf_(dprev) / den : 0.0f;
            uint32_t p = ((uint32_t)(n - 1) << 8) + (uint32_t)(al * 256.0f + 0.5f);
            if (p <= g->kf.last[s])
                p = g->kf.last[s] + 1;
            vprev = bspline(x0, x1, x2, x3, al);
            kf_put(g, s, p, vprev);
            last_n = n;
            saved = 1;
        }
        sprev = sn;
        dprev = d;
        if (!saved && n - last_n >= KF_GAP && n < len - 1) {
            uint32_t p = (uint32_t)n << 8;
            if (p > g->kf.last[s]) {
                vprev = x2;
                kf_put(g, s, p, vprev);
                last_n = n;
            }
        }
    }
    g->kf.vprev[s] = vprev;
    g->kf.dprev[s] = dprev;
    g->kf.sprev[s] = sprev;
    g->kf.last_n[s] = last_n;
}

/* Analyse frames [an, an + cnt): fetch n - 2 .. n + 1 around them, all sets. */
static void kf_piece(struct str_seg *g, const struct str_src *src, int32_t cnt, float *scratch)
{
    int32_t n0 = g->kf.an, n1 = n0 + cnt;
    if (n1 > src->len) n1 = src->len;
    if (n1 <= n0) return;
    int got = n1 - n0 + 3;                               /* frames n0 - 2 .. n1 */
    float *l = scratch, *r = scratch + HALF;
    src->fetch(src, l, src->stereo ? r : 0, got, n0 - 2);
    int32_t base = n0 - 2;
    kf_analyse(g, SL, l, base, n0, n1, src->len);
    if (src->stereo)
        kf_analyse(g, SR, r, base, n0, n1, src->len);
    g->kf.an = n1;
    if (g->kf.an >= src->len && src->len > 1) {          /* the final anchor */
        float v[1], rr[1];
        uint32_t p = (uint32_t)(src->len - 1) << 8;
        src->fetch(src, v, src->stereo ? rr : 0, 1, src->len - 1);
        for (int s = 0; s < (src->stereo ? 2 : 1); s++)
            if (p > g->kf.last[s])
                kf_put(g, s, p, s == SL ? v[0] : rr[0]);
    }
}

#define KF_PIECE 64

/* Keyframes set s may still need: from the oldest reader in it (less the alignment's reach) */
static uint32_t kf_oldest(struct str_seg *g, const struct str_src *src, int s)
{
    struct str_kfph *a = &g->kf.ph[0], *b = &g->kf.ph[1];
    uint32_t m;
    (void)src;
    if (s == SL) m = a->l.m < b->l.m ? a->l.m : b->l.m;
    else m = a->r.m < b->r.m ? a->r.m : b->r.m;
    if (s == ST && g->kf.ref.m < m) m = g->kf.ref.m;
    return m > KF_RADIUS + 2 ? m - (KF_RADIUS + 2) : 0;
}

/* Room for one more piece in every set's ring? (a piece writes at most KF_PIECE keyframes a set) */
static int kf_room(struct str_seg *g, const struct str_src *src)
{
    for (int s = 0; s < (src->stereo ? 2 : 1); s++)
        if (*kcount(g, s) - kf_oldest(g, src, s) + KF_PIECE + 1 > STR_KF_RING)
            return 0;
    return 1;
}

/*
 * MUST: every set has a keyframe past frame `need` (so a reader reaching need still has its window's far end).
 * Then, as budget allows and the rings have room, on towards `want`. Returns 1 when it stopped for lack of room.
 */
static int kf_analyse_to(struct str_seg *g, const struct str_src *src, int32_t need, int32_t want, int32_t budget,
                         float *scratch)
{
    uint32_t q = need < 0 ? 0 : (uint32_t)need << 8;
    int sets = src->stereo ? 2 : 1;
    for (;;) {
        /* a keyframe comes every KF_GAP frames at least, so past need + 2 of those there is one in every set; but the
           positions (frame << 8) wrap at frame 2^24 (5 min 49 s): none is past q again, and the block read on to the
           file's end */
        int ok = g->kf.an >= src->len || g->kf.an > need + 2 * KF_GAP;
        if (!ok) {
            ok = 1;
            for (int s = 0; s < sets; s++)
                if (g->kf.last[s] <= q) ok = 0;
        }
        if (ok) break;
        kf_piece(g, src, KF_PIECE, scratch);
    }
    while (budget > 0 && g->kf.an < want && g->kf.an < src->len) {
        if (!kf_room(g, src))
            return 1;
        kf_piece(g, src, KF_PIECE, scratch);
        budget -= KF_PIECE;
    }
    return 0;
}

static void rd_load(struct str_seg *g, int s, struct str_kfrd *r)
{
    uint32_t M = *kcount(g, s);
    const struct str_kfset *k = &g->set[s];
    if (r->m + 1 >= M) {                                 /* past the last keyframe: hold */
        r->m = M - 1;
        r->len = 1e30f; r->inv = 0.0f; r->v0 = k->val[r->m & MASK]; r->dv = 0.0f;
        return;
    }
    uint32_t d = k->pos[(r->m + 1) & MASK] - k->pos[r->m & MASK];
    r->len = (float)d * FX_INV;
    r->inv = 256.0f / (float)d;
    r->v0 = k->val[r->m & MASK];
    r->dv = k->val[(r->m + 1) & MASK] - r->v0;
}

/* the largest m with pos[m] <= q, among the keyframes still in the ring */
static uint32_t kf_find(struct str_seg *g, int s, uint32_t q)
{
    uint32_t M = *kcount(g, s), lo = M > STR_KF_RING ? M - STR_KF_RING : 0, hi = M - 1;
    const uint32_t *pos = g->set[s].pos;
    while (lo < hi) {
        uint32_t mid = (lo + hi + 1) >> 1;
        if (pos[mid & MASK] <= q) lo = mid; else hi = mid - 1;
    }
    return lo;
}

static uint32_t fx_of(int32_t i, float f) { return i < 0 ? 0 : ((uint32_t)i << 8) + (uint32_t)(f * 256.0f); }

static void rd_seek(struct str_seg *g, int s, struct str_kfrd *r, int32_t i, float f)
{
    r->m = kf_find(g, s, fx_of(i, f));
    rd_load(g, s, r);
    uint32_t p = g->set[s].pos[r->m & MASK];
    r->u = (float)(i - (int32_t)(p >> 8)) + (f - (float)(p & 255u) * FX_INV);
    if (r->u < 0.0f) r->u = 0.0f;
}

static inline float rd_val(const struct str_kfrd *r)
{
    float t = r->u * r->inv;
    return r->v0 + r->dv * (t * t * (3.0f - 2.0f * t));
}

static inline __attribute__((always_inline)) float kf_val(float u, float inv, float v0, float dv)
{
    float t = u * inv;
    return v0 + dv * (t * t * (3.0f - 2.0f * t));
}

static inline __attribute__((always_inline)) void rd_adv(struct str_seg *g, int s, struct str_kfrd *r, float step)
{
    r->u += step;
    while (r->u >= r->len) { r->u -= r->len; r->m++; rd_load(g, s, r); }
}

static void ph_seek(struct str_seg *g, const struct str_src *src, struct str_kfph *p, int32_t i, float f)
{
    if (i < 0) { i = 0; f = 0.0f; }
    p->i = i; p->f = f;
    rd_seek(g, SL, &p->l, i, f);
    if (src->stereo) rd_seek(g, SR, &p->r, i, f);
}

static inline __attribute__((always_inline)) void ph_adv(struct str_seg *g, const struct str_src *src,
                                                          struct str_kfph *p, float step)
{
    p->f += step;
    int a = (int)p->f;
    p->i += a; p->f -= (float)a;
    rd_adv(g, SL, &p->l, step);
    if (src->stereo) rd_adv(g, SR, &p->r, step);
}

static float span_len(struct str_seg *g, int s, uint32_t m)
{
    uint32_t M = *kcount(g, s), e = m + KF_K;
    if (e > M - 1) e = M - 1;
    if (m > M - 1) m = M - 1;
    float L = (float)(g->set[s].pos[e & MASK] - g->set[s].pos[m & MASK]) * FX_INV;
    return L < KF_LMIN ? KF_LMIN : L > KF_LMAX ? KF_LMAX : L;
}

static void align_target(struct str_seg *g, int s, const struct str_kfrd *pm, int32_t *ti, float *tf)
{
    const uint32_t *pos = g->set[s].pos;
    const float *v = g->set[s].val;
    uint32_t M = *kcount(g, s), lo = M > STR_KF_RING ? M - STR_KF_RING + 1 : 1;
    int64_t jp = pm->m;
    if (M < 5 || jp < (int64_t)lo || jp + 2 >= (int64_t)M) return;
#define V(j) v[(uint32_t)(j) & MASK]
#define P(j) pos[(uint32_t)(j) & MASK]
    float tp = pm->u * pm->inv;
    int pol = V(jp + 1) > V(jp);
    float amp = 0.25f * (fabsf_(V(jp - 1)) + fabsf_(V(jp)) + fabsf_(V(jp + 1)) + fabsf_(V(jp + 2))) + 1e-6f;
    uint32_t tq = fx_of(*ti, *tf);
    int64_t jx = kf_find(g, s, tq);
    float best = 1e30f, boff = 0.0f;
    int found = 0;
    for (int64_t j = jx - KF_RADIUS; j <= jx + KF_RADIUS; j++) {
        if (j < (int64_t)lo || j + 2 >= (int64_t)M) continue;
        if ((V(j + 1) > V(j)) != pol) continue;
        float lenj = (float)(P(j + 1) - P(j)) * FX_INV;
        float off = (float)(int32_t)(P(j) - tq) * FX_INV + tp * lenj;
        if (fabsf_(off) > KF_MAXSHIFT) continue;
        float e = 0.0f;
        for (int q = -1; q <= 2; q++) e += fabsf_(V(j + q) - V(jp + q));
        for (int q = -1; q <= 1; q++) {
            float a = (float)(P(j + q + 1) - P(j + q)), b = (float)(P(jp + q + 1) - P(jp + q));
            e += amp * fabsf_(a - b) / (a + b);
        }
        e += 0.25f * amp * fabsf_(off) / KF_MAXSHIFT;
        if (e < best) { best = e; boff = off; found = 1; }
    }
#undef V
#undef P
    if (found) {
        float t = *tf + boff;
        int32_t fl = (int32_t)t - (t < 0.0f && (float)(int32_t)t != t);
        *ti += fl; *tf = t - (float)fl;
    }
}

static void kf_render(struct str_seg *g, const struct str_src *src, float rate, float ref_rate, float *ol, float *orr,
                      int n, float *scratch)
{
    const int sm = ST;
    float maxr = rate > ref_rate ? rate : ref_rate;
    if (g->fresh) {
        float x[4], xr[4];
        int sets = src->stereo ? 2 : 1;
        src->fetch(src, x, src->stereo ? xr : 0, 3, g->start - 1);
        for (int s = 0; s < sets; s++) {
            const float *v = s == SL ? x : xr;
            float a = v[0], b = v[1], c = v[2];
            *kcount(g, s) = 0;
            g->kf.last[s] = 0;
            kf_put(g, s, (uint32_t)g->start << 8, b);     /* the anchor */
            g->kf.last_n[s] = g->start;
            g->kf.dprev[s] = 0.5f * (c - a);
            g->kf.sprev[s] = sgnf(g->kf.dprev[s]);
        }
        g->kf.an = g->start + 1;
        kf_analyse_to(g, src, g->start + (int32_t)((float)n * maxr) + 4, 0, 0, scratch);
        g->kf.cur = 0;
        ph_seek(g, src, &g->kf.ph[0], g->start, 0.0f);
        copy_words(&g->kf.ph[1], &g->kf.ph[0], sizeof g->kf.ph[0]);   /* no memcpy in bank 2 */
        g->kf.ref_i = g->start;
        g->kf.ref_f = 0.0f;
        rd_seek(g, sm, &g->kf.ref, g->start, 0.0f);
        g->splicing = 0;
        g->fresh = 0;
    }
    struct str_kfph *play = &g->kf.ph[g->kf.cur], *temp = &g->kf.ph[g->kf.cur ^ 1];
    /* keep the analysis ahead of every head: the must-have part, then catch up towards KF_LOOK within a budget */
    int32_t head = play->i > g->kf.ref_i ? play->i : g->kf.ref_i;
    if (g->splicing && temp->i > head) head = temp->i;
    /* the reference never passes the slice's end by more than the hand-over (256 frames x ref_rate): no further */
    int32_t want = head + KF_LOOK, reach = g->start + (int32_t)(g->span + 256.0f * ref_rate) + KF_GAP;
    if (want > reach) want = reach;
    int full = kf_analyse_to(g, src, head + (int32_t)((float)n * maxr) + 4, want, KF_BUDGET * n, scratch);
    int ahead = full || g->kf.an >= src->len || g->kf.an >= want || g->kf.an >= head + KF_LOOK / 2;  /* enough to plan a splice */

    int o = 0;
    while (o < n) {
        /* the reference head, brought up to this frame (it only matters to the leash check) */
        float r = ref_rate * (float)(g->t + (uint32_t)o);
        int32_t ri = g->start + (int32_t)r;
        float rf = r - (float)(int32_t)r;
        rd_adv(g, sm, &g->kf.ref, (float)(ri - g->kf.ref_i) + (rf - g->kf.ref_f));
        g->kf.ref_i = ri;
        g->kf.ref_f = rf;
        int run = n - o < KF_CHECK ? n - o : KF_CHECK;
        if (!g->splicing && ahead) {                     /* the leash, every KF_CHECK frames */
            float dist = (float)(play->i - ri) + (play->f - rf);
            int64_t d = (int64_t)play->l.m - (int64_t)g->kf.ref.m;
            if (d < 0) d = -d;
            if (d > KF_K || fabsf_(dist) > KF_DMAX) {
                int32_t ti = ri;
                float tf = rf;
                align_target(g, sm, &play->l, &ti, &tf);
                ph_seek(g, src, temp, ti, tf);
                float L = span_len(g, sm, temp->l.m);
                g->kf.w = 0.0f;
                g->kf.winc = 1.0f / L;
                g->splicing = 1;
            }
        }
        float *dl = ol + o, *dr = orr ? orr + o : 0;
        if (g->splicing) {
            float w = g->kf.w, winc = g->kf.winc;
            int k = 0;
            for (; k < run && w < 1.0f; k++) {
                float pl = rd_val(&play->l), pr = src->stereo ? rd_val(&play->r) : pl;
                float tl = rd_val(&temp->l), tr = src->stereo ? rd_val(&temp->r) : tl;
                dl[k] = pl + (tl - pl) * w;
                if (dr) dr[k] = pr + (tr - pr) * w;
                w += winc;
                ph_adv(g, src, temp, rate);
                ph_adv(g, src, play, rate);
            }
            g->kf.w = w;
            if (w >= 1.0f) {                             /* lines 19-21: the temporary head takes over */
                g->kf.cur ^= 1;
                play = &g->kf.ph[g->kf.cur];
                temp = &g->kf.ph[g->kf.cur ^ 1];
                g->splicing = 0;
            }
            run = k;
        } else {
            /* the same operations as rd_val / ph_adv frame by frame, the playhead held in registers between
               keyframe windows (stores to dl / dr could alias it for the compiler: it reloaded it every frame) */
            struct str_kfrd *L = &play->l, *R = &play->r;
            int32_t pi = play->i;
            float pf = play->f;
            float lu = L->u, ll = L->len, li = L->inv, l0 = L->v0, ld = L->dv;
            if (src->stereo) {
                float ru = R->u, rl = R->len, rv = R->inv, r0 = R->v0, rd = R->dv;
                for (int k = 0; k < run; k++) {
                    float a = kf_val(lu, li, l0, ld), b = kf_val(ru, rv, r0, rd);
                    dl[k] = a;
                    if (dr) dr[k] = b;
                    pf += rate;
                    int q = (int)pf;
                    pi += q; pf -= (float)q;
                    lu += rate;
                    if (lu >= ll) {
                        L->u = lu;
                        do { L->u -= L->len; L->m++; rd_load(g, SL, L); } while (L->u >= L->len);
                        lu = L->u; ll = L->len; li = L->inv; l0 = L->v0; ld = L->dv;
                    }
                    ru += rate;
                    if (ru >= rl) {
                        R->u = ru;
                        do { R->u -= R->len; R->m++; rd_load(g, SR, R); } while (R->u >= R->len);
                        ru = R->u; rl = R->len; rv = R->inv; r0 = R->v0; rd = R->dv;
                    }
                }
                R->u = ru;
            } else {
                for (int k = 0; k < run; k++) {
                    float a = kf_val(lu, li, l0, ld);
                    dl[k] = a;
                    if (dr) dr[k] = a;
                    pf += rate;
                    int q = (int)pf;
                    pi += q; pf -= (float)q;
                    lu += rate;
                    if (lu >= ll) {
                        L->u = lu;
                        do { L->u -= L->len; L->m++; rd_load(g, SL, L); } while (L->u >= L->len);
                        lu = L->u; ll = L->len; li = L->inv; l0 = L->v0; ld = L->dv;
                    }
                }
            }
            L->u = lu;
            play->i = pi;
            play->f = pf;
        }
        o += run;
    }
    g->t += (uint32_t)n;
}

/* ---------------------------------------------------------------- */

int32_t str_render(struct str_seg *g, int model, const struct str_src *src, int32_t start, float span, float rate,
                   float ref_rate, float *out_l, float *out_r, int n, float *scratch)
{
    if (rate > RATE_MAX) rate = RATE_MAX;
    if (ref_rate > RATE_MAX) ref_rate = RATE_MAX;
    if (g->magic != STR_MAGIC || g->start != start || g->model != (uint8_t)model) {
        g->magic = STR_MAGIC;
        g->start = start;
        g->span = span;
        g->model = (uint8_t)model;
        g->stereo = (uint8_t)src->stereo;
        g->t = 0;
        g->splicing = 0;
        g->fresh = 1;
    }
    if (model == STR_KEYFRAME) {
        kf_render(g, src, rate, ref_rate, out_l, out_r, n, scratch);
        return g->kf.ph[g->kf.cur].i;
    }
    grain_render(g, model, src, rate, ref_rate, out_l, out_r, n, scratch);
    return g->cur.i;
}

#ifndef STR_HOST
/* ---------------------------------------------------------------- firmware: the clip reader's side (stretch.c) */

#define FN(addr) ((addr) | 1u)
typedef int (*src_int_fn)(void *src);
typedef void (*fetch_fn)(void *src, float *dst, int n, int32_t pos, int zero);
typedef void (*fetch2_fn)(void *src, float *left, float *right, int n, int32_t pos);
typedef float *(*buf_mono_fn)(void *buf);
typedef int (*buf_chans_fn)(void *buf, float **left, float **right);
#define fw_src_len    ((src_int_fn)FN(0x080636f0))
#define fw_src_stereo ((src_int_fn)FN(0x08063790))
#define fw_fetch      ((fetch_fn)FN(0x08063634))
#define fw_fetch2     ((fetch2_fn)FN(0x08063608))
#define fw_buf_mono   ((buf_mono_fn)FN(0x0804d934))
#define fw_buf_pair   ((buf_chans_fn)FN(0x0804da0c))

/* class B pad (NOTES, TIME STRETCH; research stretch_re.md) */
#define PAD_SOURCE   0x24
#define PAD_SEG      0x30         /* + i x 0x70, i = 0..3 */
#define PAD_SYNC_ON  0x1f5        /* u8 */
#define PAD_SPS      0x1fc        /* f32: source frames per slice */
#define PAD_SLOT     0x204        /* f32: a slice's length on the grid, 48 kHz frames */
#define PAD_DIVS     0x210        /* s32: slices (> 1 = stretching) */
#define PAD_STEP     0x220        /* s32: Sync step in ticks; 0xf0000 = "Slice" (markers) */
#define PAD_SLICER   0x254        /* u8 */
#define PAD_SEL_S    0x238        /* clipsel.c: the selection's start / end (stock: 0 / the file length) */
#define PAD_SEL_E    0x23c
#define SEG_ACTIVE   0x00
#define SEG_POS      0x08         /* s64 */
#define SEG_END      0x10         /* s64, 0 = none (the last slice has one: stock plays it at its own speed) */
#define SEG_SLICE    0x34
#define SEG_FOLD     0x3e         /* u8, 0 at every spawn (the word store that clears stretch.h SEG_MARK clears it too;
                                     stock never reads or writes it): 1 = str_clip read this note with a folded record */

#define DWT_CYCCNT (*(volatile uint32_t *)0xe0001004u)   /* cpu.c turns it on at boot, every build */

static void fw_src_fetch(const struct str_src *s, float *l, float *r, int n, int32_t pos)
{
    uint32_t t0 = DWT_CYCCNT;
    int lead = pos < s->lo ? s->lo - pos : 0;
    if (lead > n) lead = n;
    int32_t end = pos + n, tail = end > s->len ? end - (pos > s->len ? pos : s->len) : 0;
    if (tail > n - lead) tail = n - lead;
    int mid = n - lead - tail;
    for (int k = 0; k < lead; k++) { l[k] = 0.0f; if (r) r[k] = 0.0f; }
    for (int k = n - tail; k < n; k++) { l[k] = 0.0f; if (r) r[k] = 0.0f; }
    if (mid > 0) {
        if (r) fw_fetch2(s->obj, l + lead, r + lead, mid, pos + lead);
        else   fw_fetch(s->obj, l + lead, mid, pos + lead, 0);
    }
    if (s->prof) {
        s->prof[0] += DWT_CYCCNT - t0;
        s->prof[1] += (uint32_t)n;
    }
}

/* A folded marker slice (stretch.c mk_spawn) that falls back to stock past its source end: silence, as stock's own
   tail was, never the next slice's audio. Bookkeeping as stock's reader. */
static int str_quiet(void *out, void *obj, float rate, int n, int *used, float *frac, void **result)
{
    float *l, *r = 0;
    if (fw_src_stereo(obj)) fw_buf_pair(out, &l, &r);
    else l = fw_buf_mono(out);
    for (int k = 0; k < n; k++) { l[k] = 0.0f; if (r) r[k] = 0.0f; }
    float p = *frac + (float)n * rate;
    int u = (int)p;
    *used = u;
    *frac = p - (float)u;
    *result = out;
    return 1;
}


/* ---------------------------------------------------------------- a Slicer slice's Direction (2.6)
 * Per slice, in the pad's own store (8 words of 2 bits a slice, P_DIRW: chopmode_b2.c writes them): Forward (stock's
 * read, untouched), Reversed, Glitch, Random (one of the three, equal odds, rolled at every trigger by its own
 * generator: stock's rand() is never called, so probability conditions roll as before).
 * LATCHED AT THE TRIGGER: a spawn's first read (stretch.h SEG_MARK) on the slice's first frame with no fraction (what
 * every spawn of a slice leaves: a step, a ratchet hit, a Note Repeat hit, a Slice Seq pick, a loop restart; see
 * dir_latch). A pad with no Direction latched reads stock's way after two byte tests. An edit applies from the slice's next
 * trigger and never touches one that is playing. Stock still moves the position forwards and ends the segment where it
 * always did, so the slice lasts as long as before (slice end, Sync slot, Gate, PlayThru).
 * REVERSED: frame v of the slice reads S + E - 1 - v (S its start, E the next slice's start or the file's end); past
 * the slice (PlayThru, a kernel's look-ahead) it goes on backwards into the slices before. The same kernel as stock's
 * reader (or the pad's machine reader, or the Stretch model) over that mirrored source.
 * GLITCH: frame v >= S reads S + (v - S) mod L, L = a 1/32 note at the engine clock's tempo times the pad's rate at the
 * trigger (3,000 frames at 120 BPM, rate 1), at least 192 frames, at most the slice; each loop point gets a linear
 * fade of min(48, L / 4) frames, the first pass keeps the slice's own attack. The Stretch models are bypassed.
 */
typedef void (*k4_fn)(float rate, const float *src, int n_src, int *used, float *frac, float *dst, int n);
typedef void (*hint_fn)(void *src, int32_t pos);
typedef int (*setting_fn)(const void *store, int param);
#define fw_kernel4  ((k4_fn)FN(0x080603ec))       /* stock's clip kernel (FUN_080662e4 runs it) */
#define fw_hint     ((hint_fn)FN(0x0806375c))     /* stock's streamer hint: queue the blocks from pos on */
#define fw_setting  ((setting_fn)FN(0x08093e9c))  /* (store, id): 0 when absent */
#define PAD_SLICES  0x24c        /* int32_t *: the slice starts (FUN_08065550 @0x0806557a) */
#define PAD_NSLICES 0x250        /* their count */
#define APP_PADS    (0x24020088u + 0x1840u)      /* app pad stores: + row * 0xf0 + col * 0x30 (stretch.c) */
#define DIR_HALF    (STR_SCRATCH_ALL / 2)
#define GL_FADE     48

/* buf[0 .. n - 1] reversed in place: the result of stock's FUN_0805fa24 (its Sample reader's Reverse), a pure move of
   the 32-bit words, so bit for bit the same; two words from each end a step (word-aligned LDRD / STRD), four steps a
   pass, then single swaps for the middle. About 1.3 instructions a word where stock's loop takes 3.5. */
static void rev_words(float *buf, int n)
{
    uint32_t *f = (uint32_t *)buf, *k = f + n;
    for (int c = n >> 3; c > 0; c--) {               /* each pass: words f[0..3] <-> k[-4..-1], k - f >= 8 */
        uint32_t a, b, x, y;
        __asm__ volatile("ldrd %[a], %[b], [%[f]]\n\t"
                         "ldrd %[x], %[y], [%[k], #-8]\n\t"
                         "strd %[y], %[x], [%[f]], #8\n\t"
                         "strd %[b], %[a], [%[k], #-8]!\n\t"
                         "ldrd %[a], %[b], [%[f]]\n\t"
                         "ldrd %[x], %[y], [%[k], #-8]\n\t"
                         "strd %[y], %[x], [%[f]], #8\n\t"
                         "strd %[b], %[a], [%[k], #-8]!"
                         : [a] "=&r"(a), [b] "=&r"(b), [x] "=&r"(x), [y] "=&r"(y), [f] "+r"(f), [k] "+r"(k)
                         :
                         : "memory");
    }
    while (k - f >= 2) {                             /* the middle: fewer than 8 words left */
        uint32_t a = *f;
        *f++ = *--k;
        *k = a;
    }
}

/* Reversed: n virtual frames from pos. The virtual source is the file mirrored in the slice (frame v = file frame
   ms + me - 1 - v), read only inside the virtual window lo .. len - 1 and the file's frames 0 .. me - 1. */
static void fetch_rev(const struct str_src *s, float *l, float *r, int n, int32_t pos)
{
    int32_t m = s->ms + s->me - 1, lo = m + 1 - s->len, hi = m + 1 - s->lo;
    struct str_src p = *s;
    p.lo = lo > 0 ? lo : 0;
    p.len = hi < s->me ? hi : s->me;
    int32_t p0 = m - (pos + n - 1);
    fw_src_fetch(&p, l, r, n, p0);
    rev_words(l, n);
    if (r) rev_words(r, n);
    fw_hint(s->obj, p0 > 0x6000 ? p0 - 0x6000 : 0);   /* the blocks behind: stock's own Reverse asks the same */
}

/* Glitch: n virtual frames from pos (ds: the slice start, L and the fade; s: the file, read inside 0 .. len - 1) */
static void fetch_glitch(const struct str_src *s, const struct str_dir *ds, float *l, float *r, int n, int32_t pos)
{
    int F = ds->fade;
    float inv = F ? 1.0f / (float)F : 0.0f;
    int k = 0;
    while (k < n) {
        int32_t v = pos + k, ph, run, ofs = -1;
        if (v < ds->s) {
            ph = v;
            run = ds->s - v;
        } else {
            ofs = (v - ds->s) % ds->l;
            ph = ds->s + ofs;
            run = ds->l - ofs;
        }
        if (run > n - k) run = n - k;
        fw_src_fetch(s, l + k, r ? r + k : 0, run, ph);
        if (ofs >= 0 && F) {
            /* the run is one pass of the loop, loop frames o = ofs .. ofs + run - 1 (ofs + run <= L). Gains only inside
               the two windows (F <= L / 4 keeps them apart): the fade in, o < F, on every pass after the first
               (v - S >= L: the first pass keeps the slice's attack), and the fade out, L - o < F */
            int32_t L = ds->l, i = 0, e = F - ofs < run ? F - ofs : run;
            float *pl = l + k, *pr = r ? r + k : 0;
            if (v - ds->s >= L)
                for (; i < e; i++) {
                    float g = (float)(ofs + i) * inv;
                    pl[i] *= g;
                    if (pr) pr[i] *= g;
                }
            i = L - F + 1 - ofs;
            for (i = i > 0 ? i : 0; i < run; i++) {
                float g = (float)(L - ofs - i) * inv;
                pl[i] *= g;
                if (pr) pr[i] *= g;
            }
        }
        k += run;
    }
}

/* Reverse, live: n frames of v from pos. Frame v is the file's ws + (ms - v - ws) mod (we - ws): backwards, and past the clip's
   first frame on from its last one. That joint is smoothed: the difference between the two frames that meet there is added and
   let down over SLIP_D frames (nothing on a perfect loop), but not before frame q0 (a note that starts there has nothing to
   join). me: the file's length. A Slicer's window is no end of anything: past the file it is silent, as Reversed is */
#define SLIP_D 128
#define SLIP_F 256               /* a turn: a fade of so many frames (5.3 ms), as long as stock's between two slices */
#define SLIP_ALL 0x20000000      /* a Slicer's window: - this .. this */
#define DIR_SLIP 4               /* (struct str_dir dir, in one the code below builds itself; DIR_FWD there: the file as it is) */
static void fetch_slip(const struct str_src *s, float *l, float *r, int n, int32_t pos)
{
    const int32_t L = s->we - s->ws;                 /* (2 or more: slip_read) */
    const int D = L < 2 * SLIP_D ? L / 2 : SLIP_D;
    struct str_src p = *s;
    p.lo = 0;
    p.len = s->me;
    for (int k = 0; k < n;) {
        const int32_t v = pos + k;
        int32_t o = (s->ms - v - s->ws) % L;
        if (o < 0) o += L;
        const int run = o + 1 < n - k ? o + 1 : n - k, j = L - 1 - o;      /* j: frames since the joint */
        float *a = l + k, *b = r ? r + k : 0;
        fw_src_fetch(&p, a, b, run, s->ws + o - run + 1);
        rev_words(a, run);
        if (b) rev_words(b, run);
        if (j < D && v >= s->q0) {
            float x[2] = {0.0f, 0.0f}, y[2] = {0.0f, 0.0f};
            fw_src_fetch(&p, &x[0], r ? &x[1] : 0, 1, s->ws);
            fw_src_fetch(&p, &y[0], r ? &y[1] : 0, 1, s->we - 1);
            const float inv = 1.0f / (float)D, dl = (x[0] - y[0]) * inv, dr = (x[1] - y[1]) * inv;
            const int e = D - j < run ? D - j : run;
            for (int i = 0; i < e; i++) {
                const float g = (float)(D - j - i);
                a[i] += dl * g;
                if (b) b[i] += dr * g;
            }
        }
        k += run;
    }
}

static uint32_t dir_roll(struct str_bank *b)
{
    uint32_t x = b->rng;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    b->rng = x;
    return (x >> 8) % 3u;                            /* Forward, Reversed, Glitch: equal odds */
}

/* id - DIR_WK0 -> word k + 1 (0: not a Direction word) */
#define DIR_WK0 0x110
_Static_assert(P_DIRW0 >= DIR_WK0 && P_DIRW0 < DIR_WK0 + 0x80 && P_DIRW1 >= DIR_WK0 && P_DIRW1 < DIR_WK0 + 0x80 &&
               P_DIRW2 >= DIR_WK0 && P_DIRW2 < DIR_WK0 + 0x80 && P_DIRW3 >= DIR_WK0 && P_DIRW3 < DIR_WK0 + 0x80 &&
               P_DIRW4 >= DIR_WK0 && P_DIRW4 < DIR_WK0 + 0x80 && P_DIRW5 >= DIR_WK0 && P_DIRW5 < DIR_WK0 + 0x80 &&
               P_DIRW6 >= DIR_WK0 && P_DIRW6 < DIR_WK0 + 0x80 && P_DIRW7 >= DIR_WK0 && P_DIRW7 < DIR_WK0 + 0x80,
               "the Direction words fit dir_wk");
static const uint8_t dir_wk[0x80] = {
    [P_DIRW0 - DIR_WK0] = 1, [P_DIRW1 - DIR_WK0] = 2, [P_DIRW2 - DIR_WK0] = 3, [P_DIRW3 - DIR_WK0] = 4,
    [P_DIRW4 - DIR_WK0] = 5, [P_DIRW5 - DIR_WK0] = 6, [P_DIRW6 - DIR_WK0] = 7, [P_DIRW7 - DIR_WK0] = 8,
};

/* The pad's word k (0 = none). Only stock's defaults add to a pad's store (every stock store_add is in the defaults
   FUN_08093f20 / FUN_08094xxx, after the re-default's reset) and a Direction word is added after them (chopmode_b2.c
   chop_dir_set, eqx.c's load) - the pad filter's and delay's settings go in front of them (padfx.c pf_ensure) - so a
   store's words are the run of Direction words at its end: read back from the end while the entries are words (a store
   with none stops at its last entry, one test). Raw copies keep the order. */
static inline __attribute__((always_inline)) uint32_t dir_word(const uint8_t *store, int k)
{
    const uint16_t *en = *(const uint16_t *const *)(store + 4), *e = en + 4u * *(const uint16_t *)(store + 10);
    while (e != en) {
        unsigned t = (unsigned)*(e -= 4) - DIR_WK0, w;
        if (t >= 0x80u || !(w = dir_wk[t]))
            return 0;
        if ((int)w == k + 1)
            return *(const uint32_t *)(e + 2);
    }
    return 0;
}

/* a latch is read only while its pad's dhot bit is set, and a trigger that sets the bit writes all of it first */
static void dir_init(struct str_bank *b)
{
    for (int q = 0; q < 16; q += 4)
        *(uint32_t *)&b->dhot[q] = 0;
    uint32_t x = DWT_CYCCNT ^ 0x2545f491u;
    b->rng = x ? x : 0x2545f491u;
    b->dmagic = DIR_MAGIC;
}

/*
 * The segment's Direction: 0 = Forward (stock's read), else its latch. Latched at a note's FIRST read, and only there:
 * every spawn (FUN_08065290, all three spawn sites: voice start 0x08065a9a, re-pick 0x08066b9a, next slice / loop
 * restart 0x08066cf2; and FUN_08065550's inline spawn) clears seg + SEG_MARK, and the first read sets it. That read
 * is a trigger when it sits on the slice's start with no fraction (what every spawn of a slice leaves); off the start
 * (joined mid-way) the note plays Forward. Every later read of the note keeps its latch, whatever stock does to the
 * slice index (its re-sync FUN_08064e7c), the markers (an edit, a re-chop) or the position. (The fade-in counter
 * seg + 0x24 is no spawn sign: a voice start folds it to 0 at once, 0x08065436.)
 */
static inline __attribute__((always_inline)) const struct str_dir *dir_latch(struct str_bank *b, uint8_t *pad,
                                       uint8_t *seg, int q, int si, int32_t pos,
                                       float frac, float rate, void *obj)
{
    if (b->dmagic != DIR_MAGIC)
        dir_init(b);
    unsigned bit = 1u << si;
    struct str_dir *ds = &b->dl[q][si];
    if (seg[SEG_MARK])
        return b->dhot[q] & bit ? ds : 0;            /* the note's later reads: its latch */
    seg[SEG_MARK] = 1;
    int32_t slice = *(int32_t *)(seg + SEG_SLICE);
    const void *store = (const void *)(APP_PADS + (unsigned)(q >> 2) * 0xf0u + (unsigned)(q & 3) * 0x30u);
    int d = DIR_FWD;
    if ((uint32_t)slice < DIR_SLICES) {
        uint32_t w = dir_word(store, slice >> 4);
        if (w && (d = (int)(w >> ((slice & 15) * 2)) & 3) != DIR_FWD) {
            int32_t cnt = *(int32_t *)(pad + PAD_NSLICES);
            const int32_t *list = *(const int32_t *const *)(pad + PAD_SLICES);
            if (!list || slice >= cnt || pos != list[slice] || frac != 0.0f || !(rate > 0.0f) || !obj)
                d = DIR_FWD;                         /* not on the slice's start: joined mid-way, stock's read */
        }
    }
    if (d == DIR_RANDOM)
        d = (int)dir_roll(b);
    if (d == DIR_FWD) {
        ds->dir = DIR_FWD;
        ds->slice = -1;
        b->dhot[q] &= (uint8_t)~bit;
        return 0;
    }
    const int32_t *list = *(const int32_t *const *)(pad + PAD_SLICES);
    int32_t cnt = *(int32_t *)(pad + PAD_NSLICES);
    ds->dir = (uint8_t)d;
    ds->s = list[slice];
    ds->e = slice + 1 < cnt ? list[slice + 1] : fw_src_len(obj);
    ds->slice = slice;
    float t = b->tempo > 20.0f && b->tempo < 400.0f ? b->tempo : 120.0f;
    int32_t l = (int32_t)(360000.0f / t * rate);              /* a 32nd note at the tempo, in source frames */
    if (l < 4 * GL_FADE) l = 4 * GL_FADE;
    if (l > ds->e - ds->s) l = ds->e - ds->s;
    if (l < 1) l = 1;
    ds->l = l;
    ds->fade = (uint8_t)(l / 4 < GL_FADE ? l / 4 : GL_FADE);
    if (d == DIR_REV && ds->e > 0x4000 + 8)
        fw_hint(obj, ds->e - 0x4000 - 8);   /* the slice's end first: it starts there */
    b->dhot[q] |= (uint8_t)bit;
    return ds;
}

static void dir_fetch(const struct str_dir *ds, void *obj, int32_t len, int stereo, float *l, float *r, int n,
                      int32_t pos)
{
    struct str_src s = {obj, 0, len, stereo, fw_src_fetch, 0, ds->s, ds->e < len ? ds->e : len, 0, 0, 0};   /* a latch whose
                                                       file got shorter reads nothing past the file's end */
    if (ds->dir == DIR_SLIP) {                       /* a Clip's Reverse: s, e the clip, l the centre, slice q0 */
        s.ms = ds->l; s.ws = ds->s; s.we = ds->e; s.q0 = ds->slice;
        fetch_slip(&s, l, stereo ? r : 0, n, pos);
    } else if (ds->dir == DIR_FWD) fw_src_fetch(&s, l, stereo ? r : 0, n, pos);
    else if (ds->dir == DIR_REV) fetch_rev(&s, l, stereo ? r : 0, n, pos);
    else fetch_glitch(&s, ds, l, stereo ? r : 0, n, pos);
}

/* Stock's clip read over the slice's virtual source: FUN_080662e4 (the same kernel, the same used / frac), or, on a
   machine Fidelity, filter.c read_any's machine path (the same fetch three frames early, PARK in virtual frames). */
static inline struct str_bank *str_bank_b2(void);
#include "clips/clipspd.inc"

static int dir_read(struct str_bank *b, uint8_t *pad, void *obj, const struct str_dir *ds, float rate, int32_t pos,
                    int n, int *used, float *frac, void *out, void **result)
{
    int32_t len = fw_src_len(obj);
    if (len + 0xff < pos)
        return -1;                                   /* stock's own end (it returns 0) */
    int stereo = fw_src_stereo(obj);
    float *ol, *orr = 0, *sl = b->scratch, *sr = b->scratch + DIR_HALF;
    if (stereo) fw_buf_pair(out, &ol, &orr);
    else ol = fw_buf_mono(out);
    uint8_t *mem = master_block_b2();
    const struct machine *mc = mem ? filt_machine(pad, mem) : 0;
    if (mc) {
        int n_src = (int)((float)n * rate) + 8;
        if (n_src > DIR_HALF) n_src = DIR_HALF;
        int32_t start = pos - 3;
        dir_fetch(ds, obj, len, stereo, sl, sr, n_src, start);
        PARK->pad = pad;
        PARK->pos = start + 4;
        PARK->rate = rate;
        int idx = 4;
        if (!stereo) {
            filt_read(mc, mem, rate, sl, n_src, 4, &idx, frac, ol, n);
        } else {
            float f = *frac;
            filt_read(mc, mem, rate, sl, n_src, 4, &idx, &f, ol, n);
            filt_read(mc, mem, rate, sr, n_src, 4, &idx, frac, orr, n);
        }
        *used = idx - 4;
    } else if (rate == 1.0f && *frac == 0.0f) {
        dir_fetch(ds, obj, len, stereo, ol, orr, n, pos);
        *used = n;
    } else {
        int n_src = (int)((float)n * rate) + 8;
        if (n_src > DIR_HALF) n_src = DIR_HALF;
        dir_fetch(ds, obj, len, stereo, sl, sr, n_src, pos);
        if (stereo) {
            int u = *used;
            float f = *frac;
            fw_kernel4(rate, sl, n_src, &u, &f, ol, n);
            fw_kernel4(rate, sr, n_src, used, frac, orr, n);
        } else {
            fw_kernel4(rate, sl, n_src, used, frac, ol, n);
        }
    }
    *result = out;
    return 1;
}

/* a slot that falls back to stock: stock's read, or with a Direction, dir_read */
#define STOCK_OR_DIR (ds ? dir_read(b, pad, obj, ds, rate, pos, n, used, frac, out, result) : -1)

/*
 * One read of a clip segment through a model. Returns 1 = done (out, used, frac, result written as stock's reader
 * would), -1 = not ours: stock reads it. mem = this file's SDRAM area (stretch.h, struct str_bank).
 * Two kinds of slice: a Clip pad's grid slice (Sync on, n slices: sized from pad+0x1fc / 0x204), and a marker slice
 * (Slicer with Sync on, Clip on Sync = Slice: sized by stock at the spawn, recorded by stretch.c mk_spawn).
 */
/* spd: 0 = as ever; 1 = a Clip that follows clipspd.inc's plan (its slice, start, span and slot are m's; its source goes on past
   the slice, and turns back at the clip's own ends); 2 = Texture may be asked for. A constant: the copy with 0 is 2.11's */
static inline __attribute__((always_inline)) int str_clip_m(uint8_t *mem, uint8_t *pad, int model, float rate, int32_t pos, int n, int *used, float *frac,
                      void *out, void **result, struct slip_map *mp, const struct slip_map *from, const int spd)
{
    struct str_bank *b = (struct str_bank *)mem;
    if (!spd && (model >= STR_TEXTURE || !(rate > 0.0f) || n <= 0))
        return -1;                                   /* Stock comes here only for a note a model read folded */
    void *obj = *(void **)(pad + PAD_SOURCE);
    if (!obj)
        return -1;
    /* the segment stock is reading: frac is its seg + 0x1c (BL @0x08066622; SLICER_PLAYBACK_RE.md 2) */
    uint8_t *seg = (uint8_t *)frac - 0x1c;
    int32_t d = (int32_t)(seg - (pad + PAD_SEG));
    const struct str_mark *m = 0;
    const struct str_dir *ds = 0;
    if (d >= 0 && d < 4 * 0x70 && d % 0x70 == 0) {
        uint32_t id = *(const uint32_t *)(pad + 0x18);
        int q = ((id >> 8) & 3) * 4 + (id & 3);
        const struct str_mark *c = &b->mk[q][d / 0x70];
        if (c->kind != MK_NONE)
            m = c;
        if (pad[PAD_SLICER])
            ds = dir_latch(b, pad, seg, q, d / 0x70, pos, *frac, rate, obj);
        if (mp && mp->on)
            ds = 0;                                  /* Reverse on: the slice's own Direction waits */
    }
    if (ds && (ds->dir == DIR_GLITCH || !m))
        return dir_read(b, pad, obj, ds, rate, pos, n, used, frac, out, result);   /* Glitch bypasses the models */
    int32_t len = fw_src_len(obj), lo, hi, start;
    int slice;
    float span, ref;
    if (m) {
        if (*(int64_t *)(seg + SEG_END) != 0)
            return ds ? dir_read(b, pad, obj, ds, rate, pos, n, used, frac, out, result) : -1;
        slice = spd == 1 ? m->start : *(int32_t *)(seg + SEG_SLICE);     /* which run it is (Sync, Quant have stock count it again) */
        start = m->start;
        span = (float)m->span;
        ref = span / (float)m->slot;
        lo = 0;
        hi = len;
        if (m->kind == MK_CUT) {                         /* PlayThru off: nothing past the slice, as stock */
            lo = start;
            hi = start + m->span < len ? start + m->span : len;
        }
    } else {
        if (!pad[PAD_SYNC_ON] || pad[PAD_SLICER] || *(int32_t *)(pad + PAD_DIVS) <= 1 ||
            *(int32_t *)(pad + PAD_STEP) == 0xf0000)
            return -1;                                   /* not stretching, or a marker slice we did not record: stock */
        float sps = *(float *)(pad + PAD_SPS), slot = *(float *)(pad + PAD_SLOT);
        if (!(sps > 1.0f) || !(slot > 1.0f))
            return -1;
        /* Every pad sample streams from the card through 8192-frame cached blocks (stretch_re.md 8): a read that hits
           a block not yet loaded gets zeros and queues it, exactly as stock's own reads do. The models read forward
           near the slice's reference head (Smooth +-768 frames, Keyframe's analysis up to 2400 ahead; Keyframe's
           splices replay keyframes, not the source), and every read queues the block it ends in and the next two. */
        seg = 0;
        for (int i = 0; i < 4; i++) {
            uint8_t *s = pad + PAD_SEG + i * 0x70;
            if (s[SEG_ACTIVE] && *(int32_t *)(s + SEG_POS) == pos) { seg = s; break; }
        }
        if (!seg || *(int64_t *)(seg + SEG_END) != 0)
            return -1;
        slice = *(int32_t *)(seg + SEG_SLICE);
        /* the clip's selection (clipsel.c leaves it in 0x238 / 0x23c; stock's 0 / file length when there is none) */
        lo = *(int32_t *)(pad + PAD_SEL_S);
        hi = *(int32_t *)(pad + PAD_SEL_E);
        if (lo < 0 || hi > len || hi - lo < 2) { lo = 0; hi = len; }
        start = lo + (int32_t)((float)slice * sps + 0.5f);
        span = sps;
        ref = sps / slot;
    }
    int quiet = 0;                                   /* a fallback here plays silence, not the next slice */
    if (m && m->folded) {
        seg[SEG_FOLD] = 1;                           /* Stretch set to Stock mid-note: str_read_b2 sends it back here */
        quiet = pos >= m->start + m->span;
    }
    if (model == STR_STOCK)                          /* Stock: str_read_b2's own read (stock's, or the slice's
                                                        Direction), silence past the folded slice's source end */
        return quiet ? str_quiet(out, obj, rate, n, used, frac, result) : STOCK_OR_DIR;
    b->seq++;
    /* this segment's slot: the one that has it, else the stalest free one */
    const uint8_t *key = seg + (mp ? mp->tag : 0);   /* while a turn fades, the segment has two slots */
    int k = -1, oldest = -1;
    uint32_t age = 0;
    for (int i = 0; i < STR_SLOTS; i++) {
        struct str_own *o = &b->own[i];
        uint32_t a = o->seg ? b->seq - o->seq : 0xffffffffu;   /* never used = the stalest */
        if (o->seg == key && a < STR_STALE) { k = i; break; }
        if (a >= STR_STALE && a >= age) { age = a; oldest = i; }
    }
    struct str_own *o;
    if (k >= 0 && b->own[k].next == pos && b->own[k].slice == slice) {
        o = &b->own[k];
        model = o->model;                                /* 2.6 (owner, 25 Dec): another model picked mid-slice
                                                            applies from the next slice; this one plays on through
                                                            its own (it fell back to stock's reader: a jump) */
        if (o->stock) {
            o->next = pos + (int32_t)(*frac + (float)n * rate);
            o->seq = b->seq;
            return quiet ? str_quiet(out, obj, rate, n, used, frac, result) : STOCK_OR_DIR;
        }
    } else {
        if (k < 0) k = oldest;
        if (k < 0)
            return quiet ? str_quiet(out, obj, rate, n, used, frac, result) : STOCK_OR_DIR;   /* every slot busy: stock */
        o = &b->own[k];
        o->seg = key;
        o->slice = slice;
        o->model = (uint8_t)model;
        o->stock = (uint8_t)(pos - start > 2 || start - pos > 2);   /* joined mid-slice (model switched on): stock
                                                                       until the next slice */
        b->st[k].magic = 0;
        o->start = pos;
        if (from)                                    /* a turn: a new run of the model from the place it had reached */
            for (int i = 0; i < STR_SLOTS; i++) {
                const struct str_own *w = &b->own[i];
                if (w->seg != seg + from->tag || b->seq - w->seq >= STR_STALE || w->next != pos || w->slice != slice ||
                    w->stock)
                    continue;
                o->start = w->start + (int32_t)((float)b->st[i].t * ref);
                o->stock = 0;
                o->model = w->model;
                model = w->model;
                span -= (float)(o->start - start);
                if (span < 1.0f) span = 1.0f;
                mp->c = 2 * o->start - 1;
                break;
            }
        if (o->stock) {
            o->next = pos + (int32_t)(*frac + (float)n * rate);
            o->seq = b->seq;
            return quiet ? str_quiet(out, obj, rate, n, used, frac, result) : STOCK_OR_DIR;
        }
    }
    o->seq = b->seq;
    uint32_t t0 = DWT_CYCCNT;
    struct str_src src = { obj, lo, hi, fw_src_stereo(obj), ds ? fetch_rev : fw_src_fetch, b->prof, ds ? ds->s : 0,
                           ds ? (ds->e < len ? ds->e : len) : 0, 0, 0, 0 };    /* ds here: Reversed (Glitch went to
                                                                         dir_read); never past the file's end */
    if (mp && mp->on) {
        src.lo = -0x40000000;
        src.len = 0x40000000;
        src.fetch = fetch_slip;
        src.ms = mp->c; src.ws = mp->s; src.we = mp->e; src.q0 = mp->q0; src.me = len;
    }
    if (spd == 1 && !(mp && mp->on)) {
        src.ws = *(int32_t *)(pad + PAD_SEL_S); src.we = *(int32_t *)(pad + PAD_SEL_E); src.me = len;
        if (src.ws < 0 || src.we > len || src.we - src.ws < 2) { src.ws = 0; src.we = len; }
        src.lo = -0x40000000; src.len = 0x40000000; src.fetch = fetch_turn;
    }
    float *ol, *orr = 0;
    if (src.stereo) fw_buf_pair(out, &ol, &orr);
    else ol = fw_buf_mono(out);
    if (spd && model == STR_TEXTURE) {
        struct tx_state *w = TX(&b->st[k]);
        w->pad = pad;
        w->seg = seg;
        w->sp = &b->sp;
        str_tx(&b->st[k], &src, o->start, span, rate, ref, ol, orr, n, b->scratch);
    } else
        str_render(&b->st[k], model, &src, o->start, span, rate, ref, ol, orr, n, b->scratch);
    b->prof[2] += DWT_CYCCNT - t0;
    b->prof[3] += (uint32_t)n;
    float p = *frac + (float)n * (spd == 1 && !mp ? ref : rate);   /* the source stock would have used: same bookkeeping (1: where the clip is) */
    int u = (int)p;
    *used = u;
    *frac = p - (float)u;
    o->next = pos + u;
    *result = out;
    return 1;
}
int str_clip(uint8_t *mem, uint8_t *pad, int model, float rate, int32_t pos, int n, int *used, float *frac, void *out,
             void **result)
{
    return str_clip_m(mem, pad, model, rate, pos, n, used, frac, out, result, 0, 0, 0);
}
/* a read of a pad of Clip Speed's (aud.spd) */
static __attribute__((noinline)) int spd_clip(uint8_t *mem, uint8_t *pad, int model, float rate, int32_t pos, int n, int *used,
                                              float *frac, void *out, void **result, struct slip_map *mp, const struct slip_map *from)
{
    struct str_bank *b = (struct str_bank *)mem;
    uint8_t *seg = (uint8_t *)frac - 0x1c;
    const uint32_t d = (uint32_t)(seg - (pad + PAD_SEG)), id = *(const uint32_t *)(pad + 0x18), q = (id | id >> 6) & 15u;
    if (d > 3 * 0x70 || d % 0x70)
        return -1;
    if (pad[PAD_SLICER])                             /* a Slicer: its slices as ever, Texture inside them */
        return str_clip_m(mem, pad, model, rate, pos, n, used, frac, out, result, mp, from, 2);
    if (b->sp.p[q].set && seg[SEG_OURS])             /* stock has set the pad up in this very block (Sync, Quant) */
        spd_own(b, q, 0);
    if (seg[SEG_OURS] != 1u) {                            /* a note that began in this very block */
        if (!spd_new(&b->sp.p[q], pad, (int)(d / 0x70)))     /* a slice stock had begun: to its end as it was */
            return str_clip_m(mem, pad, STR_CYCLIC, rate, pos, n, used, frac, out, result, mp, from, 2);
        const float was = F32(seg, SEG_RATE);
        spd_own(b, q, seg);
        if (was > 0.0f) rate *= F32(seg, SEG_RATE) / was;
    }
    const struct str_mark *m = &b->mk[q][d / 0x70];
    if (!seg[SEG_OURS] || m->kind == MK_NONE || m->spare[0])
        return -1;                                   /* (spare[0], a tape: stock's read, at the segment's own rate) */
    return str_clip_m(mem, pad, model ? model : STR_CYCLIC, rate, pos, n, used, frac, out, result, mp, from, 1);
}
/* stretch.c bank(), as bank 2 finds the area: master.c master_block (od.c bkp_enable, then the block's check) and the
   area's word in it; an area not set up yet is cleared here exactly as bank() clears it */
#define PWR_RCC_B2 ((volatile uint32_t *)0x58024400u)
#define RCC_AHB4ENR_B2 (r[0xe0 / 4])
#define BKPRAMEN_B2    (1u << 28)
#define PWR_CR1_B2     (r[0x400 / 4])
#define DBP_B2         (1u << 8)
#define STR_BYTES_B2   ((sizeof(struct str_bank) + 0xfffu) & ~0xfffu)
static __attribute__((noinline)) void bank_power(volatile uint32_t *r)
{
    if (!(RCC_AHB4ENR_B2 & BKPRAMEN_B2)) {
        RCC_AHB4ENR_B2 |= BKPRAMEN_B2;
        (void)RCC_AHB4ENR_B2;
    }
    if (!(PWR_CR1_B2 & DBP_B2))
        PWR_CR1_B2 |= DBP_B2;
}
static __attribute__((noinline)) void bank_setup(struct str_bank *b)
{
    uint32_t *w = (uint32_t *)b;
    for (unsigned i = 0; i < ((uint8_t *)b->scratch - (uint8_t *)b) / 4; i++)
        w[i] = 0;
    for (int i = 0; i < STR_SLOTS; i++)
        b->st[i].magic = 0;
    for (int q = 0; q < 16; q++)
        for (int i = 0; i < 4; i++)
            b->mk[q][i].kind = MK_NONE;
    b->cj.state = CHOP_IDLE;
    b->cr.op = CHOP_OP_NONE;
    b->cr.phase = CHOP_PH_IDLE;
    b->tj.state = TEMPO_IDLE;
    b->tj.req = b->tj.served = 0;
    b->magic = STR_BANK_MAGIC;
}
static inline struct str_bank *str_bank_b2(void)
{
    uint8_t *m = master_block_b2();
    if (__builtin_expect(!m, 0)) {
        bank_power(PWR_RCC_B2);
        if (!(m = master_block_b2()))
            return 0;
    }
    uint32_t a = *(volatile uint32_t *)(m + STR_PTR_OFFSET);
    if (a < 0xc0000000u || a > 0xc4000000u - STR_BYTES_B2)
        return 0;
    struct str_bank *b = (struct str_bank *)a;
    if (__builtin_expect(b->magic != STR_BANK_MAGIC, 0))
        bank_setup(b);
    return b;
}

/* ---------------------------------------------------------------- Reverse, live (slip.h), 2.11
 * While Reverse is on a segment reads the file's frame c - v (fetch_slip). c is set where it turned, so that it goes back from
 * what was sounding, and every later slice of the note uses it too. Off again: v, where the clip would be. Every change is a
 * fade of SLIP_F frames between the two reads of the same moment; one that comes during a fade waits for its end.
 * A note that starts On: c = 2 x its start - 1, the clip from its last frame down (a turn at its start gives the same).
 * A Slicer's slice that starts On: from its own last frame down, as the Direction Reversed; its Direction is there again
 * when it is Off. One turned On in its first 4 blocks: the same, from where that would be by then.
 */
int rv_side(unsigned p, const uint8_t *B, unsigned L, struct slip_lay *y, int start);     /* revmod.c: 1 backwards, 0 the clip (the slice) as it is */

/* one side of a turn, or all of a read: map mp of the segment. from: the first read after a turn away from it. must: stock's
   own read is given here too (a fade needs it), else -1 = stock reads it */
static inline __attribute__((always_inline)) int slip_side_m(struct str_bank *b, uint8_t *pad, int q, int model, struct slip_map *mp, const struct slip_map *from,
                     int must, float rate, int32_t pos, int n, int *used, float *frac, void *out, void **result, const int spd)
{
    uint8_t *seg = (uint8_t *)frac - 0x1c;
    const int si = (int)((uint32_t)(seg - (pad + PAD_SEG)) / 0x70u);
    if (spd || (model | seg[SEG_FOLD])) {
        int r = spd ? spd_clip((uint8_t *)b, pad, model, rate, pos, n, used, frac, out, result, mp, from)
                    : str_clip_m((uint8_t *)b, pad, model, rate, pos, n, used, frac, out, result, mp, from, 0);
        if (r > 0)
            return r;
    }
    struct str_dir d;
    const struct str_dir *ds = &d;
    if (mp->on) {
        d.dir = DIR_SLIP;
        d.s = mp->s;
        d.e = mp->e;
        d.l = mp->c;
        d.slice = mp->q0;
    } else if (pad[PAD_SLICER] && b->dhot[q] >> si & 1)
        ds = &b->dl[q][si];
    else if (!must)
        return -1;
    else {
        d.dir = DIR_FWD;
        d.s = 0;
        d.e = 0x7fffffff;
    }
    return dir_read(b, pad, *(void **)(pad + PAD_SOURCE), ds, rate, pos, n, used, frac, out, result);
}
static int slip_side(struct str_bank *b, uint8_t *pad, int q, int model, struct slip_map *mp, const struct slip_map *from,
                     int must, float rate, int32_t pos, int n, int *used, float *frac, void *out, void **result)
{
    return slip_side_m(b, pad, q, model, mp, from, must, rate, pos, n, used, frac, out, result, 0);
}
static int spd_side(struct str_bank *b, uint8_t *pad, int q, int model, struct slip_map *mp, const struct slip_map *from,
                     int must, float rate, int32_t pos, int n, int *used, float *frac, void *out, void **result)
{
    return slip_side_m(b, pad, q, model, mp, from, must, rate, pos, n, used, frac, out, result, 1);
}

/* a clip with no usable selection: the whole file, as stock (clipsel.c) */
static inline __attribute__((always_inline)) void slip_window(const uint8_t *pad, int32_t len, int32_t *S, int32_t *E)
{
    *S = *(const int32_t *)(pad + PAD_SEL_S);
    *E = *(const int32_t *)(pad + PAD_SEL_E);
    if (*S < 0 || *E > len || *E - *S < 2) {
        *S = 0;
        *E = len;
    }
}
static int32_t back(int32_t frame, int32_t by, int32_t lo) { return frame - lo > by ? frame - by : lo; }

/* a read of a pad whose bit is in aud.slip (spd: in aud.spd as well) */
static inline __attribute__((always_inline)) int slip_read_m(struct str_bank *b, uint8_t *pad, int q, int model, float rate, int32_t pos,
                                               int n, int *used, float *frac, void *out, void **result, const int spd)
{
    uint8_t *seg = (uint8_t *)frac - 0x1c;
    const uint32_t dd = (uint32_t)(seg - (pad + PAD_SEG)), sx = dd / 0x70u;
    void *obj = *(void **)(pad + PAD_SOURCE);
    if (sx > 3u || sx * 0x70u != dd || !(rate > 0.0f) || (uint32_t)(n - 1) > 127u || !obj)
        return -1;
    struct slip_bank *z = (struct slip_bank *)b->slp;
    const int si = (int)sx, slicer = pad[PAD_SLICER];
    const int32_t len = fw_src_len(obj);
    if (len < 2)
        return -1;
    int32_t S = -SLIP_ALL, E = SLIP_ALL;
    if (!slicer)
        slip_window(pad, len, &S, &E);
    const uint8_t *lay = pad + PAD_LAY + LAY_STEP;
    int ly = 0;
    for (int i = 0; i < *(const int32_t *)(lay + LAY_LIST + 16) && i < 4; i++)
        ly |= *(const int32_t *)(lay + LAY_LIST + 4 * i) == si;
    if (!ly)
        lay = pad + PAD_LAY;
    struct slip_seg *g = &z->p[q].g[si];
    struct slip_lay *y = &z->p[q].lay[ly];
    const uint32_t note = *(const uint32_t *)(lay + LAY_NOTE);
    const int first = !seg[SEG_MARK], start = first && (slicer || y->note != note);     /* the note's start (a Slicer: every slice's) */
    const int want = rv_side((unsigned)q, pad, (unsigned)ly, y, start);
    int turned = 0;
    if (first) {                                     /* a spawn's first read: stock fades it in, nothing to join */
        int32_t q0 = -0x7fffffff;
        if (slicer)
            dir_latch(b, pad, seg, q, si, pos, *frac, rate, obj);
        seg[SEG_MARK] = 1;
        if (start) {
            y->note = note;
            y->on = (uint32_t)want;
            y->c = 2 * pos - 1;
            q0 = pos + 256;
            if (slicer) {
                const int32_t sl = *(int32_t *)(seg + SEG_SLICE), cnt = *(int32_t *)(pad + PAD_NSLICES);
                const int32_t *list = *(const int32_t *const *)(pad + PAD_SLICES);
                if (list && (uint32_t)sl < (uint32_t)cnt && list[sl] == pos)
                    y->c = pos + (sl + 1 < cnt ? list[sl + 1] : len) - 1;
            }
        } else if ((uint32_t)want != y->on) {        /* turned in the very block a slice starts */
            y->on = (uint32_t)want;
            y->c = 2 * (pos - (int32_t)((float)(128 - n) * rate)) - 1;
        }
        g->now = (struct slip_map){y->c, S, E, q0, (uint8_t)y->on, 0};
        g->fading = 0;
        turned = 1;
    } else if (!g->fading) {
        if (want != g->now.on) {
            g->was = g->now;
            /* (a slice that has just begun: itself from its end, not back into the one before) */
            const int own = slicer && z->beat - y->beat <= 4u && *(int32_t *)(seg + SEG_HOLD) != 0;
            g->now = (struct slip_map){own ? g->was.c : 2 * pos - 1, S, E, -0x7fffffff, (uint8_t)want, g->was.tag ^ 1};
            g->fading = 1;
            g->w = 0;
            turned = 2;
        } else if (g->now.on && (g->now.s != S || g->now.e != E)) {   /* the clip's bounds edited: what sounds stays */
            const int32_t L0 = g->now.e - g->now.s;
            int32_t o = (g->now.c - pos - g->now.s) % L0;
            if (o < 0) o += L0;
            o += g->now.s;                           /* the file's frame that comes next */
            if (o >= S && o < E) {
                g->now.c = o + pos;
                g->now.s = S;
                g->now.e = E;
            } else {
                g->was = g->now;
                g->now = (struct slip_map){g->now.c, S, E, -0x7fffffff, 1, g->was.tag ^ 1};
                g->fading = 1;
                g->w = 0;
            }
        }
    }
    int r;
    if (!g->fading)
        r = (spd ? spd_side : slip_side)(b, pad, q, model, &g->now, 0, 0, rate, pos, n, used, frac, out, result);
    else {
        const float f0 = *frac;
        const int u0 = *used;
        float *l, *rr = 0;
        r = (spd ? spd_side : slip_side)(b, pad, q, model, &g->was, 0, 1, rate, pos, n, used, frac, out, result);
        if (r != 1)
            return r;
        if (fw_src_stereo(obj)) fw_buf_pair(out, &l, &rr);
        else l = fw_buf_mono(out);
        for (int k = 0; k < n; k++) {
            z->mix[0][k] = l[k];
            if (rr) z->mix[1][k] = rr[k];
        }
        *frac = f0;
        *used = u0;
        r = (spd ? spd_side : slip_side)(b, pad, q, model, &g->now, turned == 2 ? &g->was : 0, 1, rate, pos, n, used, frac, out, result);
        if (r != 1)
            return r;
        for (int k = 0; k < n; k++) {
            float a = (float)(g->w + k + 1) * (1.0f / (float)SLIP_F);
            if (a >= 1.0f) break;
            a = a * a * (3.0f - 2.0f * a);
            l[k] = z->mix[0][k] + (l[k] - z->mix[0][k]) * a;
            if (rr) rr[k] = z->mix[1][k] + (rr[k] - z->mix[1][k]) * a;
        }
        g->w += n;
        if (g->w >= SLIP_F) {                        /* done: the model slot it came from is free, the new one the segment's */
            g->fading = 0;
            for (int i = 0; i < STR_SLOTS; i++) {
                struct str_own *o = &b->own[i];
                if (o->seg == seg + g->was.tag) o->seg = 0;
                else if (o->seg == seg + g->now.tag) o->seg = seg;
            }
            g->now.tag = 0;
        }
    }
    /* the layer follows its newest slice (one that still holds): the slices to come take its centre */
    if (turned == 2 && *(int32_t *)(seg + SEG_HOLD) != 0) {
        y->on = g->now.on;
        y->c = g->now.c;
    }
    if (turned || !((z->beat + (unsigned)(q * 4 + si)) & 7u)) {   /* the card: what comes next both ways is asked for, 21 ms apart */
        const int32_t lo = slicer ? 0 : S;
        int32_t o = pos;                             /* the file's frame that sounds */
        if (g->now.on) {
            o = g->now.c - pos;
            if (!slicer) {
                o = (o - S) % (E - S);
                o += o < 0 ? E : S;
            }
        }
        fw_hint(obj, back(o, 0x6000, lo));
        if (!slicer && o - S < 0x6000)
            fw_hint(obj, back(E, 0x4000, S));
        if (g->now.on)
            fw_hint(obj, pos);
    }
    return r;
}
static __attribute__((noinline)) int slip_read(struct str_bank *b, uint8_t *pad, int q, int model, float rate, int32_t pos,
                                               int n, int *used, float *frac, void *out, void **result)
{
    return slip_read_m(b, pad, q, model, rate, pos, n, used, frac, out, result, 0);
}
static __attribute__((noinline)) int spd_slip(struct str_bank *b, uint8_t *pad, int q, int model, float rate, int32_t pos,
                                               int n, int *used, float *frac, void *out, void **result)
{
    return slip_read_m(b, pad, q, model, rate, pos, n, used, frac, out, result, 1);
}
/* a read of a pad whose bit is in aud.spd: Reverse is asked for first, as above */
static __attribute__((noinline)) int spd_any(struct str_bank *b, uint8_t *pad, int q, float rate, int32_t pos, int n, int *used, float *frac,
                                             void *out, void **result)
{
    if (!(rate > 0.0f) || n <= 0)
        return -1;
    const int model = b->sp.p[q].want_m;
    if (b->aud.slip >> q & 1u)
        return spd_slip(b, pad, q, model, rate, pos, n, used, frac, out, result);
    return spd_clip((uint8_t *)b, pad, model, rate, pos, n, used, frac, out, result, 0, 0);
}

/* revmod.c rv_block, once a block before its notes: pad q (its Clip / Slicer part) has slots on Reverse, or its row is On
   (on), or not any more. mem: struct slip_bank. -> 1: not done with it (it is, once nothing is backwards or fading). pad 0: the
   pad does not play with that part any more: done with it now */
int slip_pad(void *mem, uint32_t beat, unsigned q, uint8_t *pad, int on)
{
    struct str_bank *b = str_bank_b2();
    struct slip_bank *z = (struct slip_bank *)mem;
    if (!b)
        return 0;
    if (b->slmagic != SLIP_MAGIC || b->slp != (uint32_t)mem) {     /* (what the power-on left is noise) */
        if (!on)
            return 0;
        b->aud.slip = 0;
        b->slp = (uint32_t)mem;
        b->slmagic = SLIP_MAGIC;
    }
    z->beat = beat;
    const unsigned bit = 1u << q;
    struct slip_pad *s = &z->p[q];
    if (!on) {
        unsigned busy = 0;
        if (!(b->aud.slip & bit))
            return 0;
        for (unsigned i = 0; pad && i < 4u; i++)
            busy |= pad[PAD_SEG + i * 0x70u] && (s->g[i].now.on | s->g[i].fading);
        if (!busy)
            b->aud.slip &= (uint16_t)~bit;
        return (int)busy;
    }
    if (!(b->aud.slip & bit)) {                      /* the pad's first: its notes go on as they are, until rv_side says else */
        if (b->dmagic != DIR_MAGIC)
            dir_init(b);
        for (unsigned i = 0; i < 4u; i++) {
            uint8_t *seg = pad + PAD_SEG + i * 0x70u;
            if (seg[SEG_ACTIVE] && !pad[PAD_SLICER] && *(int32_t *)(seg + SEG_WAIT) <= 0)
                seg[SEG_MARK] = 1;                   /* (a Slicer's reads mark theirs; one that has not begun is a new one) */
            s->g[i].now.on = s->g[i].now.tag = s->g[i].fading = 0;
        }
        for (unsigned i = 0; i < 2u; i++) {
            s->lay[i].note = *(uint32_t *)(pad + PAD_LAY + i * LAY_STEP + LAY_NOTE);
            s->lay[i].on = s->lay[i].held = 0;
            s->lay[i].beat = beat - 4u;
        }
        b->aud.slip |= (uint16_t)bit;
    }
    void *obj = *(void **)(pad + PAD_SOURCE);
    if (!((beat + q * 4u) & 63u) && obj && !pad[PAD_SLICER]) {     /* at rest too: the clip's two ends stay loaded */
        int32_t S, E;
        slip_window(pad, fw_src_len(obj), &S, &E);
        fw_hint(obj, S);
        fw_hint(obj, back(E, 0x4000, S));
    }
    return 1;
}

/*
 * Every clip read, bank 2 live (stretch_thunk.S): a pad on a Stretch model reads through str_clip as before (stretch.c's
 * old stretch_read did exactly this); a Slicer on Stretch Stock reads stock's way unless its segment plays a
 * Direction. A pad with no Direction latched costs, past the area's look-up, the segment check and two byte tests a
 * read; a note's first read adds its store's last entry (and on a pad with words, the run of words at its end).
 */
int str_read_b2(float rate, uint8_t *pad, int32_t pos, int n, int *used, float *frac, void *out, void **result)
{
    struct str_bank *b = str_bank_b2();
    if (!b)
        return -1;
    uint32_t id = *(const uint32_t *)(pad + 0x18);       /* col | row << 8 */
    unsigned q = (id | id >> 6) & 15u;                   /* row x 4 + column */
    int model = b->model[q];
    /* frac = &seg->frac (seg + 0x1c, see below): a note a model read folded (seg + SEG_FOLD) goes on through str_clip
       on Stock too, for its quiet tail past the source end (owner 25 Dec: +2 instructions a Stock read at most) */
    const unsigned slip = b->aud.both;               /* Reverse's pads, Clip Speed's above them */
    if ((model | ((const uint8_t *)frac)[SEG_FOLD - 0x1c] | slip) != 0) {
        if (slip) {
            if (slip >> q & 0x10001u)
                return slip >> q >> 16 & 1u ? spd_any(b, pad, (int)q, rate, pos, n, used, frac, out, result)
                                            : slip_read(b, pad, (int)q, model, rate, pos, n, used, frac, out, result);
            if ((model | ((const uint8_t *)frac)[SEG_FOLD - 0x1c]) == 0)
                goto stock;
        }
        return str_clip((uint8_t *)b, pad, model, rate, pos, n, used, frac, out, result);
    }
stock:
    if (!pad[PAD_SLICER])
        return -1;
    /* frac is the reading segment's + 0x1c: this hook's one caller is stock's segment render (BL @0x08066622,
       patches/filter.py clip_read_b), frac = &seg->frac of one of the pad's four segments */
    uint8_t *seg = (uint8_t *)frac - 0x1c;
    unsigned hot = b->dhot[q];                       /* before dir_init it may hold anything: a set bit only takes
                                                        the checked way below */
    if (seg[SEG_MARK]) {
        if (!hot)
            return -1;                               /* a later read of a note, no latch of the pad plays one */
    } else if (!hot) {                               /* a note's first read, no latch of the pad plays one */
        uint32_t slice = *(uint32_t *)(seg + SEG_SLICE);
        if (slice >= DIR_SLICES || !(dir_word((const uint8_t *)(APP_PADS + (q >> 2) * 0xf0u + (q & 3) * 0x30u),
                                              (int)(slice >> 4)) >> ((slice & 15) * 2) & 3)) {
            seg[SEG_MARK] = 1;
            return -1;                               /* its slice is Forward (no word, or its bits 0): stock's */
        }
    }
    uint32_t d = (uint32_t)(seg - (pad + PAD_SEG));
    if (d > 3 * 0x70 || d % 0x70)
        return -1;
    void *obj = *(void **)(pad + PAD_SOURCE);
    const struct str_dir *ds = dir_latch(b, pad, seg, (int)q, (int)(d / 0x70), pos, *frac, rate, obj);
    if (!ds || !(rate > 0.0f) || n <= 0 || !obj)
        return -1;
    return dir_read(b, pad, obj, ds, rate, pos, n, used, frac, out, result);
}
#endif
