/*
 * Pad crunch + Mutable Instruments-style state-variable filter. Original 1010music Blackbox, firmware 3.1.9.
 *
 * Stock: every voice runs its pad filter once per audio block (FUN_080762d8): one RBJ biquad, 12 dB/oct, low-pass
 * when the Filter knob is left of centre and high-pass when right of it, bypassed at centre. This replaces that
 * call (both pad classes) with:
 *   1. Crunch: the pad's Interp list gains seven entries after Normal / HighQ (16k down to 2k:
 *      on the test unit 26k / 20k were inaudible on bright material and 12k was where it started to bite). Each holds the
 *      voice's output at a lower sample rate (zero-order hold, no anti-aliasing: the old-sampler sound) and rounds
 *      it to 12 bits, before the filter, so the filter can tame the grit.
 *   2. Filter: 24 dB/oct, two of the trapezoidal state-variable filters from Emilie Gillet's stmlib (dsp/filter.h,
 *      class Svf; MIT licence, Copyright 2014 Emilie Gillet) in series: the first at a fixed Butterworth Q, the second
 *      carrying the Res knob. Cutoff and resonance go through the stock curves, so the Filter and Res knobs keep
 *      their ranges. Drive rides on Res: below the default (noon) the filter is clean; from noon to full the input is
 *      pushed into a soft clipper (up to +12 dB) and the resonant integrator is soft-limited, so high resonance
 *      growls and saturates instead of only getting louder.
 * The DSP half; filter.c has the hooks, which call in here only when bank 2 is live (stock's own filter and readers run
 * without it). Moved out of filter.c in 3.3.y so it lives in flash bank 2 (build.sh BANK2_SRCS): leaf DSP, no calls out
 * of bank 2 except to stock firmware; master_block()'s pointer comes in as mem.
 * State lives in the stock filter object, in the part only the stock process function used.
 * Stock firmware treats the new Interp values as HighQ, so presets stay loadable there.
 */
#include <stdint.h>
#include "filters/filter.h"

#pragma GCC optimize("O2", "no-tree-loop-distribute-patterns")   /* per-sample loops run for every voice; no libc to call */

#define FN(addr) ((addr) | 1u)

typedef float (*curve_fn)(float x);
typedef float (*param_fn)(void *param);
typedef int (*buf_int_fn)(void *buf);
typedef int (*buf_chans_fn)(void *buf, float **left, float **right);

#define fw_cutoff_hz  ((curve_fn)FN(0x08060640))     /* knob 0..1 -> Hz */
#define fw_res_q      ((curve_fn)FN(0x080606c0))     /* Res 0..1 -> Q */
#define fw_param      ((param_fn)FN(0x0806fb30))     /* modulated parameter value */
#define fw_buf_silent ((buf_int_fn)FN(0x0804d8f4))
#define fw_buf_frames ((buf_int_fn)FN(0x0804d8e8))
#define fw_buf_chans  ((buf_chans_fn)FN(0x0804d944))

#define FS         48000.0f
#define PI_F       3.14159265f
#define OBJ_PARAMS 0x84          /* filter object -> its parameter block: Filter knob @+8, Res @+0x44 */

static const float crunch_rate[] = {16000.0f, 12000.0f, 10000.0f, 8000.0f, 6000.0f, 4000.0f, 2000.0f};
_Static_assert(sizeof crunch_rate / sizeof crunch_rate[0] == CRUNCHES, "filter.h: CRUNCHES");

/*
 * Machine modes: the old samplers' pitch path, not just their output rate.
 *   grid    the machine's sample rate. The voice reader (machine_read) plays the pad's sample as if it had been
 *           sampled at this rate: it reads the source only on that grid (after a 5-tap anti-alias FIR at 0.45 x grid),
 *           so pitching skips or doubles stored samples like the SP's carry-adder pitch logic, and the aliasing moves
 *           with the note. (A fixed-rate hold alone, the 16k..2k crunch, cannot do that.)
 *   hold    1: the DAC runs at the grid rate whatever the pitch (SP-1200, SP-12, MPC60): zero-order hold at grid
 *           after the voice.
 *   clocked 1: the S950, whose DAC clock IS the pitch (3.1.T, from its schematic and OS: s950.c). The reader
 *           clocks the stored samples out one by one with no interpolation, and the output stage is its 36 dB/oct
 *           low-pass, which follows the voice's clock (0.4 x) and tops out at 16 kHz. "S950" is the machine at its
 *           widest Audio bandwidth (19.2 kHz, 48 kHz samples), "S950 Lo" at 12.5 kHz (31.25 kHz samples): the
 *           lowest whose input filter the reader's five taps can still follow (host/check_s950.py).
 *   out     output stage, an RBJ low-pass {b0, b1, a1, a2} at 48 kHz (b2 = b0): SP-1200 12 kHz Q 1.25, SP-12
 *           12.5 kHz Q 1.2 (resonant: the steep-filter ring), MPC60 16 kHz Q 0.9.
 *   SP Raw  (3.1.n) SP1200 without the output filter, like the SP's unfiltered outputs 7-8: the hold's images and the
 *           pitched-down sizzle come straight through.
 * All 12-bit. The SP's SSM2044 outputs are the pad's own Filter knob (24 dB SVF with drive) after this.
 * Drive (3.1.n): in a machine mode the pad's Saturation knob is the converter input level instead of the warm saturation
 * (od.c stands aside for these pads): gain 1 + 7 d^2 (up to +18 dB) into a hard clip at the converter's full scale,
 * ahead of the hold and the 12 bits, then level back by 1 / (1 + 1.1 d^2): hitting the SP's inputs hot.
 * MPC60 is the least documented: 40 kHz 12-bit with the same skip/double pitch is a best guess.
 */
struct machine {
    float grid;
    uint8_t hold, clocked, raw;
    float fir[5];
    float out[4];
    float dac;                   /* the DAC's rate when it is not the grid (SP 45); 0 = the grid */
    float hold_at;               /* 3.3.k: where the converter's hold samples, in reader grid steps after the reader's
                                    phase at the voice's first frame (see hold_anchor). Grit depends on it by up to
                                    ~10 dB; these are the grittiest on average (his pick, 2026-10-17: "grittier is
                                    better"). Around 0.6 - 0.75 is the least grit. Back a machine off here. */
};
static const struct machine machines[] = {
    {26040.0f, 1, 0, 0, {0.00302f, 0.24563f, 0.5027f, 0.24563f, 0.00302f}, {0.357143f, 0.714286f, 0.0f, 0.428571f}, 0.0f, 0.45f},
    {27500.0f, 1, 0, 0, {-0.00396f, 0.24215f, 0.52363f, 0.24215f, -0.00396f}, {0.376262f, 0.752523f, 0.092392f, 0.412654f}, 0.0f, 0.45f},
    {48000.0f, 0, 1, 0, {-0.07796f, 0.18391f, 0.7881f, 0.18391f, -0.07796f}, {0.0f, 0.0f, 0.0f, 0.0f}, 0.0f, 0.0f}, /* S950 */
    {40000.0f, 1, 0, 0, {-0.03947f, 0.16746f, 0.74402f, 0.16746f, -0.03947f}, {0.506372f, 1.012744f, 0.675162f, 0.350325f}, 0.0f, 0.5f},
    {26040.0f, 1, 0, 1, {0.00302f, 0.24563f, 0.5027f, 0.24563f, 0.00302f}, {0.0f, 0.0f, 0.0f, 0.0f}, 0.0f, 0.45f}, /* SP Raw */
    {31250.0f, 0, 1, 0, {-0.06897f, 0.27256f, 0.59283f, 0.27256f, -0.06897f}, {0.0f, 0.0f, 0.0f, 0.0f}, 0.0f, 0.0f}, /* S950 Lo */
    /* SP 45 (3.1.X): the record sampled into an SP-1200 at 45 rpm and tuned back down to 33 1/3, per pad and
       without a new file. Sped up by 1.35 the sample is stored at 26.04 / 1.35 = 19.29 kHz of its own time (the
       reader's grid, with a five-tap input filter near 9 kHz); the machine then plays it 1.35 slower through its
       26.04 kHz converter (the hold) and its output filter, as on SP1200.
       3.2.b: moved here, beside the other machines (by request). A pad saved on one of the plain crunches 16k..2k
       before 3.2.b comes back one place down the list. */
    {26040.0f / 1.35f, 1, 0, 0, {0.05302f, 0.25399f, 0.38598f, 0.25399f, 0.05302f}, {0.357143f, 0.714286f, 0.0f, 0.428571f},
     26040.0f, 0.45f},
};
_Static_assert(sizeof machines / sizeof machines[0] == MACHINES, "filter.h: MACHINES");

