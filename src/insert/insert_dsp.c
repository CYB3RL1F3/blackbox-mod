/*
 * Per-pad insert effects: the Phaser and the Flanger. Original 1010music Blackbox, firmware 3.1.9.
 * No firmware calls in this file: host/build.sh compiles it for the Mac as well, so what is rendered there is this code.
 *
 * Six knobs for every effect, 0..1: Rate (0.03 .. 11 Hz), Depth, Manual (where the sweep sits), Feedback, Spread (the
 * right channel's oscillator ahead of the left's, up to half a cycle), Mix (50 % is the classic sum; 100 % is the wet
 * path alone: pitch vibrato). Each effect has a Model, which is where the character lives. All clean-room: written
 * from how the units are documented to behave, no code taken from anywhere.
 *
 * PHASER models (first-order all-pass stages, the notch count is half the stages)
 *   Stone   Electro-Harmonix Small Stone: 4 stages on one frequency, a wide smooth sweep even in octaves. Feedback
 *           is its Color switch turned into a knob.
 *   Ninety  MXR Phase 90: 4 stages, a narrower sweep that lingers at the bottom (the JFETs' curve), and a little grit:
 *           the input and the feedback go through a soft clip.
 *   Vibe    Shin-ei Uni-Vibe: 4 stages spread far apart (its four different capacitors: 0.04x, 0.6x, 2x and 20x the
 *           centre), driven by a lamp, which lights faster than it fades. A throb more than a notch sweep.
 *   Deep    Mu-Tron Bi-Phase with both halves in series: 12 stages, six notches, built to take a lot of Feedback.
 *   Steps   a sample-and-hold phaser (Maestro FSH-1 style): 6 stages jumping to a new random spot four times per
 *           Rate cycle, with a short glide so it does not click.
 *
 * FLANGER models (a modulated delay summed with the dry signal)
 *   Mistress  Electric Mistress: 1 .. 10 ms, a dark bucket-brigade wet path that clips softly. Depth at zero is its
 *             Filter Matrix: a fixed comb you tune with Manual.
 *   A/DA      A/DA Flanger: a 35:1 sweep, even in octaves, that gets darker as the delay gets longer (the bucket
 *             brigade's clock slowing down), and Feedback that goes to the edge.
 *   Tape      two tape machines: the dry signal sits 4 ms back and the wet one sweeps past it through zero. Clean
 *             and full-band, with the reel's eased turnaround.
 *   Metal     short delays (0.15 .. 3 ms) with inverted Feedback: hollow, odd-harmonic, robotic.
 *
 * GATE (his ask: "a good gate with attack hold release etc", listening to its own pad). An ordinary noise gate on
 * the pad's own signal: it opens when the pad gets louder than Thresh and closes again Hold after it falls back.
 *   Thresh   where it opens: 0 % is about -66 dB (almost anything opens it), 100 % is full scale (almost nothing does)
 *   Attack   how fast it opens, 0.1 ms .. 200 ms
 *   Hold     how long it stays open after the signal drops, 0 .. 500 ms
 *   Release  how fast it closes after that, 2 ms .. 2 s
 *   Floor    how far down "closed" is: 0 silences the pad, higher values duck it instead
 *   Mix      shares the other types' knob; 100 % is the gate alone, less blends the ungated pad back in
 * It keeps NO delay line, so unlike the Phaser and Flanger it costs no SDRAM traffic (see NOTES.md, the dropouts
 * of 2026-10-09).
 */
#pragma GCC optimize("O2", "no-tree-loop-distribute-patterns")   /* bank 2: room to spare, so built for speed (3.3.l) */
#include "insert/insert.h"
#include "padfx/padfx_dsp.h"
#include "scripts/scr.h"

#define FS   48000.0f
#define PI_F 3.14159265f

static inline float clampf(float x, float lo, float hi)
{
    return x < lo ? lo : x > hi ? hi : x;
}

/* 2^x, within 0.3 % */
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

/* soft clip: unity at zero, flat from |x| = 1.5, ceiling 1 */
static inline float sat(float x)
{
    x = clampf(x, -1.5f, 1.5f);
    return x * (1.0f - 0.148148f * x * x);
}

static float rnd(uint32_t *s)
{
    *s = *s * 1664525u + 1013904223u;
    return (float)(int32_t)*s * (1.0f / 2147483648.0f);
}

/* oscillator shapes over one cycle, -1 .. 1 */
static float tri(uint32_t phase)
{
    float x = (float)phase * (1.0f / 4294967296.0f);
    return x < 0.5f ? 4.0f * x - 1.0f : 3.0f - 4.0f * x;
}

static float sine(uint32_t phase)
{
    float y = (float)(int32_t)phase * (1.0f / 2147483648.0f);
    return 4.0f * y * (1.0f - (y < 0.0f ? -y : y));
}

enum { L_SINE, L_TRI, L_LOW, L_LAMP, L_STEPS, L_EASE };

