/*
 * The five compressor models' DSP: Glue, Punch, Opto, Squash, Limit (comp.c has the list and the glue).
 * Moved here from comp.c in 3.3.y so it lives in flash bank 2 (build.sh BANK2_SRCS): bank 1 was down to ~1.8 KB.
 * Leaf DSP, no calls out of bank 2. comp_process (bank 1) only calls it when bank 2 is live; without it a model runs
 * as Stock.
 */
#include <stdint.h>

#include "fx/fxedit.h"

#pragma GCC optimize("Os", "no-tree-loop-distribute-patterns")   /* O2 measured +5 % instructions here (3.3.y) */

#define MODELS 5

#define FS 48000.0f
#define COEF(ms) __builtin_expf(-1.0f / ((ms) * 0.001f * FS))   /* folded at compile time */

struct model {
    float thresh, ratio, knee;   /* dB, x:1 (0 = infinite), dB */
    float att, rel_fast, rel_slow, auto_db;   /* smoothing coefficients; slow release once within auto_db of target */
    float rms;                   /* RMS detector coefficient, 0 = peak */
    float pre, makeup, mix;      /* linear input gain, linear output gain, wet share */
    int lookahead;               /* frames */
};

static const struct model models[MODELS] = {
    /* Glue: 2:1, 6 dB knee, 10 ms attack, auto release 100 -> 600 ms, RMS, +3 dB */
    {-18.0f, 2.0f, 6.0f, COEF(10.0f), COEF(100.0f), COEF(600.0f), 2.0f, COEF(10.0f), 1.0f, 1.4125f, 1.0f, 0},
    /* Punch: 4:1, 3 dB knee, 30 ms attack lets the hit through, 80 ms release, peak, +4 dB */
    {-20.0f, 4.0f, 3.0f, COEF(30.0f), COEF(80.0f), COEF(80.0f), 0.0f, 0.0f, 1.0f, 1.5849f, 1.0f, 0},
    /* Opto: 3:1, 10 dB knee, 10 ms attack, 60 ms then 1.5 s release, RMS, +4 dB */
    {-22.0f, 3.0f, 10.0f, COEF(10.0f), COEF(60.0f), COEF(1500.0f), 3.0f, COEF(20.0f), 1.0f, 1.5849f, 1.0f, 0},
    /* Squash: 20:1, hard, 0.5 ms attack, 60 ms release, peak, +12 dB wet, blended 50/50 with dry */
    {-35.0f, 20.0f, 0.0f, COEF(0.5f), COEF(60.0f), COEF(60.0f), 0.0f, 0.0f, 1.0f, 3.9811f, 0.5f, 0},
    /* Limit: +6 dB in, ceiling -0.3 dBFS, 1.5 ms look-ahead, 60 ms release */
    {-0.3f, 0.0f, 0.0f, COEF(0.5f), COEF(60.0f), COEF(60.0f), 0.0f, 0.0f, 1.9953f, 1.0f, 1.0f, 72},
};
#define CEILING 0.9661f          /* -0.3 dBFS */

#define LA_MAX 72
struct comp_state {
    uint32_t magic;
    uint32_t model;
    float gr;                    /* current gain reduction, dB (<= 0) */
    float ms;                    /* RMS detector: mean square */
    uint32_t la_pos;
    float la[LA_MAX][2];
    /* 2.6: into and out of Limit without a gap. fill: frames since a fresh Limit started (its look-ahead line filling,
       up to LA_MAX + XF_IN); leave: LEAVE_MARK while a switch from Limit to Smash still has to splice Limit's last
       frames in, from la[LA_KEEP..] at gain leave_g (smash.c). Past Smash's state (smash_reset clears that much) */
    uint32_t fill, leave;
    float leave_g;
};
#define S ((volatile struct comp_state *)0x38800400u)
/* 596 bytes: up to 3.3.g this ran 4 bytes into usbdev.c's state at 0x38800650, and Limit's lookahead wrote its last
   slot over the USB SETUP packet. usbdev.c moved to 0x38800680; this keeps it from coming back. */
_Static_assert(0x38800400u + sizeof(struct comp_state) <= 0x38800680u, "comp.c's state runs into usbdev.c's at 0x38800680");
#define MAGIC 0x434f4d31u        /* "COM1" */
#define LIMIT 6                  /* the list value */
#define XF_IN 56                 /* a fresh Limit: undelayed for its first LA_MAX frames, then to the delayed over these */
#define LEAVE_MARK 0x4c4d5458u   /* "LMTX" */
#define LA_OFF 20                /* la's offset in the state */