static const struct machine *machine_for(unsigned interp)
{
    return interp >= FIRST_MACHINE && interp < FIRST_CRUNCH ? &machines[interp - FIRST_MACHINE] : 0;
}

struct fstate {                  /* at filter object +4..+0x48; the stock coefficient sets and states used to live here */
    uint32_t magic;
    float g, r, drive;           /* smoothed: SVF frequency coefficient, damping of the resonant stage, drive 0..1 */
    float s1[2][2], s2[2][2];    /* integrator states [stage][channel] */
    float phase, held[2];        /* crunch: hold phase and held sample per channel */
    uint32_t on;                 /* what ran last block: 0 off (Filter at 0), 1 low-pass, 2 high-pass (3.3.z);
                                    2.6: | ON_WAIT while its side swap waits a block, | ON_PRIO once the knob came
                                    back before it swapped: its next side swap does not wait */
    float next;                  /* 3.3.k: the source position the voice's next block should start at (hold_anchor) */
};
_Static_assert(sizeof(struct fstate) <= 0x44, "filter object +4..+0x48");
#define MAGIC 0x53564635u        /* "SVF5": bumped with the layout (3.3.z: `on` became the mode) */
#define R_BUTTERWORTH 1.84776f   /* 1 / 0.5412: first stage of a 4-pole Butterworth */
#define SMOOTH 0.33333f          /* per-block coefficient smoothing, as the stock filter */

/* tan(x) for 0 <= x < 1.45, Pade (3,2); 3% low at the top of the range, exact enough below. */
static float tan_approx(float x)
{
    float x2 = x * x;
    return x * (15.0f - x2) / (15.0f - 6.0f * x2);
}

static float quantize12(float x)
{
    float s = x * 2048.0f;
    int i = (int)(s + (s >= 0.0f ? 0.5f : -0.5f));
    return (float)i * (1.0f / 2048.0f);
}

/*
 * Output stage of a machine mode. State in the filter object at +0x60..+0x73, which only the stock process (replaced)
 * and its coefficient helper FUN_0807612c (called only from it) used; cleared with the filter's own state.
 *   rate  the voice's playback rate. Sample pads: written by voice_read_a (filter_thunk.S) on every read; the filter
 *         object is the voice + 0xa8 and the read comes first in the same function (FUN_08056fd0). Clip / slicer
 *         pads: written by clip_read; the filter object is that voice's object + 0x14c (clip_read_b).
 *   z     the SP / MPC60 low-pass; in an S950 mode z[0][0] holds the voice's slot in the S950 bank instead (a small
 *         integer: read back as a float it is as good as zero).
 */
struct ostate {
    float rate;
    union {
        float z[2][2];
        uint32_t slot;
    };
};

static void out_stage(uint8_t *obj, float **ch, int n, const float *c)
{
    struct ostate *o = (struct ostate *)(obj + 0x60);
    float b0 = c[0], b1 = c[1], a1 = c[2], a2 = c[3];
    for (int k = 0; k < 2; k++) {
        float *x = ch[k];
        if (!x)
            continue;
        float z1 = o->z[k][0], z2 = o->z[k][1];
        for (int i = 0; i < n; i++) {                       /* transposed direct form II */
            float in = x[i], y = b0 * in + z1;
            z1 = b1 * in - a1 * y + z2;
            z2 = b0 * in - a2 * y;
            x[i] = y;
        }
        o->z[k][0] = z1;
        o->z[k][1] = z2;
    }
}

/*
 * The S950's low-pass needs six values per channel, more than the filter object has spare: they live in SDRAM, in the
 * block master.c takes at boot (behind Prism's, the LFOs' and the USB ring), a slot per filter object that ever ran
 * an S950 mode. No block or no slot left = that voice goes without the low-pass.
 */
void s950_read(float grid, const float *fir, int32_t base, float sgn, float gain, float post, float rate,
               const float *src, int n_src, int pos, int *newpos, float *frac, float *dst, int n);
unsigned s950_filter_count(float clock, unsigned index);
void s950_filter(float *z, float **ch, int n, unsigned count);

#define S9_OFFSET (0x56800u + 0x7000u)
#define S9_SLOTS  256
#define S9_MAGIC  0x53393530u    /* "S950" */
struct s9_slot {
    const uint8_t *obj;
    float z[12];
};
struct s9_bank {
    uint32_t magic, used;
    struct s9_slot slot[S9_SLOTS];
};
_Static_assert(sizeof(struct s9_bank) <= 0x4000, "master.c's EXTRA_BYTES gives the bank 0x4000");

static float *s950_state(const uint8_t *obj, struct ostate *o, uint8_t *mem)
{
    if (!mem)
        return 0;
    struct s9_bank *b = (struct s9_bank *)(mem + S9_OFFSET);
    if (b->magic != S9_MAGIC) {
        b->used = 0;
        b->magic = S9_MAGIC;
    }
    uint32_t i = o->slot;
    if (i < b->used && b->slot[i].obj == obj)
        return b->slot[i].z;
    for (i = 0; i < b->used && b->slot[i].obj != obj; i++)   /* back from another mode, which used z as its own */
        ;
    if (i == b->used) {
        if (i >= S9_SLOTS)
            return 0;
        b->slot[i].obj = obj;
        b->used = i + 1;
    }
    for (int k = 0; k < 12; k++)
        b->slot[i].z[k] = 0.0f;
    o->slot = i;
    return b->slot[i].z;
}

/*
 * 3.3.k: the hold, anchored to the reader. A machine voice is read on the machine's grid (machine_read, anchored on the
 * sample) and then held by the converter (crunch, at the DAC's rate). Up to 3.3.j the hold's phase ran free in the
 * filter object, so each new note met the reader's grid at whatever offset the last one left: at the original pitch a
 * 128-frame block is 73 1/3 SP-12 steps, so one of three, and the grit between them differs by 7 dB (measured on his
 * unit: the same slice retriggered came out at -16 / -18 / -23 dB). Now the reader leaves its grid phase at the voice's
 * first frame here, and when a voice starts somewhere new (not where its last block ended) its hold starts at
 * machine.hold_at steps after that phase. Every hit of the same sound at the same pitch is then the same.
 * In SDRAM, between the S950 bank and SLICE_DIAG's block. Written by the voice's first read in a block (class A: the
 * voice reader's kernels; class B: the segment reader), taken by that voice's filter call, which comes next.
 */
struct hold_stash {
    const uint8_t *pad;
    uint32_t valid;              /* HS_VALID when written and not yet taken; anything else (boot garbage too) = empty */
    float gp0;                   /* reader grid position at the first frame, in steps */
    float at;                    /* source position of the first frame */
    float adv;                   /* source samples per output frame, signed */
};
#define HS_OFFSET (S9_OFFSET + 0x3700u)
#define HS_VALID  0x484f4c44u    /* "HOLD" */
_Static_assert(sizeof(struct s9_bank) <= 0x3700, "the hold stash sits behind the S950 bank");

static volatile struct hold_stash *hold_stash(uint8_t *mem)
{
    return mem ? (volatile struct hold_stash *)(mem + HS_OFFSET) : 0;
}

static inline float frac_f(float x)
{
    int i = (int)x;
    float f = x - (float)i;
    return f < 0.0f ? f + 1.0f : f;
}

static void crunch(struct fstate *st, float **ch, int n, float rate)
{
    float step = rate / FS, phase = st->phase;
    float held0 = st->held[0], held1 = st->held[1];
    for (int i = 0; i < n; i++) {
        phase += step;
        if (phase >= 1.0f) {
            phase -= 1.0f;
            held0 = quantize12(ch[0][i]);
            if (ch[1])
                held1 = quantize12(ch[1][i]);
        }
        ch[0][i] = held0;
        if (ch[1])
            ch[1][i] = held1;
    }
    st->phase = phase;
    st->held[0] = held0;
    st->held[1] = held1;
}