struct ph_model {
    uint8_t stages, lfo, grit, spread;       /* spread: the stages sit on four different frequencies, wet inverted */
    float octaves;                           /* each way from the centre at full Depth */
    float fb;                                /* Feedback knob at full */
};
static const struct ph_model ph_models[PH_MODELS] = {
    {4, L_SINE, 0, 0, 2.4f, 0.80f},          /* Stone */
    {4, L_LOW, 1, 0, 1.5f, 0.70f},           /* Ninety */
    {4, L_LAMP, 0, 1, 1.1f, 0.45f},          /* Vibe */
    {12, L_SINE, 0, 0, 2.0f, 0.90f},         /* Deep */
    {6, L_STEPS, 0, 0, 2.2f, 0.75f},         /* Steps */
};
static const float vibe_ratio[4] = {0.042f, 0.61f, 1.96f, 19.6f};

struct fl_model {
    uint8_t lfo, through, _r[2];
    float min_ms, manual_oct;                /* Manual: the centre delay, from min_ms up over this many octaves */
    float octaves;                           /* each way at full Depth */
    float fb;                                /* Feedback knob at full; negative = inverted */
    float tone, track;                       /* wet low-pass: Hz, and how much longer delays darken it */
};
static const struct fl_model fl_models[FL_MODELS] = {
    {L_TRI, 0, {0, 0}, 1.0f, 3.32f, 1.3f, 0.80f, 6500.0f, 0.0f},      /* Mistress: centre 1 .. 10 ms */
    {L_TRI, 0, {0, 0}, 0.4f, 3.91f, 2.5f, 0.93f, 15000.0f, 1.0f},     /* A/DA: centre 0.4 .. 6 ms */
    {L_EASE, 1, {0, 0}, 4.0f, 0.0f, 0.0f, 0.35f, 0.0f, 0.0f},         /* Tape: its own sweep, below */
    {L_SINE, 0, {0, 0}, 0.15f, 4.32f, 2.0f, -0.92f, 0.0f, 0.0f},      /* Metal: centre 0.15 .. 3 ms */
};

/* Where the sweep is for channel c at the end of this block, -1 .. 1. phase = that channel's oscillator. */
static float sweep(struct ins_state *s, int c, int shape, uint32_t phase, uint32_t before, float rate_hz, int n)
{
    float v;
    switch (shape) {
    case L_TRI:
        return tri(phase);
    case L_LOW:                              /* a triangle bent so it spends longer at the bottom */
        v = tri(phase);
        return v - 0.35f * (1.0f - v * v);
    case L_EASE:                             /* a sine pushed toward its ends: the reel slows as it turns round */
        v = sine(phase);
        return v * (1.5f - 0.5f * v * v);
    case L_LAMP: {                           /* a bulb: brightens quickly, cools slowly */
        float want = 0.5f + 0.5f * sine(phase), t = (float)n / FS;
        float k = t * (want > s->lamp[c] ? 60.0f : 14.0f) * (0.4f + rate_hz * 0.25f);
        s->lamp[c] += clampf(k, 0.0f, 1.0f) * (want - s->lamp[c]);
        return 2.0f * s->lamp[c] * s->lamp[c] - 1.0f;
    }
    case L_STEPS: {                          /* a new random value four times a cycle, reached in about 4 ms */
        if ((phase >> 30) != (before >> 30) || !s->primed)
            s->held[c] = rnd(&s->rng);
        float k = (float)n * (1.0f / (0.004f * FS));
        s->glide[c] += clampf(k, 0.0f, 1.0f) * (s->held[c] - s->glide[c]);
        return s->glide[c];
    }
    default:
        return sine(phase);
    }
}

/* One channel's samples through the stages. Inlined with constant stages / freqs / grit for each model, so the
   stage memories and coefficients sit in registers for the block instead of being loaded and stored every sample
   (2.5: the same operations in the same order, so every sample is the same as before; test_insert.py). */
static inline __attribute__((always_inline)) float ph_run(float *x, int n, float *zs, float loop, const float *a0,
                                                          const float *da0, const int stages, const int freqs,
                                                          const int grit, float fb, float dry, float wet)
{
    float z[INS_STAGES], a[4], da[4];
#pragma GCC unroll 12
    for (int k = 0; k < stages; k++)
        z[k] = zs[k];
#pragma GCC unroll 4
    for (int k = 0; k < freqs; k++) {
        a[k] = a0[k];
        da[k] = da0[k];
    }
    for (int i = 0; i < n; i++) {
        float in = x[i], v = in + fb * loop;
        if (grit)
            v = sat(v * 1.3f) * (1.0f / 1.3f);
#pragma GCC unroll 4
        for (int k = 0; k < freqs; k++)
            a[k] += da[k];
#pragma GCC unroll 12
        for (int k = 0; k < stages; k++) {
            float ak = a[k & (freqs - 1)], y = ak * v + z[k];
            z[k] = v - ak * y;
            v = y;
        }
        loop = sat(v);
        x[i] = dry * in + wet * v;
    }
#pragma GCC unroll 12
    for (int k = 0; k < stages; k++)
        zs[k] = z[k];
    return loop;
}