/* log2 / exp2, bit tricks with quadratic correction (error ~0.005 / ~0.3%) */
static inline __attribute__((always_inline)) float log2f_fast(float x)
{
    union { float f; uint32_t u; } v = {x};
    float e = (float)((int)((v.u >> 23) & 0xff) - 128);
    v.u = (v.u & 0x007fffffu) | 0x3f800000u;
    float m = v.f;
    return e + (-0.34484843f * m + 2.02466578f) * m - 0.67487759f;
}

static inline __attribute__((always_inline)) float exp2f_fast(float x)
{
    if (x < -30.0f)
        return 0.0f;
    if (x > 30.0f)
        x = 30.0f;
    int i = (int)x - (x < 0.0f);
    float f = x - (float)i;
    float p = 1.0f + f * (0.6565f + f * 0.3435f);           /* 2^f on [0, 1) */
    union { float f; uint32_t u; } v = {p};
    v.u += (uint32_t)i << 23;
    return v.f;
}

static inline __attribute__((always_inline)) float computer(const struct model *m, float level_db)
{
    float over = level_db - m->thresh, slope = m->ratio > 0.0f ? 1.0f / m->ratio - 1.0f : -1.0f;
    if (m->knee > 0.0f && 2.0f * over > -m->knee && 2.0f * over < m->knee) {
        float k = over + 0.5f * m->knee;
        return slope * k * k / (2.0f * m->knee);
    }
    return over > 0.0f ? slope * over : 0.0f;
}

static inline __attribute__((always_inline)) void process(const struct model *m, float *l, float *r, int n,
                                                         const int fresh)
{
    float gr = S->gr, ms = S->ms;
    uint32_t pos = S->la_pos, fill = fresh ? S->fill : 0;
    for (int i = 0; i < n; i++) {
        float xl = l[i] * m->pre, xr = r[i] * m->pre;
        float level;
        if (m->rms > 0.0f) {
            float p = 0.5f * (xl * xl + xr * xr);
            ms = p + m->rms * (ms - p);
            level = 3.0103f * log2f_fast(ms + 1e-12f);     /* 10 log10 */
        } else {
            float a = xl < 0.0f ? -xl : xl, b = xr < 0.0f ? -xr : xr;
            level = 6.0206f * log2f_fast((a > b ? a : b) + 1e-9f);   /* 20 log10 */
        }
        float target = computer(m, level);
        if (target < gr)
            gr = target + m->att * (gr - target);
        else
            gr = target + (target - gr < m->auto_db ? m->rel_slow : m->rel_fast) * (gr - target);
        float g = exp2f_fast(gr * 0.16610f) * m->makeup;   /* dB -> linear */
        float dl = xl, dr = xr;
        if (m->lookahead) {
            dl = S->la[pos][0];
            dr = S->la[pos][1];
            S->la[pos][0] = xl;
            S->la[pos][1] = xr;
            if (++pos >= (uint32_t)m->lookahead)
                pos = 0;
            if (fresh) {                 /* the line empty behind these frames: the undelayed input, then a fade over */
                float w = (float)((int)fill - LA_MAX + 1) * (1.0f / XF_IN);
                if (w < 1.0f) {
                    w = w < 0.0f ? 0.0f : w;
                    dl = xl + w * (dl - xl);
                    dr = xr + w * (dr - xr);
                }
                fill++;
            }
        }
        float yl = dl * g, yr = dr * g;
        if (m->mix < 1.0f) {
            yl = m->mix * yl + (1.0f - m->mix) * dl / m->pre;
            yr = m->mix * yr + (1.0f - m->mix) * dr / m->pre;
        }
        yl = yl > CEILING ? CEILING : yl < -CEILING ? -CEILING : yl;
        yr = yr > CEILING ? CEILING : yr < -CEILING ? -CEILING : yr;
        l[i] = yl;
        r[i] = yr;
    }
    S->gr = gr;
    S->ms = ms;
    S->la_pos = pos;
    if (fresh)
        S->fill = fill;
}