/*
 * Soft clip, unity gain at zero, flat at |x| = 1.5 t, ceiling t: t * (u - 4/27 u^3), u = x / t.
 * 2.5: spelled out as 2.4's compiler built it, so the fused loop below gives the very same bits: above the top the
 * polynomial was folded at compile time (two roundings, no multiply-add), at or below the bottom it ran (with one).
 * SEAL keeps the compiler from folding that one too.
 */
#define SEAL(v) __asm__("" : "+t"(v))
static inline __attribute__((always_inline)) float soft(float x, float inv_t, float t)
{
    float u = x * inv_t;
    if (u > 1.5f)
        return t * 1.5f * (1.0f - 0.148148f * 1.5f * 1.5f);
    u = u < -1.5f ? -1.5f : u;
    SEAL(u);
    return t * u * (1.0f - 0.148148f * u * u);
}

/*
 * The pad's Interp setting, read from the app's record of the pad (what the screen shows and presets save), not from
 * the engine's copy: the engine's pad reset (FUN_080596b0, the block that zeroes +0x550..+0x582) sets its copy back to
 * Normal, which in 3.1.d-f made the crunch drop out a moment after each change.
 * Engine pad id (pad +0x18) = bank << 16 | row << 8 | col; app pad record = app + 0x1840 + row * 0xf0 + col * 0x30
 * (FUN_08098d0c), searched with the stock store lookup FUN_08093e9c.
 */
typedef int (*setting_fn)(const void *store, unsigned param);
#define fw_setting ((setting_fn)FN(0x08093e9c))
#define APP_PADS   (0x24020088u + 0x1840u)

/*
 * 3.3.l: where Fidelity (0xf1) and Saturation (0xdb) sit in each pad's store, remembered. Every voice looks them up
 * several times per 128-frame chunk (the readers, the filter call, Saturation), and stock's lookup FUN_08093e9c walks
 * the store from the top: both are about 40 entries in, ~280 instructions a look, ~12 per frame per voice. The value
 * is still read live every time; only the position is remembered, and it is checked (the entry there must carry the
 * id) before it is trusted, so a stale or garbage table costs a search, never a wrong value. 20 pads x 2 = 40 bytes in
 * the SDRAM block, after the hold stash.
 */
#define PS_OFFSET (S9_OFFSET + 0x3720u)
_Static_assert(0x3720 + 40 <= 0x3800, "below SLICE_DIAG's block");

static unsigned pad_setting(const uint8_t *pad, unsigned param, uint8_t *mem)
{
    if (!pad)
        return 0;
    uint32_t id = *(const uint32_t *)(pad + 0x18);
    unsigned row = (id >> 8) & 0xff, col = id & 0xff;
    if (row >= 4 || col >= 5)
        return 0;
    const uint8_t *store = (const uint8_t *)(APP_PADS + row * 0xf0u + col * 0x30u);
    const uint8_t *ent = *(const uint8_t *const *)(store + 4);
    unsigned count = *(const uint16_t *)(store + 10);
    if (param != 0xf1 && param != 0xdb)
        mem = 0;
    if (!mem || !ent)
        return (unsigned)fw_setting(store, param);
    uint8_t *at = mem + PS_OFFSET + (row * 5 + col) * 2 + (param == 0xdb);
    unsigned i = *at;
    if (i < count && *(const uint16_t *)(ent + i * 8) == param)
        return *(const uint32_t *)(ent + i * 8 + 4);
    for (i = 0; i < count; i++)                  /* stock's walk (same entry layout: id at +0, value at +4) */
        if (*(const uint16_t *)(ent + i * 8) == param) {
            *at = (uint8_t)(i < 255 ? i : 255);
            return *(const uint32_t *)(ent + i * 8 + 4);
        }
    return 0;
}

static unsigned pad_interp(const uint8_t *pad, uint8_t *mem)
{
    return pad_setting(pad, 0xf1, mem);
}

/* Saturation into the converter: gain, hard clip at full scale, level back */
static void adc_drive(float **ch, int n, float d)
{
    float gain = 1.0f + 7.0f * d * d;
    /* level back: a hard-clipped loud loop at full drive (+18 dB) lands near its original RMS (0.48 x a full-scale
       square vs a 0.8 sine); quiet material that never reaches the ceiling comes out louder, as with a hot SP input */
    float post = 1.0f / (1.0f + 1.1f * d * d);
    for (int k = 0; k < 2; k++) {
        float *x = ch[k];
        if (!x)
            continue;
        for (int i = 0; i < n; i++) {
            float v = x[i] * gain;
            v = v > 1.0f ? 1.0f : v < -1.0f ? -1.0f : v;
            x[i] = v * post;
        }
    }
}

/* n floats from s to d (word-aligned buffers): four a pass, two at a load / store (no libc here) */
typedef uint64_t u64w __attribute__((may_alias, aligned(4)));
static inline void copy_block(float *d, const float *s, int n)
{
    int i = 0;
    for (; i + 4 <= n; i += 4) {
        u64w x = *(const u64w *)(s + i), y = *(const u64w *)(s + i + 2);
        *(u64w *)(d + i) = x;
        *(u64w *)(d + i + 2) = y;
    }
    for (; i < n; i++)
        d[i] = s[i];
}

/*
 * Drive, then the two state-variable stages (stmlib Svf::Process<FILTER_MODE_LOW_PASS / HIGH_PASS>, coefficients fixed
 * for the block), in place, with the smoothed coefficients in st. 2.5: one pass a sample through all three (up to 2.4 a
 * pass each, the sample stored and loaded again between them), the two channels side by side. Each sample sees the
 * very same float operations in the same order as 2.4's three passes, so the result is the same bit for bit
 * (test_filter.py: a digest taken on 2.4). SEAL keeps the compiler from fusing a stage's output into the next stage's
 * first multiply-add (one rounding fewer = a different result): in 2.4 the value went through memory there. It emits
 * nothing. The resonant stage's band-pass integrator is soft-limited while driven.
 */
#define FMA(a, b, c) __builtin_fmaf(a, b, c)   /* a b + c, one rounding: what 2.4's compiler made of these (it shares
                                                  the multiply instead when two of them sit side by side, as here) */
#define STAGE(X, S1, S2, G, RG, H, HPF, NEXT_S1)                                                                   \
    do {                                                                                                           \
        float hp = (X - RG * S1 - S2) * H;                                                                         \
        float bp = G * hp + S1;                                                                                    \
        S1 = NEXT_S1;                                                                                              \
        float lp = G * bp + S2;                                                                                    \
        S2 = G * bp + lp;                                                                                          \
        X = HPF ? hp : lp;                                                                                         \
    } while (0)

static inline __attribute__((always_inline)) float chain_c(float x, float g, float rg1, float h1, float rg2, float h2,
                                                            float pre, float inv, float limit, float *s, int drv, int hpf,
                                                            int clip)
{
    if (drv && clip) {
        x = soft(x * pre, 1.0f, 1.0f);
        SEAL(x);
    }
    STAGE(x, s[0], s[1], g, rg1, h1, hpf, g * hp + bp);
    SEAL(x);
    if (drv)
        STAGE(x, s[2], s[3], g, rg2, h2, hpf, soft(g * hp + bp, inv, limit));
    else
        STAGE(x, s[2], s[3], g, rg2, h2, hpf, g * hp + bp);
    return x;
}
#define chain(x, g, rg1, h1, rg2, h2, pre, inv, limit, s, drv, hpf) chain_c(x, g, rg1, h1, rg2, h2, pre, inv, limit, s, drv, hpf, 1)