static void phaser(struct ins_state *s, const struct ph_model *m, float **ch, int n, const float lfo[2], float dry,
                   float wet)
{
    float centre = 150.0f * exp2_f(4.5f * s->manual), fb = s->fb * m->fb, inv_n = 1.0f / (float)n;
    /* Vibe: its lowest stage sits near 20 Hz and turns everything above it over, so the wet path goes in upside
       down: the bass stays in phase with the dry signal and the moving cancellation is in the mids */
    if (m->spread) {
        wet = -wet;
        fb = -fb;
    }
    int freqs = m->spread ? 4 : 1;
    for (int c = 0; c < 2; c++) {
        float *x = ch[c];
        if (!x)
            continue;
        float a[4], da[4];
        for (int k = 0; k < freqs; k++) {
            float f = centre * exp2_f(m->octaves * s->depth * lfo[c]) * (m->spread ? vibe_ratio[k] : 1.0f);
            float t = PI_F * clampf(f, 20.0f, 10000.0f) / FS;
            t = t * (15.0f - t * t) / (15.0f - 6.0f * t * t);                /* tan */
            float to = (t - 1.0f) / (t + 1.0f);
            a[k] = s->primed ? s->cur[c][k] : to;
            da[k] = (to - a[k]) * inv_n;
            s->cur[c][k] = to;
        }
        float *z = s->ap[c], loop = s->loop[c];
        /* every model in ph_models, by what tells them apart (a new model needs its own line here) */
        if (m->spread)                                                        /* Vibe */
            loop = ph_run(x, n, z, loop, a, da, 4, 4, 0, fb, dry, wet);
        else if (m->grit)                                                     /* Ninety */
            loop = ph_run(x, n, z, loop, a, da, 4, 1, 1, fb, dry, wet);
        else if (m->stages == 12)                                             /* Deep */
            loop = ph_run(x, n, z, loop, a, da, 12, 1, 0, fb, dry, wet);
        else if (m->stages == 6)                                              /* Steps */
            loop = ph_run(x, n, z, loop, a, da, 6, 1, 0, fb, dry, wet);
        else                                                                  /* Pebble */
            loop = ph_run(x, n, z, loop, a, da, 4, 1, 0, fb, dry, wet);
        s->loop[c] = loop;
    }
}

/* One channel's samples through the delay line, with the two choices that hold for the whole block (the wet
   low-pass on or off, Tape's delayed dry path) made once instead of every sample (2.5: same operations, same
   order, so every sample is the same as before; test_insert.py). Returns the low-pass's state, which is also what
   feeds back. */
static inline __attribute__((always_inline)) float fl_run(float *x, int n, float *line, uint32_t w, float loop,
                                                          float tone, float d, float dd, float k, float fb, float dry,
                                                          float wet, const int filt, const int through)
{
    for (int i = 0; i < n; i++) {
        float in = x[i];
        line[w & (INS_LINE - 1)] = filt ? sat(in + fb * loop) : in + fb * sat(loop);
        d += dd;
        int whole = (int)d;
        float frac = d - (float)whole;
        float y0 = line[(w - (uint32_t)whole) & (INS_LINE - 1)], y1 = line[(w - (uint32_t)whole - 1u) & (INS_LINE - 1)];
        float y = y0 + frac * (y1 - y0);
        tone += k * (y - tone);
        loop = tone;
        float direct = through ? line[(w - 192u) & (INS_LINE - 1)] : in;
        x[i] = dry * direct + wet * tone;
        w++;
    }
    return tone;
}