/* Limit's next frames, its look-ahead line read out, crossfaded into what Out 1 holds now (another model's output, the
   dry signal, stock's compressor, or Smash's) over those frames: the switch out of Limit no longer jumps 1.5 ms.
   g: Limit's last gain (makeup 1, mix 1); pos: the line's oldest frame; k: frames to splice. */
static void limit_out(float g, uint32_t pos, uint32_t k, float *l, float *r, int n)
{
    for (int i = 0; i < n && i < (int)k; i++) {
        float ol = S->la[pos][0] * g, orr = S->la[pos][1] * g, w = (float)(i + 1) / (float)k;
        ol = ol > CEILING ? CEILING : ol < -CEILING ? -CEILING : ol;
        orr = orr > CEILING ? CEILING : orr < -CEILING ? -CEILING : orr;
        l[i] = ol + w * (l[i] - ol);
        r[i] = orr + w * (r[i] - orr);
        if (++pos >= LA_MAX)
            pos = 0;
    }
}

/* One block of model `model` (2 .. 6, the list value) on Out 1, Comp Thresh `off` dB (-24 .. +12). Up to 3.3.x this was
   inline in comp_process. The state starts over when the model changes or anything else used the block.
   2.6: built twice. comp_model_steady is the block as it was (every block runs it, but a fresh Limit's first); its
   copy for a fresh Limit plays the undelayed input until the look-ahead line holds its 72 frames, then fades to the
   delayed over XF_IN frames (the line started empty: Out 1 went silent for 1.5 ms). Global, so each is built as the
   one function was. */
void comp_model_steady(unsigned model, float off, float *l, float *r, int n);
void comp_model_fresh(unsigned model, float off, float *l, float *r, int n);
static inline __attribute__((always_inline)) void model_block(unsigned model, float off, float *l, float *r, int n,
                                                             const int fresh)
{
    if (S->magic != MAGIC || S->model != model) {
        S->gr = 0.0f;
        S->ms = 0.0f;
        S->la_pos = 0;
        for (int i = 0; i < LA_MAX; i++)
            S->la[i][0] = S->la[i][1] = 0.0f;
        S->model = model;
        S->magic = MAGIC;
        if (fresh)
            S->fill = 0;
    }
    if (n > 0) {
        struct model m = models[model - 2];
        if (m.ratio > 0.0f)
            m.thresh += off;
        else
            m.pre *= exp2f_fast(-off * 0.16610f);            /* Limit: lower threshold = more push into the ceiling */
        process(&m, l, r, n, fresh);
    }
}

void comp_model_steady(unsigned model, float off, float *l, float *r, int n)
{
    model_block(model, off, l, r, n, 0);
}

void comp_model_fresh(unsigned model, float off, float *l, float *r, int n)
{
    model_block(model, off, l, r, n, 1);
}

/* comp.c comp_process, models 2 .. 6 with bank 2 live */
void comp_model_block(unsigned model, float off, float *l, float *r, int n)
{
    struct fxedit *fe = fxedit_b2();
    int change = S->magic != MAGIC || S->model != model;
    /* out of Limit (it ran the block before, so its line holds what was to come, not a state from before a boot): the
       next model starts clean but for the line, then Limit's last frames are spliced into what it gives */
    int from_limit = change && S->magic == MAGIC && S->model == LIMIT && n > 0 && fe && fe->comp_last == LIMIT;
    float gr = S->gr;
    if (from_limit) {
        S->gr = 0.0f;
        S->ms = 0.0f;
        S->model = model;
        change = 0;
    }
    int fresh = model == LIMIT && (change || (fe && fe->comp_last == LIMIT && S->fill < LA_MAX + XF_IN));
    if (fe)
        fe->comp_ran = (uint8_t)model;
    S->leave = 0;
    if (fresh)
        comp_model_fresh(model, off, l, r, n);
    else
        comp_model_steady(model, off, l, r, n);
    if (from_limit) {                                        /* (no look-ahead after it: the line is as Limit left it) */
        limit_out(exp2f_fast(gr * 0.16610f), S->la_pos, LA_MAX, l, r, n);
        for (int i = 0; i < LA_MAX; i++)
            S->la[i][0] = S->la[i][1] = 0.0f;
        S->la_pos = 0;
    }
}