/*
 * a, b: the two channels (b 0: one); sa, sb: each one's states, stage 1 s1 s2, stage 2 s1 s2.
 * 2.6: the kernels (filt_kern.inc, generated, bank 2): chain()'s float operations in its order, two frames a pass, the two
 * channels interleaved, the soft clip's ends a compare-and-select (vcmpe + vselgt keep chain()'s tests: u > 1.5 -> 1.5,
 * then u < -1.5 -> -1.5; a NaN fails both and stays NaN, +-inf clamps). So the very same bits (test_filter.py,
 * test_loops.py digests). Every run() block (one or two channels, clean or driven, low- or high-pass) and the switch
 * block's X_OUT (no fade) run them. 2.7: the switch block's X_IN and most of its X_SELF too, then fade_pass (run_x), in
 * place of 2.6's C loop with the fade inline; family v = 3 (x00d1: no clip, driven) is X_IN's when both filters clip
 * the input the same (shared). The very same bits (test_runx.py, test_loops.py, test_perf26.py digests).
 */
#include "filters/filt_kern.inc"
typedef void (*fk_fn)(float *src_a, float *src_b, int n, void *k);
struct fk { float c[12]; float s[8]; float *dst[2]; };
_Static_assert(sizeof(struct fk) == 88, "gen_fk2.py: dst at +80");
/* v: 0 = in place (clip as drv), 1 = src -> dst (clip as drv), 2 = clip + store back (drv), 3 = no clip (drv) */
static fk_fn fk_pick(int v, int drv, int hpf, int st)
{
    static const fk_fn t[4][2][2][2] = {   /* [v][drv][hpf][st] */
        {{{(fk_fn)fk_id0h0mo, (fk_fn)fk_id0h0st}, {(fk_fn)fk_id0h1mo, (fk_fn)fk_id0h1st}},
         {{(fk_fn)fk_id1h0mo, (fk_fn)fk_id1h0st}, {(fk_fn)fk_id1h1mo, (fk_fn)fk_id1h1st}}},
        {{{(fk_fn)fk_x00d0h0mo, (fk_fn)fk_x00d0h0st}, {(fk_fn)fk_x00d0h1mo, (fk_fn)fk_x00d0h1st}},
         {{(fk_fn)fk_x10d1h0mo, (fk_fn)fk_x10d1h0st}, {(fk_fn)fk_x10d1h1mo, (fk_fn)fk_x10d1h1st}}},
        {{{0, 0}, {0, 0}}, {{(fk_fn)fk_x11d1h0mo, (fk_fn)fk_x11d1h0st}, {(fk_fn)fk_x11d1h1mo, (fk_fn)fk_x11d1h1st}}},
        {{{0, 0}, {0, 0}}, {{(fk_fn)fk_x00d1h0mo, (fk_fn)fk_x00d1h0st}, {(fk_fn)fk_x00d1h1mo, (fk_fn)fk_x00d1h1st}}},
    };
    return t[v][drv][hpf][st];
}

static inline __attribute__((always_inline)) void kern(int v, float *a, float *b, float *da, float *db, int n, float g,
                                                        float r, float pre, float *sa, float *sb, int drv, int hpf,
                                                        float limit)
{
    float h1 = 1.0f / FMA(g, g, FMA(R_BUTTERWORTH, g, 1.0f)), rg1 = R_BUTTERWORTH + g;   /* 1 + r g + g g, as 2.4 */
    float h2 = 1.0f / FMA(g, g, FMA(r, g, 1.0f)), rg2 = r + g, inv = drv ? 1.0f / limit : 0.0f;
    if (n <= 0)
        return;
    struct fk k = {{pre, 1.5f, -1.5f, 0.148148f, rg1, h1, g, rg2, h2, inv, limit, 1.0f},
                   {sa[0], sa[1], sa[2], sa[3], 0, 0, 0, 0}, {da, db}};
    if (b)
        k.s[4] = sb[0], k.s[5] = sb[1], k.s[6] = sb[2], k.s[7] = sb[3];
    fk_pick(v, drv, hpf, b != 0)(a, b, n, &k);
    sa[0] = k.s[0], sa[1] = k.s[1], sa[2] = k.s[2], sa[3] = k.s[3];
    if (b)
        sb[0] = k.s[4], sb[1] = k.s[5], sb[2] = k.s[6], sb[3] = k.s[7];
}

static inline __attribute__((always_inline)) void fused(float *a, float *b, int n, float g, float r, float pre,
                                                         float *sa, float *sb, int drv, int hpf, float limit)
{
    kern(0, a, b, a, b, n, g, r, pre, sa, sb, drv, hpf, limit);
}

static void run(struct fstate *st, float **ch, int n, int hp)
{
    /* resonant stage ceiling: off below noon (clean, linear), from 4 down to 1 as drive rises */
    int drv = st->drive > 0.001f;
    float limit = drv ? FMA(-3.0f, st->drive, 4.0f) : 0.0f, pre = FMA(3.0f, st->drive, 1.0f);   /* 2.4's roundings */
    float *a = ch[0], *b = ch[1], s[2][4];
    for (int c = 0; c < 2; c++) {
        s[c][0] = st->s1[0][c];
        s[c][1] = st->s2[0][c];
        s[c][2] = st->s1[1][c];
        s[c][3] = st->s2[1][c];
    }
    float *sa = s[0], *sb = s[1];
    if (!a || a == b) {                                  /* one channel (or both on one buffer: in turn, as 2.4) */
        if (a)
            hp ? drv ? fused(a, 0, n, st->g, st->r, pre, sa, 0, 1, 1, limit) : fused(a, 0, n, st->g, st->r, pre, sa, 0, 0, 1, 0.0f)
               : drv ? fused(a, 0, n, st->g, st->r, pre, sa, 0, 1, 0, limit) : fused(a, 0, n, st->g, st->r, pre, sa, 0, 0, 0, 0.0f);
        a = b;
        b = 0;
        sa = sb;
    }
    if (a)
        hp ? drv ? fused(a, b, n, st->g, st->r, pre, sa, sb, 1, 1, limit) : fused(a, b, n, st->g, st->r, pre, sa, sb, 0, 1, 0.0f)
           : drv ? fused(a, b, n, st->g, st->r, pre, sa, sb, 1, 0, limit) : fused(a, b, n, st->g, st->r, pre, sa, sb, 0, 0, 0.0f);
    for (int c = 0; c < 2; c++) {
        st->s1[0][c] = s[c][0];
        st->s2[0][c] = s[c][1];
        st->s1[1][c] = s[c][2];
        st->s2[1][c] = s[c][3];
    }
}

/*
 * 2.6: the switch block (filt_block's crossfade, below) of a 128-frame block, in two passes instead of four. Up to 2.5
 * the block copied the dry signal to the scratch, ran what ran in place, ran what runs on the copy, then faded in a
 * fourth pass. Now what ran (if anything) writes into the scratch, and what runs takes ch, fades from the scratch (or,
 * off -> on, from its own input) and writes the result back. Per sample the very same float operations, so the very
 * same bits (test_filter.py):
 *  - the weight: 2.5's t += 1/128, (t t)(3 - 2t) is exact at every step (t = k / 128: k^2 (384 - 2k) / 2^21 fits a
 *    float), so a table holds the very same values (xw, folded at compile time);
 *  - a driven pair with the same drive (pre), both stages fed the very same soft-clipped input: what ran clips it once
 *    and leaves it in ch, what runs takes it from there (2.5 clipped the same values twice).
 * kind: X_OUT what ran, into o; X_IN what runs, faded from o; X_SELF what runs, faded from the dry input.
 */
#define XW_N 128
#define XW(k) ((float)((k) * (k)) * (1.0f / 16384.0f) * ((float)(384 - 2 * (k)) * (1.0f / 128.0f)))
#define XW8(k) XW(k), XW(k + 1), XW(k + 2), XW(k + 3), XW(k + 4), XW(k + 5), XW(k + 6), XW(k + 7)
static const float xw[XW_N] = {XW8(1), XW8(9), XW8(17), XW8(25), XW8(33), XW8(41), XW8(49), XW8(57), XW8(65), XW8(73),
                               XW8(81), XW8(89), XW8(97), XW8(105), XW8(113), XW8(121)};
#define X_OUT  0
#define X_IN   1
#define X_SELF 2
static inline __attribute__((always_inline)) float xfade(float y, float o, float w)
{
    SEAL(y);                                             /* 2.5 stored y and loaded it: keep it a rounded float */
    return FMA(y - o, w, o);                             /* a += w (da - a), as 2.5's fade loop: one multiply-add */
}