static void flanger(struct ins_state *s, const struct fl_model *m, float **ch, int n, const float lfo[2], float dry,
                    float wet)
{
    float inv_n = 1.0f / (float)n, fb = s->fb * m->fb;
    float base = m->min_ms * exp2_f(m->manual_oct * s->manual);     /* Manual: the delay the sweep is centred on */
    uint32_t w0 = s->w;
    for (int c = 0; c < 2; c++) {
        float *x = ch[c];
        if (!x)
            continue;
        float ms = m->through ? 4.0f * (1.0f + s->depth * lfo[c]) + (s->manual - 0.5f) * 3.0f
                              : base * exp2_f(m->octaves * s->depth * lfo[c]);
        float to = clampf(ms * (FS / 1000.0f), 1.0f, (float)(INS_LINE - 4));
        float d = s->primed ? s->cur[c][0] : to, dd = (to - d) * inv_n;
        s->cur[c][0] = to;
        /* the wet path's low-pass: fixed, or closing as the delay grows (a bucket brigade's clock) */
        float hz = m->tone > 0.0f ? m->tone / (1.0f + m->track * ms * 0.35f) : 0.0f;
        float k = hz > 0.0f ? clampf(2.0f * PI_F * hz / FS, 0.0f, 1.0f) : 1.0f;
        float *line = s->line[c], tone;
        if (hz > 0.0f)                                       /* Electra, Jet */
            tone = m->through ? fl_run(x, n, line, w0, s->loop[c], s->tone[c], d, dd, k, fb, dry, wet, 1, 1)
                              : fl_run(x, n, line, w0, s->loop[c], s->tone[c], d, dd, k, fb, dry, wet, 1, 0);
        else                                                 /* Tape, Metal */
            tone = m->through ? fl_run(x, n, line, w0, s->loop[c], s->tone[c], d, dd, k, fb, dry, wet, 0, 1)
                              : fl_run(x, n, line, w0, s->loop[c], s->tone[c], d, dd, k, fb, dry, wet, 0, 0);
        s->loop[c] = tone;                                   /* n > 0 here (ins_render): the last sample's */
        s->tone[c] = tone;
    }
    s->w = w0 + (uint32_t)n;
}

static void gate(struct ins_state *s, const struct ins_set *p, float **ch, int n)
{
    /* the knobs, worked out once a block */
    float thresh = exp2_f(-11.0f * (1.0f - clampf(p->thresh, 0.0f, 1.0f)));     /* full scale down to about -66 dB */
    float att_ms = 0.1f * exp2_f(11.0f * clampf(p->attack, 0.0f, 1.0f));        /* 0.1 .. 205 ms */
    float rel_ms = 2.0f * exp2_f(9.97f * clampf(p->release, 0.0f, 1.0f));       /* 2 ms .. 2 s */
    float hold_ms = 500.0f * clampf(p->hold, 0.0f, 1.0f);
    float floor_g = clampf(p->floor, 0.0f, 1.0f);
    float mix = clampf(p->mix, 0.0f, 1.0f);
    /* one-pole per sample: about 63 % of the way in the stated time */
    float ka = clampf(1000.0f / (att_ms * FS), 0.0f, 1.0f);
    float kr = clampf(1000.0f / (rel_ms * FS), 0.0f, 1.0f);
    float per_sample_ms = 1000.0f / FS;
    float env = s->env, g = s->gain, hold_left = s->hold_left;
    int open = s->open;

    for (int i = 0; i < n; i++) {
        float a = ch[0][i] < 0.0f ? -ch[0][i] : ch[0][i];
        if (ch[1]) {
            float b = ch[1][i] < 0.0f ? -ch[1][i] : ch[1][i];
            if (b > a)
                a = b;
        }
        env = a > env ? a : env + 0.004f * (a - env);        /* rises at once, falls back over about 5 ms, so the
                                                                gate can actually shut on a quick drop */
        if (env >= thresh) {
            open = 1;
            hold_left = hold_ms;
        } else if (open) {
            hold_left -= per_sample_ms;
            if (hold_left <= 0.0f)
                open = 0;
        }
        float target = open ? 1.0f : floor_g;
        g += (target > g ? ka : kr) * (target - g);
        float gain = 1.0f - mix + mix * g;                   /* Mix blends the ungated pad back in */
        ch[0][i] *= gain;
        if (ch[1])
            ch[1][i] *= gain;
    }
    s->env = env;
    s->gain = g;
    s->hold_left = hold_left;
    s->open = (uint8_t)open;
}

/* One block of the effect p describes, on its state s: 2.5's ins_render, unchanged and on its own, so it compiles to
   the same code at the same cost (test_insfast.py). ins_render's steady path and both halves of a switch call it. */