/*
 * 2.6: comp.c clip_stage, once a block after the compressor's stage, with bank 2 live: it counts the blocks for the
 * steps above (which model ran this block and the one before), and a switch from Limit to Off or Stock (Limit ran the
 * block before, no model this one) splices Limit's last frames into Out 1, as a switch to another model does above.
 * Smash takes the models' block over first: smash.c does the same there (comp_leave_smash, comp_leave_splice).
 * obj / bufs: the compressor stage's, for Out 1's buffer through stock's helpers, as comp.c's out1.
 */
typedef void *(*buf_of_fn)(void *bufs, unsigned idx);
typedef int (*frames_fn)(void *buf);
typedef void (*chans_fn)(void *buf, float **l, float **r);
typedef unsigned (*index_fn)(int *obj);
#define FN(addr) ((addr) | 1u)
#define fw_buf_of        ((buf_of_fn)FN(0x0805f37c))
#define fw_frames        ((frames_fn)FN(0x0804d8e8))
#define fw_stereo        ((chans_fn)FN(0x0804d9c0))
#define DEFAULT_INDEX_FN 0x08046a15u
void comp_leave_b2(int *obj, void *bufs)
{
    struct fxedit *fe = fxedit_b2();
    if (!fe)
        return;
    unsigned ran = fe->comp_ran, last = fe->comp_last;
    fe->comp_ran = 0;
    fe->comp_last = (uint8_t)ran;
    if (S->magic != MAGIC) {
        S->leave = 0;                                        /* (Smash's: its splice is done or not wanted now) */
        return;
    }
    if (ran || last != LIMIT || S->model != LIMIT || !obj)
        return;
    index_fn index = *(index_fn *)(*obj + 0x54);
    unsigned out = (uint32_t)index == DEFAULT_INDEX_FN ? *(uint16_t *)((uint8_t *)obj + 0x1e) : index(obj);
    void *buf = fw_buf_of(bufs, out);
    float *l = 0, *r = 0;
    int n = buf ? fw_frames(buf) : 0;
    if (n > 0)
        fw_stereo(buf, &l, &r);
    if (n > 0 && l && r)
        limit_out(exp2f_fast(S->gr * 0.16610f), S->la_pos, LA_MAX, l, r, n);
    S->model = 0;                                            /* no model: the next one starts clean */
}

/* smash.c smash_reset, before it clears its state (the models' block: bytes of it): a switch from Limit (it ran the
   block before) keeps Limit's next frames in order where Smash's state does not reach, la[keep..]: the line rotated
   in place (three reversals), then moved up. */
static void la_swap(uint32_t a, uint32_t b)
{
    float t0 = S->la[a][0], t1 = S->la[a][1];
    S->la[a][0] = S->la[b][0];
    S->la[a][1] = S->la[b][1];
    S->la[b][0] = t0;
    S->la[b][1] = t1;
}

static void la_reverse(uint32_t a, uint32_t b)               /* [a, b) */
{
    while (a + 1 < b)
        la_swap(a++, --b);
}

void comp_leave_smash(uint32_t bytes)
{
    struct fxedit *fe = fxedit_b2();
    S->leave = 0;
    uint32_t keep = (bytes - LA_OFF + 7u) / 8u, pos = S->la_pos;
    if (!fe || fe->comp_last != LIMIT || S->magic != MAGIC || S->model != LIMIT || keep >= LA_MAX || pos >= LA_MAX)
        return;
    la_reverse(0, pos);                                      /* the oldest frame first */
    la_reverse(pos, LA_MAX);
    la_reverse(0, LA_MAX);
    for (uint32_t i = LA_MAX - keep; i-- > 0;) {             /* frames 0 .. LA_MAX - keep - 1 up to keep .. */
        S->la[keep + i][0] = S->la[i][0];
        S->la[keep + i][1] = S->la[i][1];
    }
    S->leave_g = exp2f_fast(S->gr * 0.16610f);
    S->fill = keep;                                          /* (where they start) */
    S->leave = LEAVE_MARK;
}

/* smash.c smash_block, its output in hand: those frames spliced into it (Smash's state reaches la[keep - 1] at most) */
void comp_leave_splice(float *l, float *r, int n)
{
    if (S->leave != LEAVE_MARK)
        return;
    S->leave = 0;
    if (n > 0 && l && r && S->fill < LA_MAX)
        limit_out(S->leave_g, S->fill, LA_MAX - S->fill, l, r, n);
}