/* shared: X_OUT stores the clipped input back into a / b, X_IN starts from it (drv only). uk: X_OUT runs the kernel
   (run_xo). The C loop below is 2.5's, every kind: 2.6's run_x, now run_xs's for the X_SELF starts it runs (a clean
   high-pass); its X_IN / X_OUT arms are left as they were, so that run_xs compiles to 2.6's loops (test_runx.py) */
static inline __attribute__((always_inline)) void fused_x(float *a, float *b, float *oa, float *ob, float g, float r,
                                                           float pre, float *sa, float *sb, int drv, int hpf,
                                                           float limit, int kind, int shared, int z, int uk)
{
    if (uk && kind == X_OUT) {                           /* no fade: the kernel, into o (shared: the clipped input back) */
        kern(drv && shared ? 2 : 1, a, b, oa, ob, XW_N, g, r, pre, sa, sb, drv, hpf, limit);
        return;
    }
    int i0 = kind == X_SELF ? z : 0;                     /* only from off: X_OUT / X_IN always start at frame 0 */
    float h1 = 1.0f / FMA(g, g, FMA(R_BUTTERWORTH, g, 1.0f)), rg1 = R_BUTTERWORTH + g;
    float h2 = 1.0f / FMA(g, g, FMA(r, g, 1.0f)), rg2 = r + g, inv = drv ? 1.0f / limit : 0.0f;
    int clip = !shared;                                  /* shared: X_OUT clips below, once; X_IN takes that */
    float u[4] = {sa[0], sa[1], sa[2], sa[3]}, v[4];
    if (b) {
        v[0] = sb[0], v[1] = sb[1], v[2] = sb[2], v[3] = sb[3];
        for (int i = i0; i < XW_N; i++) {
            float x = a[i], y = b[i];
            if (shared && kind == X_OUT) {
                x = soft(x * pre, 1.0f, 1.0f);
                SEAL(x);
                y = soft(y * pre, 1.0f, 1.0f);
                SEAL(y);
                a[i] = x;
                b[i] = y;
            }
            float p = chain_c(x, g, rg1, h1, rg2, h2, pre, inv, limit, u, drv, hpf, clip);
            float q = chain_c(y, g, rg1, h1, rg2, h2, pre, inv, limit, v, drv, hpf, clip);
            if (kind == X_OUT) {
                oa[i] = p;
                ob[i] = q;
                continue;
            }
            float w = xw[i];
            a[i] = xfade(p, kind == X_SELF ? x : oa[i], w);
            b[i] = xfade(q, kind == X_SELF ? y : ob[i], w);
        }
        sb[0] = v[0], sb[1] = v[1], sb[2] = v[2], sb[3] = v[3];
    } else
        for (int i = i0; i < XW_N; i++) {
            float x = a[i];
            if (shared && kind == X_OUT) {
                x = soft(x * pre, 1.0f, 1.0f);
                SEAL(x);
                a[i] = x;
            }
            float p = chain_c(x, g, rg1, h1, rg2, h2, pre, inv, limit, u, drv, hpf, clip);
            if (kind == X_OUT) {
                oa[i] = p;
                continue;
            }
            a[i] = xfade(p, kind == X_SELF ? x : oa[i], xw[i]);
        }
    sa[0] = u[0], sa[1] = u[1], sa[2] = u[2], sa[3] = u[3];
}

#define FX(k, sh, zz) (hp ? drv ? fused_x(a, b, oa, ob, st->g, st->r, pre, sa, sb, 1, 1, limit, k, sh, zz, uk)        \
                            : fused_x(a, b, oa, ob, st->g, st->r, pre, sa, sb, 0, 1, 0.0f, k, 0, zz, uk)            \
                         : drv ? fused_x(a, b, oa, ob, st->g, st->r, pre, sa, sb, 1, 0, limit, k, sh, zz, uk)       \
                               : fused_x(a, b, oa, ob, st->g, st->r, pre, sa, sb, 0, 0, 0.0f, k, 0, zz, uk))

/* run(), for the switch block: 128 frames, ch[0] set and not ch[1] (filt_block checks); o = the scratch. X_SELF (from
   off, never shared) takes in shared its first frame z instead: the +0 lead-in before it is left as it is (filt_block) */
static inline __attribute__((always_inline)) void run_xk(struct fstate *st, float **ch, float **o, int hp, int kind,
                                                          int shared, int uk)
{
    int drv = st->drive > 0.001f;
    float limit = drv ? FMA(-3.0f, st->drive, 4.0f) : 0.0f, pre = FMA(3.0f, st->drive, 1.0f);
    float *a = ch[0], *b = ch[1], *oa = o[0], *ob = o[1], s[2][4];
    for (int c = 0; c < 2; c++) {
        s[c][0] = st->s1[0][c];
        s[c][1] = st->s2[0][c];
        s[c][2] = st->s1[1][c];
        s[c][3] = st->s2[1][c];
    }
    float *sa = s[0], *sb = s[1];
    if (kind == X_OUT)
        shared ? FX(X_OUT, 1, 0) : FX(X_OUT, 0, 0);
    else if (kind == X_IN)
        shared ? FX(X_IN, 1, 0) : FX(X_IN, 0, 0);
    else
        FX(X_SELF, 0, shared);                           /* shared = z here */
    for (int c = 0; c < 2; c++) {
        st->s1[0][c] = s[c][0];
        st->s2[0][c] = s[c][1];
        st->s1[1][c] = s[c][2];
        st->s2[1][c] = s[c][3];
    }
}

/* X_OUT (the kernels: no fade, they win) in a function of its own, so the kernel block (struct fk) stays out of run_x's
   frame and run_x (X_IN / X_SELF, the fade inline) is 2.5's code: no switch block costs more than before the kernels
   (test_loops.py, every switch case). Neither is inlined into filt_block. */
static __attribute__((noipa)) void run_xo(struct fstate *st, float **ch, float **o, int hp, int kind, int shared)
{
    (void)kind;                                          /* X_OUT: run_x's arguments, so filt_block's calls are as before */
    run_xk(st, ch, o, hp, X_OUT, shared, 1);
}

/* The switch block's fade, after its kernel: d[i] = FMA(p[i] - o[i], w[i], o[i]) over n frames (0 < n <= XW_N), w the
   weights of the block's last n frames: the fade's operations in their order (p the kernel's stored, rounded output).
   d = o (self: the dry input, faded to what runs) or p (what runs, in place, faded from what ran in o). Four frames a
   pass, then one at a time. A leaf without stack: r0-r3, r12 and s0-s11 only (test_runx.py). */
#define FADE_PASS(D, P, O) /* D: the pointer stored through (P or O), loaded without writeback */                        \
    __asm__ volatile("sub %[w], %[w], %[n], lsl #2\n\t"   /* the weights of the last n frames */                   \
                     "subs %[n], %[n], #4\n\t"                                                                    \
                     "blt 2f\n"                                                                                    \
                     "1:\n\t"                                                                                     \
                     "vldmia %[p]" P ", {s0-s3}\n\t"                                                               \
                     "vldmia %[o]" O ", {s4-s7}\n\t"                                                               \
                     "vldmia %[w]!, {s8-s11}\n\t"                                                                 \
                     "vsub.f32 s0, s0, s4\n\t"                                                                    \
                     "vsub.f32 s1, s1, s5\n\t"                                                                    \
                     "vsub.f32 s2, s2, s6\n\t"                                                                    \
                     "vsub.f32 s3, s3, s7\n\t"                                                                    \
                     "vfma.f32 s4, s0, s8\n\t"                                                                    \
                     "vfma.f32 s5, s1, s9\n\t"                                                                    \
                     "vfma.f32 s6, s2, s10\n\t"                                                                   \
                     "vfma.f32 s7, s3, s11\n\t"                                                                   \
                     "vstmia %[" D "]!, {s4-s7}\n\t"                                                              \
                     "subs %[n], %[n], #4\n\t"                                                                    \
                     "bge 1b\n"                                                                                    \
                     "2:\n\t"                                                                                     \
                     "adds %[n], %[n], #4\n\t"                                                                    \
                     "beq 4f\n"                                                                                    \
                     "3:\n\t"                                                                                     \
                     "vldmia %[p]" P ", {s0}\n\t"                                                                  \
                     "vldmia %[o]" O ", {s4}\n\t"                                                                  \
                     "vldmia %[w]!, {s8}\n\t"                                                                     \
                     "vsub.f32 s0, s0, s4\n\t"                                                                    \
                     "vfma.f32 s4, s0, s8\n\t"                                                                    \
                     "vstmia %[" D "]!, {s4}\n\t"                                                                 \
                     "subs %[n], %[n], #1\n\t"                                                                    \
                     "bne 3b\n"                                                                                    \
                     "4:\n"                                                                                        \
                     : [p] "+r"(p), [o] "+r"(o), [w] "+r"(w), [n] "+r"(n)                                           \
                     :                                                                                              \
                     : "s0", "s1", "s2", "s3", "s4", "s5", "s6", "s7", "s8", "s9", "s10", "s11", "memory", "cc")