static __attribute__((noinline)) void run_fx(struct ins_state *s, const struct ins_set *p, float *l, float *r, int n)
{
    if (n <= 0 || p->type == INS_OFF || p->type >= INS_TYPES)
        return;
    if (p->type == INS_TRANS) {                              /* transient.c: its own state, no delay line */
        ts_block(&s->ts, &p->ts, l, r, n);
        s->primed = 1;
        return;
    }
    if (p->type == INS_GATE) {                               /* no oscillator, no delay line, no smoothed knobs */
        float *gch[2] = {l, r};
        gate(s, p, gch, n);
        s->primed = 1;
        return;
    }
    if (!s->primed) {
        s->depth = p->depth;
        s->manual = p->manual;
        s->fb = p->fb;
        s->mix = p->mix;
        s->rng = 0x1f0c0de5u;
    } else {
        s->depth += 0.3f * (p->depth - s->depth);
        s->manual += 0.3f * (p->manual - s->manual);
        s->fb += 0.3f * (p->fb - s->fb);
        s->mix += 0.3f * (p->mix - s->mix);
    }
    float hz = 0.03f * exp2_f(8.5f * clampf(p->rate, 0.0f, 1.0f));
    uint32_t before = s->phase, offset = (uint32_t)(clampf(p->spread, 0.0f, 1.0f) * 2147483648.0f);
    s->phase += (uint32_t)(hz * (4294967296.0f / FS) * (float)n);

    int shape = p->type == INS_PHASER ? ph_models[p->model < PH_MODELS ? p->model : 0].lfo
                                      : fl_models[p->model < FL_MODELS ? p->model : 0].lfo;
    float lfo[2];
    lfo[0] = sweep(s, 0, shape, s->phase, before, hz, n);
    lfo[1] = offset ? sweep(s, 1, shape, s->phase + offset, before + offset, hz, n) : lfo[0];

    /* Mix: both paths at full level in the middle, one fading out toward each end; 4.4 dB off there, which keeps a
       drum loop near its dry loudness on every model (host/render_insert.py prints it) */
    float m = clampf(s->mix, 0.0f, 1.0f), edge = m < 0.5f ? 2.0f * m : 2.0f * (1.0f - m);
    float level = 1.0f - 0.4f * edge, dry = (m < 0.5f ? 1.0f : edge) * level, wet = (m < 0.5f ? edge : 1.0f) * level;

    float *ch[2] = {l, r};
    if (p->type == INS_PHASER)
        phaser(s, &ph_models[p->model < PH_MODELS ? p->model : 0], ch, n, lfo, dry, wet);
    else
        flanger(s, &fl_models[p->model < FL_MODELS ? p->model : 0], ch, n, lfo, dry, wet);
    s->primed = 1;
}

/*
 * THE SWITCH (2.6). Up to 2.5 a change of type or model zeroed the state in bank 1 (insert.c) and the new effect
 * started cold in the next block: a step of 10-30x the signal's own at every switch, the Gate starting shut (a 1 ms
 * cut with its default Attack, the whole Attack with a long one) and the Transient reading its first block as a hit
 * (+7 dB for a millisecond). Now, in the block of the change:
 *   1. what ran (if anything) plays its last block into the scratch, on a copy of the input, with its own state and
 *      settings (its type and model are the state's; Mix is the one it was using);
 *   2. the state is cleared for what runs, which starts settled: the Gate open (it closes by its own Release if the
 *      pad is below Thresh), the Transient primed from the input (transient.c);
 *   3. what runs (if anything) plays the block in place, then the block is faded from the scratch to it over an
 *      S-curve, (t t)(3 - 2t), the filter's switch weight (filter_dsp.c).
 * Off on either side is the dry input. What runs gets exactly the input and the clean state the old reset gave it
 * (the Gate's and the Transient's starting values aside). A block with no change runs run_fx alone: the bytes of 2.5.
 * Only a switch an EDIT made while the pad sounded is faded (insedit.c sets fade / edit_at; the pad renders within
 * INS_LIVE_BLOCKS of it): any other switch (a project load, the first note after one, an edit while the pad was
 * quiet, whose next note then starts from silence) is 2.5's clean start to the bit, so a note's onset keeps its Gate
 * attack and its Transient hit. Without the scratch (no master block) a switch is the clean start too. The
 * Transient's Model is a switch as well while its followers belong to a model (TS_MAGIC).
 */
#if defined(__ARM_ARCH_7EM__)
/* the unit: the filter's switch scratch (filter.h XF_OFFSET, 2 x 512 floats in master.c's block). Only ever used
   inside one call: filter_dsp.c's filt_block (the voices) and this run one after the other on the audio task. */
#define PRISM_MEM   (*(volatile uint32_t *)0x38800f70u)      /* master.c's block, as fx34.c finds it */
#define PRISM_CHECK (*(volatile uint32_t *)0x38800f74u)
#define PRISM_KEY   0x5052534du
#define RCC_AHB4ENR (*(volatile uint32_t *)0x580244e0u)      /* bit 28: the backup SRAM's clock (master_block sets it) */
#define INS_AT      (0x56800u + 0xb000u)                     /* insert.c's bank */
#define XF_AT       (0x56800u + 0x3d100u)                    /* filter.h XF_OFFSET */
_Static_assert(2 * INS_XF_FRAMES * 4 == 0x1000, "filter.h's XF_FRAMES (512) x 2 floats");
static inline __attribute__((always_inline)) float *ins_scratch(const struct ins_state *s)
{
    if (!(RCC_AHB4ENR & (1u << 28)))
        return 0;
    uint32_t m = PRISM_MEM, a = (uint32_t)s;
    if ((m ^ PRISM_KEY) != PRISM_CHECK || m < 0xc0000000u || m > 0xc4000000u - XF_AT - 0x1000u)
        return 0;
    return a >= m + INS_AT && a < m + INS_AT + 0x21800u ? (float *)(m + XF_AT) : 0;   /* a pad's state: the bank */
}
/* the switch was an edit's, made while the pad sounded (insedit.c marks it): fade it */
static int ins_live(const struct ins_state *s)
{
    return s->fade && (uint16_t)((uint16_t)INS_AUDIO_BLOCKS - s->edit_at) <= INS_LIVE_BLOCKS;
}
#else
static float host_xf[2 * INS_XF_FRAMES];                    /* the Mac build (host/render_insert.py) */
static inline __attribute__((always_inline)) float *ins_scratch(const struct ins_state *s)
{
    (void)s;
    return host_xf;
}
static int ins_live(const struct ins_state *s)              /* no edits there: every switch is a clean start */
{
    (void)s;
    return 0;
}
#endif

/* A Flanger's first block after a switch: its line is empty, so the delayed copy (and Tape's delayed dry path) would
   start on a step d frames in, after the switch's fade is over. So what goes into the line is faded in across the
   block: run_fx is handed the input under a ramp, and the direct dry path (Electra, Jet, Metal: the input itself) is
   given the rest back after it. d, dr: room for that rest (the scratch's spare halves). run_fx stays as it is. */
static void flanger_first(struct ins_state *s, const struct ins_set *p, float *l, float *r, int n, float *d, float *dr)
{
    const float gk = 1.0f / (float)n;
    float g = 0.0f;
    for (int i = 0; i < n; i++) {
        g += gk;
        float a = l[i] * g;
        d[i] = l[i] - a;
        l[i] = a;
        if (r) {
            float b = r[i] * g;
            dr[i] = r[i] - b;
            r[i] = b;
        }
    }
    run_fx(s, p, l, r, n);
    if (fl_models[p->model < FL_MODELS ? p->model : 0].through)
        return;                                              /* Tape: its dry path is the line's too */
    float m = clampf(s->mix, 0.0f, 1.0f), edge = m < 0.5f ? 2.0f * m : 2.0f * (1.0f - m);   /* run_fx's dry gain */
    float dry = (m < 0.5f ? 1.0f : edge) * (1.0f - 0.4f * edge);
    for (int i = 0; i < n; i++) {
        l[i] += dry * d[i];
        if (r)
            r[i] += dry * dr[i];
    }
}

typedef uint32_t __attribute__((may_alias)) word_t;         /* a state / settings word (no memset / memcpy in bank 2) */
_Static_assert(__builtin_offsetof(struct ins_state, fade) == 3 && __builtin_offsetof(struct ins_state, edit_at) == 54 &&
               __builtin_offsetof(struct ins_state, ts) == 216 && sizeof(struct ins_state) == 8444,
               "insedit.c and the tests find these here");

static __attribute__((noinline)) void ins_switch(struct ins_state *s, const struct ins_set *p, float *l, float *r,
                                                  int n, unsigned type, unsigned ran);

void ins_render(struct ins_state *s, const struct ins_set *p, float *l, float *r, int n)
{
    if (n <= 0)
        return;
    const unsigned type = p->type < INS_TYPES ? p->type : INS_OFF, ran = s->type;
    if (type == ran) {
        if (type == INS_OFF) {
            if (p->model)                                    /* a fade-out mark with nothing to fade (insedit.c) */
                ((struct ins_set *)p)->model = 0;
            return;
        }
        if (s->model == p->model) {
            if (type != INS_TRANS || !s->fade) {
                run_fx(s, p, l, r, n);                       /* no change: the steady path */
                return;
            }
            /* a Transient an edit touched: its Model changed under live followers (a switch), or not (ts_block
               re-reads a Model changed with no edit, as before; the mark is dropped once the edit is old) */
            if (s->ts.magic != TS_MAGIC || s->ts.model == (p->ts.model < TS_MODELS ? p->ts.model : TS_DIFFER) ||
                !ins_live(s)) {
                if (!ins_live(s))
                    s->fade = 0;
                run_fx(s, p, l, r, n);
                return;
            }
        }
    }
    ins_switch(s, p, l, r, n, type, ran);
}

#if defined(__ARM_ARCH_7EM__)
/* INS_WIDEN, a Phaser or a Flanger: the right side has just been made the left one's double (insedit.c in_prime), but its sweep
   is elsewhere (Spread). Sweeping there over the block is a chirp, being there at once a step, now and again a delay later. So
   the left side goes first, as on any block, then the right one over the same frames, the first by fours: four in which it gets
   there unheard, then what it gives and what it puts in its line are faded in from the left side's */