static __attribute__((noinline)) void fade_pass(float *p, float *o, int n, int self)
{
    const float *w = xw + XW_N;
    if (self)
        FADE_PASS("o", "!", "");
    else
        FADE_PASS("p", "", "!");
}

/* X_IN / X_SELF: what runs, the kernel then the fade. X_SELF (from off, never shared) takes in shared its first frame z:
   the +0 lead-in before it is left as it is (filt_block); the kernel runs src -> the scratch from frame z (the input
   clipped as drv, as 2.6's C loop), then a = fade(scratch, a). X_IN: the kernel in place (shared: no input clip, family
   3; else clipped as drv), then a = fade(a, scratch). The states go straight from st into the kernel's block and back.
   Its frame is no bigger than run_xo's (120 B against 128 B: the deepest path under filt_block stays run_xo + kernel);
   only the fade's pointers, n, self and st live across the kernel call (test_runx.py). */
static __attribute__((noipa)) void run_x(struct fstate *st, float **ch, float **o, int hp, int kind, int shared)
{
    int drv = st->drive > 0.001f, self = kind == X_SELF, z = self ? shared : 0, n = XW_N - z;
    if (n <= 0)
        return;
    float g = st->g, r = st->r, limit = drv ? FMA(-3.0f, st->drive, 4.0f) : 0.0f, pre = FMA(3.0f, st->drive, 1.0f);
    float h1 = 1.0f / FMA(g, g, FMA(R_BUTTERWORTH, g, 1.0f)), rg1 = R_BUTTERWORTH + g;
    float h2 = 1.0f / FMA(g, g, FMA(r, g, 1.0f)), rg2 = r + g, inv = drv ? 1.0f / limit : 0.0f;
    float *a = ch[0] + z, *b = ch[1] ? ch[1] + z : 0, *oa = o[0] + z, *ob = b ? o[1] + z : 0;
    float *qa = self ? a : oa, *qb = self ? b : ob;
    struct fk k = {{pre, 1.5f, -1.5f, 0.148148f, rg1, h1, g, rg2, h2, inv, limit, 1.0f},
                   {st->s1[0][0], st->s2[0][0], st->s1[1][0], st->s2[1][0], 0, 0, 0, 0}, {self ? oa : a, self ? ob : b}};
    if (b)
        k.s[4] = st->s1[0][1], k.s[5] = st->s2[0][1], k.s[6] = st->s1[1][1], k.s[7] = st->s2[1][1];
    fk_pick(self ? 1 : shared && drv ? 3 : 0, drv, hp, b != 0)(a, b, n, &k);
    st->s1[0][0] = k.s[0], st->s2[0][0] = k.s[1], st->s1[1][0] = k.s[2], st->s2[1][0] = k.s[3];
    if (qb)
        st->s1[0][1] = k.s[4], st->s2[0][1] = k.s[5], st->s1[1][1] = k.s[6], st->s2[1][1] = k.s[7];
    fade_pass(k.dst[0], qa, n, self);
    if (qb)
        fade_pass(k.dst[1], qb, n, self);
}

/* X_SELF's entry (from off; shared = z, the +0 lead-in). The kernel and fade (run_x) cost less in every start but a
   clean high-pass's, whose C loop is as cheap a frame (its kernel 35 instructions a stereo frame + the fade's 7, against
   the loop's 41): there, 2.6's C loop, the very code (run_xk: the same loops); an all-+0 block (z = XW_N) goes to run_x,
   which returns at once. With filt_block's lead-in scan (four frames a step) no start costs more than 2.6's
   (test_runx.py: every lead-in 0..128, every variant). The choice changes the cost only: both give the same bits. */
#define XS_Z XW_N
static __attribute__((noipa)) void run_xs(struct fstate *st, float **ch, float **o, int hp, int kind, int shared)
{
    if (st->drive > 0.001f || !hp || shared >= XS_Z) {
        run_x(st, ch, o, hp, kind, shared);
        return;
    }
    run_xk(st, ch, o, hp, kind, shared, 0);
}

/*
 * 2.6 (a sound change the owner approved): THE CENTRE CROSSING SPREAD OVER TWO BLOCKS. A side swap (low-pass <-> high-pass:
 * the Filter knob, or its LFO, crossing the centre) runs both filters and crossfades, about twice a voice's filter work,
 * and when several voices swap together (a chord, Poly, pads on one LFO) one block carried all of them. Now, of the side
 * swaps asked for in a block, the 1st, 3rd, 5th ... swap there and the 2nd, 4th ... in the next block: a voice that waits
 * runs what ran for that one block more (its coefficients held: the knob's value now belongs to the other side) and
 * swaps in the next block whatever comes then; if the knob is back on its side by then, it just carries on. So a crossing
 * is complete within 2 blocks (5.3 ms instead of 2.67 ms), each voice's crossfade is still one block, and no voice waits
 * twice. Off <-> on never waits, a voice alone never waits, and a voice that does not swap sides is untouched.
 * A voice whose wait was cut short by the knob coming back keeps its turn (ON_PRIO) until it swaps or goes off: its next
 * side swap never waits, so a knob that crosses on every block cannot leave the same voice (always the 2nd to ask) on
 * the wrong side; under any knob, a voice is never on the wrong side two blocks without swapping in between.
 * The block: duck.c's duck_state.last, the engine's sample clock (duck_block writes it once a block, before the engine
 * renders). A voice that asks again under the same clock (a rig without it) starts a new count too.
 */
#define XB_OFFSET (S9_OFFSET + 0x3750u)                   /* free: after PS_OFFSET's 40 B, below meter.c's 0x3760 */
#define XB_CLOCK  (*(volatile const uint32_t *)0x2405ff74u)
#define ON_WAIT   0x100u                                  /* fstate.on: this voice's side swap waited a block */
#define ON_PRIO   0x200u                                  /* fstate.on: its wait was cancelled; the next swap goes */
struct xb_state {
    uint32_t stamp;                                       /* the clock of the block being counted */
    const uint8_t *first;                                 /* the first voice that asked in it */
    uint32_t asked;                                       /* side swaps asked for in it */
};
_Static_assert(0x3720 + 40 <= 0x3750 && 0x3750 + sizeof(struct xb_state) <= 0x3760, "between PS_OFFSET and meter.c");

static int xb_wait(uint8_t *mem, const uint8_t *obj)
{
    volatile struct xb_state *x = (volatile struct xb_state *)(mem + XB_OFFSET);
    uint32_t now = XB_CLOCK;
    if (x->stamp != now || x->first == obj || !x->asked) {     /* a new block (or nothing counted yet) */
        x->stamp = now;
        x->first = obj;
        x->asked = 0;
    }
    return (int)(x->asked++ & 1u);
}