#define INS_EASE 36
static __attribute__((noinline)) void ins_widen(struct ins_state *s, const struct ins_set *p, float *l, float *r, int n)
{
    enum { W = __builtin_offsetof(struct ins_state, cur) / 4 };       /* what both sides share */
    word_t was[W], now[W], *w = (word_t *)s;
#pragma GCC unroll 1
    for (unsigned i = 0; i < W; i++)
        was[i] = w[i];
    run_fx(s, p, l, 0, n);
#pragma GCC unroll 1
    for (unsigned i = 0; i < W; i++) {
        now[i] = w[i];
        w[i] = was[i];
    }
    for (int i = 0; i < INS_EASE; i++) {
        if (!(i & 3))
            run_fx(s, p, 0, r + i, 4);
        const float t = i < 4 ? 0.0f : (float)(i - 3) * (1.0f / (INS_EASE - 4)), k = t * t * (3.0f - 2.0f * t);
        const unsigned at = (s->w - 4u + ((unsigned)i & 3u)) & (INS_LINE - 1);
        r[i] = l[i] + (r[i] - l[i]) * k;
        if (p->type == INS_FLANGER)
            s->line[1][at] = s->line[0][at] + (s->line[1][at] - s->line[0][at]) * k;
    }
    run_fx(s, p, 0, r + INS_EASE, n - INS_EASE);
#pragma GCC unroll 1
    for (unsigned i = 0; i < W; i++)
        w[i] = now[i];
}

/* insert.h INS_NARROW .. INS_WIDEN: a pad's live input (insedit.c in_two, in_last) */
#define INS_CHANNELS (INS_NARROW | INS_ONCE | INS_COPY | INS_JOIN)
_Static_assert(!((INS_CHANNELS | PFX_TYPE) & 7u) && INS_TYPES <= 8, "a type's own bits");
static __attribute__((noinline)) void ins_channels(struct ins_state *s, const struct ins_set *p, float *l, float *r, int n)
{
    unsigned ran = s->type;
    const float *dry = 0;
    const int quick = (ran & INS_START) == INS_START && n > INS_EASE;
    s->type &= (uint8_t)~INS_CHANNELS;
    if (ran & INS_ONCE) {
        if (!s->late)
            return;
        s->late = 0;
        dry = ins_scratch(s);
    }
    if (quick && (ran & INS_COPY) && r && s->type == p->type && s->model == p->model) {
        ins_widen(s, p, l, r, n);
        ran = 0;
    } else
        ins_render(s, p, l, r, n);
    const float step = quick ? 1.0f / INS_EASE : 1.0f / (float)n;
    float t = 0.0f;
    if (r && (ran & (INS_NARROW | INS_COPY | INS_JOIN)))
        for (int i = 0; i < (quick ? INS_EASE : n); i++) {         /* the switch's own curve (switch_to) */
            t += step;
            const float w = (ran & INS_COPY) && !quick ? 0.0f : t * t * (3.0f - 2.0f * t);
            r[i] = l[i] + (r[i] - l[i]) * ((ran & INS_NARROW) && !quick ? 1.0f - w : w);
        }
    for (int i = 0; dry && i < n; i++) {
        l[i] += dry[i];
        if (r)
            r[i] += dry[INS_XF_FRAMES + i];
    }
}

/* A pad with a filter / delay of its own (padfx_dsp.c): its insert, as on a pad without, then those. The marks are off
   meanwhile, but the one that says so on an Off pad with nothing to fade */
#define PFX_MARKS (PFX_TYPE | (uint32_t)PFX_FADE << 24)
_Static_assert(__builtin_offsetof(struct ins_state, type) == 0 && __builtin_offsetof(struct ins_state, fade) == 3, "PFX_MARKS");

/* the insert, with these marks off (they are in `was`, the state's first word: its bytes type and fade at once) */
static inline __attribute__((always_inline)) void ins_without(word_t marks, word_t was, struct ins_state *s, const struct ins_set *p,
                                                              float *l, float *r, int n)
{
    const int own = p->type == INS_OFF && p->model;
    word_t *mark = (word_t *)s;
    *mark = was & ~marks;
    ins_render(s, p, l, r, n);
    *mark |= marks;
    if (own)
        ((struct ins_set *)p)->model = PFX_MODEL;
}

/* 2.13: a pad that a script hears (scr_sound.c) has a buffer of its own by the same marks and one more, SCR_FADE: its sound is
   given to the script first. PFX_FADE still says that it has the filter / delay */
#define SCR_MARK ((word_t)SCR_FADE << 24)
#define RAN_MARKS 0xff0000ffu                                /* the whole of the two bytes */
static __attribute__((noinline)) void ins_heard(struct ins_state *s, const struct ins_set *p, float *l, float *r, int n)
{
    const word_t was = *(const word_t *)s;
    const int pfx = (s->fade & PFX_FADE) != 0;
    scr_tap(p, l, r, n);
    if (!(was & RAN_MARKS & ~(PFX_TYPE | SCR_MARK)) && p->type == INS_OFF)
        return;                                              /* no insert, nothing that fades: the sound stays as it is */
    if (pfx && (p->input & 3u) && pfx_ran(p))
        return;                                              /* (as in ins_marked) */
    ins_without(was & (PFX_MARKS | SCR_MARK), was, s, p, l, r, n);
    if (pfx)
        pfx_run(p, l, r, n);
}

static __attribute__((noipa, used)) void ins_marked(struct ins_state *s, const struct ins_set *p, float *l, float *r, int n)
{
    const word_t was = *(const word_t *)s;
    if (!(was & PFX_TYPE)) {
        ins_channels(s, p, l, r, n);
        return;
    }
    if (__builtin_expect((was & SCR_MARK) != 0, 0)) {
        ins_heard(s, p, l, r, n);
        return;
    }
    if ((p->input & 3u) && pfx_ran(p))
        return;                                              /* the pad's other part, with the same live input: insedit.c left it out */
    ins_without(PFX_MARKS, was, s, p, l, r, n);
    pfx_run(p, l, r, n);
}
#endif

/* what ran is not what the pad has now: a switch, or a pad of padfx_dsp.c's (its type has PFX_TYPE), or In 1+2's (INS_CHANNELS) */
static __attribute__((noipa, used)) void switch_to(struct ins_state *s, const struct ins_set *p, float *l, float *r, int n,
                                                 unsigned type, unsigned ran);
#if defined(__ARM_ARCH_7EM__)
/* (by hand: n, type and ran stay where the caller put them, sp + 0, 4, 8, and are both functions' own) */
static __attribute__((naked, noinline)) void ins_switch(struct ins_state *, const struct ins_set *, float *, float *, int, unsigned, unsigned)
{
    _Static_assert((PFX_TYPE | INS_CHANNELS) == 0xf8, "ins_switch");
    __asm__("ldr ip, [sp, #8]\n\ttst ip, #0xf8\n\tbeq.w switch_to\n\tb.w ins_marked");
}
#else
static void ins_switch(struct ins_state *s, const struct ins_set *p, float *l, float *r, int n, unsigned type, unsigned ran)
{
    switch_to(s, p, l, r, n, type, ran);
}
#endif

/* the switch (above), apart: the steady path keeps a small frame on the audio task's stack */
static void switch_to(struct ins_state *s, const struct ins_set *p, float *l, float *r, int n, unsigned type,
                      unsigned ran)
{
    const int live = ins_live(s);                            /* else: 2.5's clean start, to the bit */
    float *x = live && n <= INS_XF_FRAMES ? ins_scratch(s) : 0, *xr = 0;
    if (x) {                                                 /* 1. what ran, into the scratch (Off: the dry input) */
        xr = r ? x + INS_XF_FRAMES : 0;
#pragma GCC unroll 4
        for (int i = 0; i < n; i++)
            x[i] = l[i];
#pragma GCC unroll 4
        for (int i = 0; r && i < n; i++)
            xr[i] = r[i];
        if (ran != INS_OFF) {
            struct ins_set o;                                /* its settings: the pad's, with its own type / model */
            const word_t *from = (const word_t *)p;
            word_t *to = (word_t *)&o;
            for (unsigned i = 0; i < sizeof o / 4; i++)
                to[i] = from[i];
            o.type = (uint8_t)ran;
            o.model = s->model;
            o.ts.model = s->ts.model;
            o.mix = ran == INS_GATE ? 1.0f : type == INS_GATE ? s->mix : p->mix;   /* insert.c: the Gate's is 1, and it
                                                                                 is the Gate's that p holds now */
            run_fx(s, &o, x, xr, n);
        }
    }
    s->fade = 0;
    if (type != INS_OFF) {                                   /* 2. a clean state for what runs */
        word_t *w = (word_t *)s;
#pragma GCC unroll 8
        for (unsigned i = 0; i < sizeof *s / 4; i++)
            w[i] = 0;
        s->model = p->model;
        if (!live)
            ;                                                /* (2.5: from rest) */
        else if (type == INS_GATE) {
            s->gain = 1.0f;                                  /* open: shut only by the pad going quiet */
            s->open = 1;
        } else if (type == INS_TRANS)
            s->ts.magic = TS_PRIME;                          /* primed from this block (transient.c) */
    }
    s->type = (uint8_t)type;
    if (type == INS_OFF && p->model)
        ((struct ins_set *)p)->model = 0;                   /* the fade-out mark: an Off pad's word is 0 again */
    if (type == INS_FLANGER && x && n <= INS_XF_FRAMES / 2)
        flanger_first(s, p, l, r, n, x + INS_XF_FRAMES / 2, xr ? xr + INS_XF_FRAMES / 2 : 0);
    else if (type != INS_OFF)
        run_fx(s, p, l, r, n);                               /* 3. what runs, in place (to Off: l / r stay dry) */
    if (!x)
        return;
    const float step = 1.0f / (float)n;                      /* then from the scratch to it */
    float t = 0.0f;
    for (int i = 0; i < n; i++) {
        t += step;
        float w = t * t * (3.0f - 2.0f * t);
        l[i] = x[i] + w * (l[i] - x[i]);
        if (r)
            r[i] = xr[i] + w * (r[i] - xr[i]);
    }
}