/* The per-voice filter: filter_process (filter.c) with bank 2 live. pad = the pad object the voice belongs to. */
void filt_block(uint8_t *obj, void *buf, const uint8_t *pad, uint8_t *mem)
{
    /* the reader's note for this voice, if it read through a machine this block (taken even if nothing plays) */
    volatile struct hold_stash *hs = hold_stash(mem);
    int anchor = 0;
    float gp0 = 0.0f, at = 0.0f, adv = 0.0f;
    if (hs && hs->valid == HS_VALID) {
        if (hs->pad == pad) {
            anchor = 1;
            gp0 = hs->gp0;
            at = hs->at;
            adv = hs->adv;
        }
        hs->valid = 0;
    }
    if (fw_buf_silent(buf)) {
        return;
    }
    struct fstate *st = (struct fstate *)(obj + 4);
    struct ostate *o = (struct ostate *)(obj + 0x60);
    if (st->magic != MAGIC) {
        uint32_t *w = (uint32_t *)st;
        for (unsigned i = 0; i < sizeof *st / 4; i++)
            w[i] = 0;
        o->z[0][0] = o->z[0][1] = o->z[1][0] = o->z[1][1] = 0.0f;
        st->next = -1.0e9f;                                  /* no voice yet: the first one anchors */
        st->magic = MAGIC;
    }
    unsigned interp = pad_interp(pad, mem);
    int crunching = interp >= FIRST_MACHINE && interp < INTERPS;
    uint8_t *params = *(uint8_t **)(obj + OBJ_PARAMS);
    float knob = params ? fw_param(params + 8) : 0.0f;
    if (knob == 0.0f && !st->on && !crunching)
        return;                                              /* centred, and was: nothing to do */

    float *ch[2] = {0, 0};
    int n = fw_buf_frames(buf);
    fw_buf_chans(buf, &ch[0], &ch[1]);
    if (!ch[0] || n <= 0)
        return;
    const struct machine *m = machine_for(interp);
    if (m) {
        float d = (float)pad_setting(pad, 0xdb, mem) * 0.001f;
        /* S950: the reader already drove, rounded and clocked out the stored samples (s950_read) and left its rate.
           A rate that makes no sense = no reader ran for this object: do the 12 bits here, as 3.1.T did for clips. */
        float rate = o->rate < 0.0f ? -o->rate : o->rate;
        int read = m->clocked && rate > 0.01f && rate < 64.0f;
        if (!read) {
            rate = 1.0f;
            if (d > 0.0f)
                adc_drive(ch, n, d > 1.0f ? 1.0f : d);
            if (m->hold || m->grid < FS) {
                float hr = m->dac > 0.0f ? m->dac : m->grid;
                if (anchor) {
                    float d = at - st->next;
                    if (!(d <= 2.0f && d >= -2.0f)) {       /* a new note: start the hold hold_at steps after the grid */
                        st->phase = frac_f(gp0 - hr * (1.0f / FS) + m->hold_at);
                        st->held[0] = st->held[1] = 0.0f;
                    }
                    st->next = at + adv * (float)n;
                }
                crunch(st, ch, n, hr);
            } else {
                for (int k = 0; k < 2; k++)
                    if (ch[k])
                        for (int i = 0; i < n; i++)
                            ch[k][i] = quantize12(ch[k][i]);
            }
        }
        if (m->clocked) {
            float *z = s950_state(obj, o, mem);
            if (z)
                s950_filter(z, ch, n, s950_filter_count(m->grid * rate, 168));
        } else if (!m->raw) {
            out_stage(obj, ch, n, m->out);
        }
    } else if (crunching) {
        crunch(st, ch, n, crunch_rate[interp - FIRST_CRUNCH]);
    }
    /*
     * 3.3.z: THE POP AT THE CENTRE. Filter at 0 = off; left of it low-pass, right of it high-pass. Up to 3.3.y a switch
     * happened in one sample: off -> on started the filter from zero states (a low-pass then begins at 0 while the
     * input is mid-wave: a step), and a jump from one side to the other between blocks (an LFO does that every cycle)
     * swapped one output for the other. Measured on a 110 Hz sine: steps 3x and 80x the sine's own. Now a switch is
     * one block's crossfade from what ran to what runs, and a low-pass starts from the input's own level.
     */
    unsigned on = st->on & 0xffu;                                /* without ON_WAIT / ON_PRIO */
    int mode = knob == 0.0f ? 0 : knob > 0.0f ? 2 : 1, was = on <= 2 ? (int)on : 0;
    float g = 0.0f, r = 0.0f, drive = 0.0f;
    if (mode) {
        float hz = fw_cutoff_hz(knob < 0.0f ? knob + 1.0f : knob);
        float res = fw_param(params + 0x44);
        float q = fw_res_q(res);
        drive = (res - 0.5f) * 2.0f;                            /* 0 up to the default Res, 1 at full */
        drive = drive < 0.0f ? 0.0f : drive > 1.0f ? 1.0f : drive * drive;
        if (hz < 10.0f)
            hz = 10.0f;
        if (hz > 0.45f * FS)
            hz = 0.45f * FS;
        if (!(q > 0.1f))
            q = 0.1f;                                            /* the stock curve's own minimum (Res at 0) */
        if (q > 40.0f)
            q = 40.0f;
        g = tan_approx(PI_F * hz / FS);
        r = 1.0f / q;
    }
    if (mode == was) {                                           /* the usual block: the same side as last time */
        if (st->on & ON_WAIT)                                    /* back on its side before its swap: it keeps its */
            st->on = on | ON_PRIO;                               /* turn (ON_PRIO stays until it swaps or goes off) */
        if (!mode)
            return;
        st->g += SMOOTH * (g - st->g);
        st->r += SMOOTH * (r - st->r);
        st->drive += SMOOTH * (drive - st->drive);
        run(st, ch, n, mode == 2);
        return;
    }
    if (was && mode && mem && !(st->on & (ON_WAIT | ON_PRIO)) && xb_wait(mem, obj)) {   /* a side swap that waits a block */
        st->on = on | ON_WAIT;
        run(st, ch, n, was == 2);                                /* what ran, its coefficients held */
        return;
    }
    /* From off (a voice's first block, mostly): the leading frames that are exactly +0 in every channel (a note that
       starts inside the block) are left as they are. The filter starts from zero states (a low-pass's at x0 = +0), and
       zero in with zero states gives exactly +0 out and keeps every state exactly +0 (each product has a +0 factor and
       a finite, positive one); the fade of +0 into +0 is +0. So the frames from z on see the very states and fade
       weights they saw before, and the frames before z keep their +0: the same bits, without the work. Both switch
       paths below use it (run_xs's X_SELF starts at frame z; the general path skips z frames). */
    int z = 0;
    if (!was) {
        const uint32_t *u0 = (const uint32_t *)ch[0], *u1 = (const uint32_t *)ch[1];
        if (u1) {
            if (!(u0[0] | u1[0]))                  /* 2.7: four frames a step, each tested in turn: the same z, fewer */
                                                   /* instructions (test_runx.py) */
                for (z = 1;; z += 4) {
                    if (z + 4 > n) {
                        while (z < n && !(u0[z] | u1[z]))
                            z++;
                        break;
                    }
                    if (u0[z] | u1[z])
                        break;
                    if (u0[z + 1] | u1[z + 1]) {
                        z += 1;
                        break;
                    }
                    if (u0[z + 2] | u1[z + 2]) {
                        z += 2;
                        break;
                    }
                    if (u0[z + 3] | u1[z + 3]) {
                        z += 3;
                        break;
                    }
                }
        } else if (!u0[0])
            for (z = 1;; z += 4) {
                if (z + 4 > n) {
                    while (z < n && !u0[z])
                        z++;
                    break;
                }
                if (u0[z])
                    break;
                if (u0[z + 1]) {
                    z += 1;
                    break;
                }
                if (u0[z + 2]) {
                    z += 2;
                    break;
                }
                if (u0[z + 3]) {
                    z += 3;
                    break;
                }
            }
    }
    float *xf = mem && n <= XF_FRAMES ? (float *)(mem + XF_OFFSET) : 0;
    if (xf && mode && n == XW_N && ch[0] != ch[1]) {             /* 2.6: two passes (run_x); the rest as before */
        float *o[2] = {xf, ch[1] ? xf + XF_FRAMES : 0};
        float x0[2] = {ch[0][0], ch[1] ? ch[1][0] : 0.0f};       /* the dry input's first frame, for the low-pass */
        int shared = was && st->drive > 0.001f && drive > 0.001f &&
                     FMA(3.0f, st->drive, 1.0f) == FMA(3.0f, drive, 1.0f);   /* both clip the input the same */
        if (was)
            run_xo(st, ch, o, was == 2, X_OUT, shared);          /* what ran, into the scratch */
        st->g = g;
        st->r = r;
        st->drive = drive;
        for (int c = 0; c < 2; c++) {
            float lp = mode == 1 ? x0[c] : 0.0f;
            st->s1[0][c] = st->s1[1][c] = 0.0f;
            st->s2[0][c] = st->s2[1][c] = lp;
        }
        if (was)
            run_x(st, ch, o, mode == 2, X_IN, shared);           /* what runs, faded from what ran */
        else
            run_xs(st, ch, o, mode == 2, X_SELF, z);             /* (or from off: from the dry, from frame z) */
        st->on = (uint32_t)mode;
        return;
    }
    float *dry[2] = {0, 0};
    if (xf)
        for (int c = 0; c < 2; c++)
            if (ch[c]) {
                dry[c] = xf + c * XF_FRAMES;
                copy_block(dry[c] + z, ch[c] + z, n - z);
            }
    if (was && xf)
        run(st, ch, n, was == 2);                                /* what ran: its own states carry on, into ch (if it
                                                                    was off, ch is the dry signal already) */
    if (mode) {                                                  /* what runs now, from a clean start */
        st->g = g;
        st->r = r;
        st->drive = drive;
        float **in = xf ? dry : ch;
        for (int c = 0; c < 2; c++) {
            float x0 = in[c] && !z ? in[c][0] : 0.0f, lp = mode == 1 ? x0 : 0.0f;   /* z > 0: frame 0 is +0 */
            st->s1[0][c] = st->s1[1][c] = 0.0f;
            st->s2[0][c] = st->s2[1][c] = lp;                    /* a low-pass's state at rest on the input level */
        }
        if (z < n) {
            float *inz[2] = {in[0] ? in[0] + z : 0, in[1] ? in[1] + z : 0};
            run(st, inz, n - z, mode == 2);
        }
    }
    st->on = (uint32_t)mode;
    if (!xf)
        return;                                                  /* no scratch block: switched without the fade */
    float step = 1.0f / (float)n, t = 0.0f;                   /* ch = what ran -> (dry or what runs), S-curve: */
    float *a = ch[0], *b = ch[1], *da = dry[0], *db = dry[1];    /* no corner at either end (a straight fade left one) */
    if (!a) {                                                    /* (one channel: it is in a, as before) */
        a = b;
        da = db;
        b = 0;
    }
    if (!a)
        return;
    for (int i = 0; i < z; i++)                                  /* the skipped frames' steps: the same t from z on */
        t += step;
    if (b)                                                       /* the weight once a sample for both: the very same */
        for (int i = z; i < n; i++) {                            /* float operations, so the very same result */
            t += step;
            float w = t * t * (3.0f - 2.0f * t);
            a[i] += w * (da[i] - a[i]);
            b[i] += w * (db[i] - b[i]);
        }
    else
        for (int i = z; i < n; i++) {
            t += step;
            a[i] += t * t * (3.0f - 2.0f * t) * (da[i] - a[i]);
        }
}


typedef void (*kernel_fn)(float rate, const float *src, int n_src, int pos, int *newpos, float *frac, float *dst,
                          int n);
#define fw_kernel_normal ((kernel_fn)FN(0x080619d0))
#define fw_kernel_hq     ((kernel_fn)FN(0x08061a64))

static inline float floor_f(float x)
{
    int i = (int)x;
    return (float)(i - (x < (float)i));
}

static inline int round_i(float x)
{
    return (int)(x + (x >= 0.0f ? 0.5f : -0.5f));
}

static void machine_read(const struct machine *m, uint8_t *mem, float rate, const float *src, int n_src, int pos, int *newpos,
                         float *frac, float *dst, int n)
{
    /* scratch index -> absolute source position. Forward: scratch[0] = source[P - 4]. Reverse: FUN_08055f0c fetched
       from round(P) - n_src + 4 and reversed the buffer, so scratch[j] = source[round(P) + 3 - j]. */
    int32_t base = PARK->pos - 4;
    float sgn = 1.0f;
    if (PARK->rate < 0.0f) {
        sgn = -1.0f;
        base = PARK->pos + 3;            /* FUN_08055f0c rounds a float that already holds an integer */
    }
    if (m->clocked) {
        float d = (float)pad_setting(PARK->pad, 0xdb, mem) * 0.001f;
        d = d > 1.0f ? 1.0f : d;
        s950_read(m->grid, m->fir, base, sgn, 1.0f + 7.0f * d * d, 1.0f / (1.0f + 1.1f * d * d), rate, src, n_src, pos,
                  newpos, frac, dst, n);
        return;
    }
    /* Keep the per-frame maths small: a float holds a sample position 2.9 M samples (60 s) in to only 0.25 of a
       sample. Anchor once per call in double (the M7 FPU has it), then work relative to the grid point below. */
    double gd = 48000.0 / (double)m->grid;
    double kb = (double)(int32_t)((double)base / gd);
    if (kb * gd > (double)base)
        kb -= 1.0;
    float a0 = (float)((double)base - kb * gd);      /* 0 <= a0 < g: where the scratch sits on the grid */
    float g = (float)gd, inv_g = m->grid * (1.0f / 48000.0f);
    const float *h = m->fir;
    int hi = n_src - 3;
    float f = *frac;
    int idx = pos;
    volatile struct hold_stash *hs = hold_stash(mem);
    if (hs && hs->valid != HS_VALID) {                   /* the voice's first read this block: for hold_anchor */
        hs->pad = PARK->pad;
        hs->gp0 = frac_f((a0 + sgn * ((float)idx + f)) * inv_g + (1.0f / 8192.0f));
        hs->at = (float)base + sgn * ((float)idx + f);
        hs->adv = sgn * rate;
        hs->valid = HS_VALID;
    }
    for (int i = 0; i < n; i++) {
        /* + 1/8192 of a grid step: a reading point exactly on a grid line (a clip at its original pitch on the 40 kHz
           grid is, every sixth frame) would otherwise fall to either side by rounding */
        float gp = (a0 + sgn * ((float)idx + f)) * inv_g + (1.0f / 8192.0f), k0 = floor_f(gp);
        int j0 = round_i(sgn * (k0 * g - a0));
        j0 = j0 < 2 ? 2 : j0 > hi ? hi : j0;
        const float *s = src + j0;
        dst[i] = h[0] * s[-2] + h[1] * s[-1] + h[2] * s[0] + h[3] * s[1] + h[4] * s[2];
        float adv = rate + f;
        int step = (int)adv;
        idx += step;
        f = adv - (float)step;
    }
    *frac = f;
    *newpos = idx;                       /* the stock kernels return (pointer - src) + 1, pointer = src + idx - 1 */
}


/* The CPU guard's view (wt_voice.c, before this voice's filter runs): 0 the filter of the voice whose filter object
   is obj is bypassed this block (Filter at 0, and was), 1 it runs, 2 it switches (off <-> on, or sides: that block runs
   both and crossfades; 2.6: or a side swap waits a block, running what ran). filt_block's own test, from the same values; nothing written but the modulated value's cache,
   which filt_block's own read writes again with the same inputs. */
int filt_runs(uint8_t *obj)
{
    const struct fstate *st = (const struct fstate *)(obj + 4);
    uint8_t *params = *(uint8_t **)(obj + OBJ_PARAMS);
    float knob = params ? fw_param(params + 8) : 0.0f;
    unsigned on = st->on & 0xffu;                                /* without ON_WAIT / ON_PRIO (a waiting voice runs) */
    int mode = knob == 0.0f ? 0 : knob > 0.0f ? 2 : 1, was = st->magic == MAGIC && on <= 2 ? (int)on : 0;
    return mode != was ? 2 : mode != 0;
}

/* ---- what filter.c calls (with bank 2 live) ---- */

unsigned filt_interp(const uint8_t *pad, uint8_t *mem)
{
    return pad_interp(pad, mem);
}

const struct machine *filt_machine(const uint8_t *pad, uint8_t *mem)
{
    return machine_for(pad_interp(pad, mem));
}

void filt_read(const struct machine *m, uint8_t *mem, float rate, const float *src, int n_src, int pos, int *newpos,
               float *frac, float *dst, int n)
{
    machine_read(m, mem, rate, src, n_src, pos, newpos, frac, dst, n);
}
