/*
 * Room, the reverb slot's second algorithm (Type: Room). Original 1010music Blackbox, firmware 3.1.9.
 * Moved here from fx2.c in 3.3.v so it lives in flash bank 2 (build.sh BANK2_SRCS): bank 1 was down to ~2 KB and note
 * repeat needs room there. Leaf DSP: no calls out of bank 2. fx2_core (bank 1) only calls it when bank 2 is live.
 * The reverb's High Cut is here too (below, after Room): rv_core_b2 now makes the Room call.
 */
#include "fx/fx2.h"
#include "fx/hicut.h"
#include "master/clip.h"
#include "pads/padshape.h"
#include "fx/hicut_coef.inc"
#include "liverec/live.h"
#include "fx/fxedit.h"
#include "fx/fx34.h"
#include "wavetable/wt.h"

#pragma GCC optimize("O2", "no-tree-loop-distribute-patterns")   /* bank 2: built for speed (3.3.y: -5.9 % instructions measured) */

/*
 * Room: early reflections, four input diffusers (the plate's own lengths), and an 8-line feedback delay network
 * (fast Hadamard 8x8) with a short allpass and a damping low-pass inside every line, so echoes thicken into a smooth
 * wash. (v1 in 3.1.i had 4 lines and 2 diffusers: it was heard as very metallic / resonant.)
 * Buffers: ER line = buffer 6; input diffusers = buffers 0-3; line allpasses = buffers 4-5 (8 x 128 floats);
 * lines = buffers 7-10, two per buffer (4096 floats each).
 */
#define ER_LEN   8192
static const uint16_t in_ap_len[4] = {142, 107, 379, 277};
static const uint16_t line_len[8] = {887, 1031, 1153, 1279, 1409, 1543, 1693, 1867};   /* 30..63 ms at 29.8 kHz */
static const uint8_t line_ap_len[8] = {37, 53, 67, 83, 97, 109, 113, 127};
/* early reflections: 8 irregular taps per side, alternating signs, falling off: dense enough not to comb-filter */
#define ER_TAPS 8
static const uint16_t er_tap_l[ER_TAPS] = {131, 197, 283, 359, 467, 571, 709, 853};
static const uint16_t er_tap_r[ER_TAPS] = {157, 233, 311, 421, 523, 647, 779, 929};
static const float er_gain[ER_TAPS] = {0.55f, -0.47f, 0.41f, -0.35f, 0.3f, -0.25f, 0.21f, -0.17f};
static const float out_sign_l[8] = {1, -1, 1, -1, 1, 1, -1, -1}, out_sign_r[8] = {1, 1, -1, -1, -1, 1, 1, -1};

static const uint8_t mod_line[4] = {0, 2, 5, 7};
static const uint32_t lfo_inc[4] = {41200u, 53900u, 67100u, 78800u};   /* 0.29 .. 0.55 Hz at 29.8 kHz */

/* triangle -1..1 from a 32-bit phase */
static inline __attribute__((always_inline)) float tri(uint32_t ph)
{
    int32_t v = (int32_t)(ph ^ (uint32_t)((int32_t)ph >> 31));      /* fold: 0..2^31 */
    return (float)v * (2.0f / 2147483648.0f) - 1.0f;
}

static inline __attribute__((always_inline)) float allpass(float *buf, unsigned *pos, unsigned len, float g, float x)
{
    float y = buf[*pos], w = x + g * y;
    buf[*pos] = w;
    *pos = *pos + 1 >= len ? 0 : *pos + 1;
    return y - g * w;
}

/*
 * 2.6: Size glides. Each line is a ring of its 4096 floats written at one shared position (S->line_pos[0]) and read
 * len samples behind it: the same samples a ring of len floats gives, so while Size holds the output is the same, bit
 * for bit. Turning Size used to change each line's length at once (and wrap its position): a crackle on every detent.
 * Now a line whose length changed glides its read point there (fxedit.h room_len: where it read at the end of the last
 * block), a quarter of the way a block, at least 1/64 of a sample a sample and at most 1/8 (a tape-like bend, as stock's
 * delay Time), read between samples meanwhile (room_glide: only while one moves). No J3 block: the length at once.
 */
static void room_glide(float *const *line, float *const *lap, const float *g, const float *d_from, const float *d_step,
                       float *state, const float *in, float *outl, float *outr, int n, const struct room_params *rp,
                       float lpc);

void room(float *state, const float *in, float *outl, float *outr, int n, const struct room_params *rp)
{
    float *er = BUF(state, 6);
    float *in_ap[4] = {BUF(state, 0), BUF(state, 1), BUF(state, 2), BUF(state, 3)};
    float *line[8], *lap[8];
    for (int k = 0; k < 8; k++) {
        line[k] = BUF(state, 7 + k / 2) + (k & 1) * 4096;
        lap[k] = BUF(state, 4 + k / 4) + (k & 3) * 128;
    }
    float decay = state[0] * (1.0f / 0.93f), damp = state[1];
    decay = decay < 0.0f ? 0.0f : decay > 1.0f ? 1.0f : decay;
    damp = damp < 0.0f ? 0.0f : damp > 1.0f ? 1.0f : damp;
    float rt60 = 0.25f + 2.25f * decay, lpc = 0.9f - 0.7f * damp, g[8];
    unsigned len[8];
    for (int k = 0; k < 8; k++) {
        float l = (float)line_len[k] * rp->size;
        len[k] = l < 64.0f ? 64u : l > 4000.0f ? 4000u : (unsigned)l;     /* each line has 4096 floats */
        g[k] = exp2_fast(-3.0f * 3.321928f * (float)(len[k] + line_ap_len[k]) / (rt60 * FS));
    }
    struct fxedit *fe = fxedit_b2();
    int moving = 0;
    if (fe)
        for (int k = 0; k < 8; k++)
            moving |= fe->room_len[k] != (float)len[k];
    if (moving) {                                       /* a line not where its length says: glide it there */
        moving = 0;
        float d_from[8], d_step[8];
        for (int k = 0; k < 8; k++) {
            float d = fe->room_len[k], to = (float)len[k];
            if (!(d >= 64.0f && d <= 4000.0f))
                d = to;                                 /* (re)started: at its length */
            float diff = to - d, step = diff * 0.25f, lo = (float)n * (1.0f / 64.0f), hi = (float)n * 0.125f;
            float a = step < 0.0f ? -step : step, ad = diff < 0.0f ? -diff : diff;
            if (a < lo)
                a = ad < lo ? ad : lo;
            if (a > hi)
                a = hi;
            step = diff < 0.0f ? -a : a;
            d_from[k] = d;
            d_step[k] = step / (float)n;
            fe->room_len[k] = ad - a < 1e-3f ? to : d + step;
            moving |= diff != 0.0f;
        }
        if (moving) {
            room_glide(line, lap, g, d_from, d_step, state, in, outl, outr, n, rp, lpc);
            return;
        }
    }
    float depth = rp->mod, er_lvl = rp->early, side = rp->width;

    unsigned ep = S->er_pos & (ER_LEN - 1), ip[4], w = S->line_pos[0] & 4095u, rp_[8], apos[8];
    float lp[8];
    uint32_t lfo[4] = {S->lfo[0], S->lfo[1], S->lfo[2], S->lfo[3]};
    for (int k = 0; k < 4; k++)                         /* (each position inside its line, whatever the state held) */
        ip[k] = S->in_ap_pos[k] < in_ap_len[k] ? S->in_ap_pos[k] : 0u;
    for (int k = 0; k < 8; k++) {
        rp_[k] = (w - len[k]) & 4095u;                  /* where the sample len back is */
        apos[k] = S->line_ap_pos[k] < line_ap_len[k] ? S->line_ap_pos[k] : 0u;
        lp[k] = S->lp[k];
    }
    for (int i = 0; i < n; i++) {
        float x = in[i];
        er[ep] = x;
        float el = 0.0f, erv = 0.0f;
        _Pragma("GCC unroll 8") for (int t = 0; t < ER_TAPS; t++) {
            el += er_gain[t] * er[(ep - er_tap_l[t]) & (ER_LEN - 1)];
            erv += er_gain[t] * er[(ep - er_tap_r[t]) & (ER_LEN - 1)];
        }
        ep = (ep + 1) & (ER_LEN - 1);

        float d = 0.5f * (el + erv);
        __asm__("" : "+t"(d));
        _Pragma("GCC unroll 8") for (int k = 0; k < 4; k++)
            d = allpass(in_ap[k], &ip[k], in_ap_len[k], k < 2 ? 0.75f : 0.625f, d);

        float o[8], rd[8];
        _Pragma("GCC unroll 8") for (int k = 0; k < 8; k++)
            rd[k] = line[k][rp_[k]];
        _Pragma("GCC unroll 8") for (int m = 0; m < 4; m++) {        /* modulated reads: delay = len - depth - wobble, interpolated */
            int k = mod_line[m];
            lfo[m] += lfo_inc[m];
            float off = depth * (1.0f + tri(lfo[m]));
            int io = (int)off;
            float fr = off - (float)io;
            unsigned a = (rp_[k] + (unsigned)io) & 4095u, b = (a + 1) & 4095u;
            rd[k] = line[k][a] + fr * (line[k][b] - line[k][a]);
        }
        _Pragma("GCC unroll 8") for (int k = 0; k < 8; k++) {
            float v = rd[k];
            v = allpass(lap[k], &apos[k], line_ap_len[k], 0.5f, v);
            lp[k] += lpc * (v - lp[k]);
            o[k] = lp[k] * g[k];
            __asm__("" : "+t"(o[k]));      /* rounded here, as the rolled loop's store */
        }
        /* fast Hadamard 8x8, scaled 1/sqrt(8) */
        float a0 = o[0] + o[1], a1 = o[0] - o[1], a2 = o[2] + o[3], a3 = o[2] - o[3];
        float a4 = o[4] + o[5], a5 = o[4] - o[5], a6 = o[6] + o[7], a7 = o[6] - o[7];
        float b0 = a0 + a2, b1 = a1 + a3, b2 = a0 - a2, b3 = a1 - a3;
        float b4 = a4 + a6, b5 = a5 + a7, b6 = a4 - a6, b7 = a5 - a7;
        const float sc = 0.35355339f;
        float h[8] = {(b0 + b4) * sc, (b1 + b5) * sc, (b2 + b6) * sc, (b3 + b7) * sc,
                      (b0 - b4) * sc, (b1 - b5) * sc, (b2 - b6) * sc, (b3 - b7) * sc};
        _Pragma("GCC unroll 8") for (int k = 0; k < 8; k++)
            __asm__("" : "+t"(h[k]));
        float sl = 0.0f, sr = 0.0f;
        _Pragma("GCC unroll 8") for (int k = 0; k < 8; k++) {
            line[k][w] = d + h[k];
            rp_[k] = (rp_[k] + 1) & 4095u;
            sl += out_sign_l[k] * o[k];
            sr += out_sign_r[k] * o[k];
        }
        w = (w + 1) & 4095u;
        float mid = 0.5f * (sl + sr), sd = 0.5f * (sl - sr) * side;
        /* 1.78 = +5 dB: the 3.1.o report, Room sat about 5 dB under the Plate at the same send */
        outl[i] = 1.78f * (er_lvl * el + 0.3f * (mid + sd));
        outr[i] = 1.78f * (er_lvl * erv + 0.3f * (mid - sd));
    }
    S->er_pos = ep;
    _Pragma("GCC unroll 8") for (int k = 0; k < 4; k++)
        S->in_ap_pos[k] = (uint16_t)ip[k];
    _Pragma("GCC unroll 8") for (int m = 0; m < 4; m++)
        S->lfo[m] = lfo[m];
    S->line_pos[0] = (uint16_t)w;
    _Pragma("GCC unroll 8") for (int k = 0; k < 8; k++) {
        S->line_ap_pos[k] = (uint8_t)apos[k];
        S->lp[k] = lp[k];
    }
}

/* the sample d back (d >= 1, fractional) in a line's ring, w its write position */
static inline __attribute__((always_inline)) float ring_at(const float *ln, unsigned w, float d)
{
    unsigned di = (unsigned)d;
    float fr = d - (float)di, x0 = ln[(w - di) & 4095u], x1 = ln[(w - di - 1u) & 4095u];
    return x0 + fr * (x1 - x0);
}

/* Room's block while a line's read point glides: as room()'s loop, every line read between samples at d_from[k] +
   i x d_step[k] (the modulated four that much less their wobble) */
static void room_glide(float *const *line, float *const *lap, const float *g, const float *d_from, const float *d_step,
                       float *state, const float *in, float *outl, float *outr, int n, const struct room_params *rp,
                       float lpc)
{
    float *er = BUF(state, 6);
    float *in_ap[4] = {BUF(state, 0), BUF(state, 1), BUF(state, 2), BUF(state, 3)};
    float depth = rp->mod, er_lvl = rp->early, side = rp->width;
    unsigned ep = S->er_pos & (ER_LEN - 1), ip[4], w = S->line_pos[0] & 4095u, apos[8];
    float lp[8], dcur[8];
    uint32_t lfo[4] = {S->lfo[0], S->lfo[1], S->lfo[2], S->lfo[3]};
    for (int k = 0; k < 4; k++)
        ip[k] = S->in_ap_pos[k] < in_ap_len[k] ? S->in_ap_pos[k] : 0u;
    for (int k = 0; k < 8; k++) {
        apos[k] = S->line_ap_pos[k] < line_ap_len[k] ? S->line_ap_pos[k] : 0u;
        lp[k] = S->lp[k];
        dcur[k] = d_from[k];
    }
    for (int i = 0; i < n; i++) {
        float x = in[i];
        er[ep] = x;
        float el = 0.0f, erv = 0.0f;
        _Pragma("GCC unroll 8") for (int t = 0; t < ER_TAPS; t++) {
            el += er_gain[t] * er[(ep - er_tap_l[t]) & (ER_LEN - 1)];
            erv += er_gain[t] * er[(ep - er_tap_r[t]) & (ER_LEN - 1)];
        }
        ep = (ep + 1) & (ER_LEN - 1);

        float d = 0.5f * (el + erv);
        __asm__("" : "+t"(d));             /* rounded here, as in the rolled loop (room()'s barriers) */
        _Pragma("GCC unroll 8") for (int k = 0; k < 4; k++)
            d = allpass(in_ap[k], &ip[k], in_ap_len[k], k < 2 ? 0.75f : 0.625f, d);

        float o[8], rd[8];
        _Pragma("GCC unroll 8") for (int k = 0; k < 8; k++) {
            dcur[k] += d_step[k];
            rd[k] = ring_at(line[k], w, dcur[k]);
        }
        _Pragma("GCC unroll 8") for (int m = 0; m < 4; m++) {
            int k = mod_line[m];
            lfo[m] += lfo_inc[m];
            float off = depth * (1.0f + tri(lfo[m]));
            rd[k] = ring_at(line[k], w, dcur[k] - off);
        }
        _Pragma("GCC unroll 8") for (int k = 0; k < 8; k++) {
            float v = rd[k];
            v = allpass(lap[k], &apos[k], line_ap_len[k], 0.5f, v);
            lp[k] += lpc * (v - lp[k]);
            o[k] = lp[k] * g[k];
            __asm__("" : "+t"(o[k]));      /* rounded here, as the rolled loop's store */
        }
        float a0 = o[0] + o[1], a1 = o[0] - o[1], a2 = o[2] + o[3], a3 = o[2] - o[3];
        float a4 = o[4] + o[5], a5 = o[4] - o[5], a6 = o[6] + o[7], a7 = o[6] - o[7];
        float b0 = a0 + a2, b1 = a1 + a3, b2 = a0 - a2, b3 = a1 - a3;
        float b4 = a4 + a6, b5 = a5 + a7, b6 = a4 - a6, b7 = a5 - a7;
        const float sc = 0.35355339f;
        float h[8] = {(b0 + b4) * sc, (b1 + b5) * sc, (b2 + b6) * sc, (b3 + b7) * sc,
                      (b0 - b4) * sc, (b1 - b5) * sc, (b2 - b6) * sc, (b3 - b7) * sc};
        _Pragma("GCC unroll 8") for (int k = 0; k < 8; k++)
            __asm__("" : "+t"(h[k]));
        float sl = 0.0f, sr = 0.0f;
        _Pragma("GCC unroll 8") for (int k = 0; k < 8; k++) {
            line[k][w] = d + h[k];
            sl += out_sign_l[k] * o[k];
            sr += out_sign_r[k] * o[k];
        }
        w = (w + 1) & 4095u;
        float mid = 0.5f * (sl + sr), sd = 0.5f * (sl - sr) * side;
        outl[i] = 1.78f * (er_lvl * el + 0.3f * (mid + sd));
        outr[i] = 1.78f * (er_lvl * erv + 0.3f * (mid - sd));
    }
    S->er_pos = ep;
    for (int k = 0; k < 4; k++)
        S->in_ap_pos[k] = (uint16_t)ip[k];
    for (int m = 0; m < 4; m++)
        S->lfo[m] = lfo[m];
    S->line_pos[0] = (uint16_t)w;
    for (int k = 0; k < 8; k++) {
        S->line_ap_pos[k] = (uint8_t)apos[k];
        S->lp[k] = lp[k];
    }
}

/*
 * The reverb's High Cut, and the reverb core call with bank 2 live (rv_core_b2).
 *
 * A 12 dB/oct Butterworth low-pass (Q 0.7071) on the reverb's wet: the core's stereo out at 29.8 kHz, before stock
 * resamples it up and mixes it in, so it covers every reverb Type. Damping stays as it is. "Hi Cut:" (P_HICUT, a list:
 * 500 Hz .. 12 kHz in third octaves, then Off at the top of the knob; default Off, also for a preset saved before it
 * existed, since the loader resets a store to its defaults first). Off skips the filter: the wet is bit for bit as before.
 *
 * Where it runs: the reverb process method's core call (bl FUN_08074f50 @0x0806318e) reaches fx2_core (fx2.c), which
 * picks the Type and then calls rv_core (hicut_thunk.S): rename_thunk.S's shared dispatcher, which goes here with bank 2 live and to
 * stock's plate core FUN_08074f50 without it (fx2_core forces Plate then). So here: Room (fx2_room.c) or the plate,
 * then the High Cut; fx2_core goes on to the FX OUT page's Low Cut and Level (fxout.c, bank 1) as before.
 *
 * Without bank 2 it is still in the store and registered (a "---" number, chopmode.c), so a project keeps its value, but
 * it is on no page and nothing runs it: the reverb is the previous BIN's.
 * Where it shows: in ONE place for every Type, the 4th knob of the RVB OUT page (fxout_list), bottom right: Level,
 * Low Cut, Output, Hi Cut. The cell's store has it after FX OUT's three (fxout_defaults); munchi_list takes it off the
 * effect's own page (it was the Plate page's 8th slot until the delay got it too: one place, as Low Cut).
 *
 * THE DELAY has the same High Cut (the same setting id in its own store, so it saves with the preset under
 * "fxouthicut" like the reverb's), the 4th knob of the DLY OUT page, at its return's 48 kHz (hicut_coef48): on the
 * delay's return bus as stock is about to mix it into its output (fx34.c fx34_mix_b2, tag 1: rename_thunk.S's
 * dispatcher, bank 2 live), after FX OUT's Level and Low Cut (munchi.cpp), so every delay Type is covered. Off: not a
 * sample touched (bit for bit as before). Its state: 4 floats + the tag in master.c's SDRAM block (HICUT_DLY_OFFSET);
 * no block (the boot hook did not run): nothing runs.
 *
 * No clicks: a new cut-off keeps the filter's state and slides the coefficients across one block (a straight line
 * between two stable biquads stays stable: the (a1, a2) stability triangle is convex); switching it on starts the
 * filter from rest and cross-fades from the unfiltered wet over one block, switching it off cross-fades back.
 * State: 4 floats + a tag word in backup SRAM, in the two gaps next to live.h's state: 0x38800a98 (L, 8 bytes:
 * fxout.c's state ends there) and 0x38800af4 (R + tag, 12 bytes: live.h's ends there, FX2_OBJ is at 0x38800b00).
 * fx2_core has switched backup SRAM on before it calls here. The tag says the state is ours and which entry it was
 * left at; anything else (a cold start, a reflash) is Off, and the state is cleared when the filter starts.
 * CPU: ~11 instructions a sample a channel when on (~160 samples a block; the delay's ~256), 0 when Off.
 * Calls out: stock's settings lookup, list registrar and plate core, at fixed addresses; nothing in the cave (test_bank2.py).
 */
#define FN(addr) ((addr) | 1u)

typedef void (*core_fn)(float *state, const float *in, float *l, float *r, int n);
typedef int (*setting_fn)(const void *store, unsigned param);
typedef void (*register_list_fn)(void *table, int param, const char *label, const char *const *names, int count,
                                 const char *xml);
#define fw_plate_core    ((core_fn)FN(0x08074f50))
#define fw_setting       ((setting_fn)FN(0x08093e9c))
#define fw_register_list ((register_list_fn)FN(0x0808c0d8))

#define FX2_OBJ  (*(uint8_t *volatile *)0x38800b00u)   /* fx2_core_thunk: the reverb object */
#define APP_FX   (0x24020088u + 0x2fc0u)               /* app: FX cell records, 0x18 each, by row */
#define OBJ_ID   0x18                                   /* engine object id: 3 << 16 | row << 8 */
#define STORE_ENTRIES 4                                 /* settings store: {vtable, entries, type, count u16 @+0xa} */
#define STORE_COUNT   0xa

#define HC_L   ((volatile float *)0x38800a98u)          /* L z1, z2 */
#define HC_R   ((volatile float *)0x38800af4u)          /* R z1, z2, then the tag word at 0x38800afc: HC_MAGIC | the entry
                                                           the state was left at */
#define HC_MAGIC 0x48430000u                            /* "HC" */
_Static_assert(LIVE_STATE + sizeof(struct live_state) <= 0x38800af4u, "live.h's state runs into the High Cut's");
_Static_assert(0x56800u + 0x2d000u + sizeof(struct clip_state) <= HICUT_DLY_OFFSET && HICUT_DLY_OFFSET + 20u <= 0x56800u + 0x2d100u,
               "the delay's High Cut state is in the clipper area's unused tail (comp.c CLIP_OFFSET, 0x100 bytes)");

/*
 * 2.7: the plate's lines in fast RAM (bank 2 live only). Stock's constructor (FUN_08074d1c) takes the six 32 KB lines
 * (buffers 6-11) from its DTCM pool, which hands anything over 0x42cc B to the SDRAM allocator (@0x080443b0): the plate
 * and Room read and write them there at every sample. Five of them move, bit for bit (no value changes, only where it
 * is kept):
 *   buffer 6 (state word 0x1e)                 DTCM 0x20014800..0x2001c7ff: above stock's pool (0xea30 used once the
 *                                              GUI task's init is over; every caller of FUN_080443a8 is in main's
 *                                              construction or the app's init, which fills two empty buffers once),
 *                                              below fx34.h's buses at 0x2001c800
 *   buffers 7-10 (words 0x21, 0x25, 0x27, 0x29) SRAM1-3 0x30027c00..0x30047bff, after wt_voice.c's D2 copy (0x30000000
 *                                              + WT_TABLE_BYTES); stock's MPU region 9 (@0x0804414a): write-back, no
 *                                              write-allocate, as SDRAM's region 8
 * Buffer 11, the least used, stays in SDRAM. Both RAMs are CPU-only here: only the core, Room and the clears use the
 * lines, and none of them is a DMA.
 *  - The boot (rvf_boot, from hicut_register: the app is built in main, before the scheduler starts, so no task and no
 *    audio block runs; MPU and D-cache are set at main's start, @0x08044194 / @0x080441fe): the SRAMs' clocks on (as
 *    wt_voice.c; stock's SystemInit has set them @0x08077862), a 64-bit word every 256 bytes of the targets written
 *    with its address and read back (the RAM is there, no two places alias), then every word written whole (64 bits:
 *    each ECC word set before anything reads it) with zeros and read back. Then RVF_READY, else RVF_BAD: nothing
 *    moves this boot. Once a boot (the J3 block is zeroed at every boot, before this).
 *  - The move (rvf_move, the first reverb core call of the boot, before anything runs): only while every line still
 *    holds the zeros of construction: no rv_core_b2 call yet this boot (rvf_core 0: it also marks this one), and
 *    stock's plate core never ran on the state (its first LFO phase, word 0x17, still the constructor's 0: each call
 *    adds n x 0x232fe, which comes back to 0 only after 2^31 samples, 20 hours) - it runs without bank 2's
 *    dispatch while b2_live() has no verdict yet. Then the five pointers point at the zeroed targets. Every reader
 *    takes them from the state at each call (stock's core loads them at its entry @0x08074fba..; Room, fx2.c clear()
 *    and clear_bufs through BUF()), so the old SDRAM lines are never touched again. Otherwise nothing moves this boot.
 *  - Then one compare a block (rv_core_b2: the first pointer is the DTCM one).
 * Without bank 2 none of this runs: the lines stay where stock put them.
 */
#define RVF_DTCM    0x20014800u
#define RVF_D2      0x30027c00u
#define RVF_LINE    0x8000u                             /* one line: 8192 floats */
#define RVF_READY   1u                                  /* rvf_boot */
#define RVF_BAD     2u
#define RVF_MOVED   1u                                  /* rvf_core */
#define RVF_STAYED  2u
#define RVF_PHASE   0x17                                /* the plate's first LFO phase: the constructor's 0 until it runs */
#define RCC_AHB2ENR (*(volatile uint32_t *)0x580244dcu)
#define SRAM123EN   0xe0000000u
_Static_assert(RVF_DTCM >= 0x20000000u + 0xea30u && RVF_DTCM + RVF_LINE <= FX34_BUS,
               "the DTCM line sits between stock's pool and FX3 / FX4's buses");
_Static_assert(RVF_D2 >= 0x30000000u + WT_TABLE_BYTES && RVF_D2 + 4u * RVF_LINE <= 0x30048000u,
               "the D2 lines sit after the Wavetable's copy, inside SRAM1-3");
_Static_assert(RVF_LINE == 8192u * 4u, "a moved line is one of the plate's 8192-float buffers");

/* [at, at + bytes): a 64-bit word every `step` bytes written (pattern: its address, its complement above; else
   zeros), then read back: 1 if each reads what was written */
static int __attribute__((noinline)) rvf_fill(uint32_t at, uint32_t bytes, uint32_t step, int pattern)
{
    uint32_t end = at + bytes, diff = 0;
    for (uint32_t a = at; a < end; a += step) {
        uint32_t lo = pattern ? a : 0u, hi = pattern ? ~a : 0u;
        __asm__ volatile("strd %1, %2, [%0]" ::"r"(a), "r"(lo), "r"(hi) : "memory");
    }
    __asm__ volatile("dsb" ::: "memory");
    for (uint32_t a = at; a < end; a += step) {
        uint32_t lo, hi;
        __asm__ volatile("ldrd %0, %1, [%2]" : "=r"(lo), "=r"(hi) : "r"(a) : "memory");
        diff |= (lo ^ (pattern ? a : 0u)) | (hi ^ (pattern ? ~a : 0u));
    }
    return !diff;
}

/* hicut_register, the app being built (main): the targets ready, once a boot */
void rvf_boot(void)
{
    struct fxedit *fe = fxedit_b2();
    if (!fe || fe->rvf_boot)
        return;
    fe->rvf_boot = RVF_BAD;
    RCC_AHB2ENR |= SRAM123EN;
    (void)RCC_AHB2ENR;
    __asm__ volatile("dsb" ::: "memory");
    if ((RCC_AHB2ENR & SRAM123EN) != SRAM123EN)
        return;
    if (!rvf_fill(RVF_DTCM, RVF_LINE, 256u, 1) || !rvf_fill(RVF_D2, 4u * RVF_LINE, 256u, 1) ||
        !rvf_fill(RVF_DTCM, RVF_LINE, 8u, 0) || !rvf_fill(RVF_D2, 4u * RVF_LINE, 8u, 0))
        return;
    fe->rvf_boot = RVF_READY;
}

/* rv_core_b2 while the first line is not the DTCM one: the first core call of the boot moves them if it may */
static void __attribute__((noinline)) rvf_move(volatile uint32_t *w)
{
    struct fxedit *fe = fxedit_b2();
    if (!fe || fe->rvf_core)
        return;
    fe->rvf_core = RVF_STAYED;
    if (fe->rvf_boot != RVF_READY || w[RVF_PHASE])
        return;
    w[bufs[6].word] = RVF_DTCM;
    for (int i = 7; i <= 10; i++)
        w[bufs[i].word] = RVF_D2 + (uint32_t)(i - 7) * RVF_LINE;
    fe->rvf_core = RVF_MOVED;
}

/* chopmode_b2.c chop_rows_register (bank 2 present, while the app is built): the registry is one table for every cell.
   And the reverb's lines' fast RAM made ready (above): the app is built once a boot, in main */
void hicut_register(void *table)
{
    fw_register_list(table, P_HICUT, "Hi Cut:", hicut_names, HICUT_OFF + 1, "fxouthicut");
    rvf_boot();
}

/* the store's value, or Off where it has none (a store made without bank 2: stock's lookup would say 0 = 500 Hz) */
static int entry(const uint8_t *store)
{
    if (!store)
        return HICUT_OFF;
    const uint8_t *en = *(const uint8_t *const *)(store + STORE_ENTRIES);
    unsigned n = *(const uint16_t *)(store + STORE_COUNT);
    for (unsigned i = 0; i < n; i++)
        if (*(const uint16_t *)(en + 8 * i) == P_HICUT) {
            int v = *(const int32_t *)(en + 8 * i + 4);
            return v >= 0 && v < HICUT_OFF ? v : HICUT_OFF;
        }
    return HICUT_OFF;
}

static int sane(float z)
{
    return z > -1e9f && z < 1e9f;                       /* false for a NaN too */
}

/* One block of an effect's stereo wet, in place, with the coefficients at its rate (k0); zl / zr: L z1, z2 / R z1, z2,
   the tag word after zr's. Audio task. */
static void hicut(const uint8_t *store, float *l, float *r, int n, const float (*k0)[5], volatile float *zl,
                  volatile float *zr)
{
    int c = entry(store);
    volatile uint32_t *hc_tag = (volatile uint32_t *)(zr + 2);
    uint32_t tag = *hc_tag;
    int p = (tag & 0xffff0000u) == HC_MAGIC && (tag & 0xffffu) < HICUT_OFF ? (int)(tag & 0xffffu) : HICUT_OFF;
    if (c == HICUT_OFF && p == HICUT_OFF)
        return;                                         /* Off: not a single sample touched */
    if (n <= 0 || !l)
        return;
    if (!r)
        r = l;
    float lz1 = zl[0], lz2 = zl[1], rz1 = zr[0], rz2 = zr[1];
    if (p == HICUT_OFF || !(sane(lz1) && sane(lz2) && sane(rz1) && sane(rz2)))
        lz1 = lz2 = rz1 = rz2 = 0.0f;                   /* starting: from rest */
    const float *k = k0[p == HICUT_OFF ? c : p];
    float b0 = k[0], b1 = k[1], b2 = k[2], a1 = k[3], a2 = k[4];
    if (p == c) {                                       /* steady */
        for (int i = 0; i < n; i++) {
            float x = l[i], y = b0 * x + lz1;
            lz1 = b1 * x - a1 * y + lz2;
            lz2 = b2 * x - a2 * y;
            l[i] = y;
            if (r != l) {
                x = r[i];
                y = b0 * x + rz1;
                rz1 = b1 * x - a1 * y + rz2;
                rz2 = b2 * x - a2 * y;
                r[i] = y;
            }
        }
    } else {                                            /* a change: slide the coefficients, fade the filter in / out */
        const float *t = k0[c == HICUT_OFF ? p : c];
        float s = 1.0f / (float)n;
        float d0 = (t[0] - b0) * s, d1 = (t[1] - b1) * s, d2 = (t[2] - b2) * s, e1 = (t[3] - a1) * s, e2 = (t[4] - a2) * s;
        float w = p == HICUT_OFF ? 0.0f : 1.0f, dw = ((c == HICUT_OFF ? 0.0f : 1.0f) - w) * s;
        for (int i = 0; i < n; i++) {
            b0 += d0, b1 += d1, b2 += d2, a1 += e1, a2 += e2, w += dw;
            float x = l[i], y = b0 * x + lz1;
            lz1 = b1 * x - a1 * y + lz2;
            lz2 = b2 * x - a2 * y;
            l[i] = x + w * (y - x);
            if (r != l) {
                x = r[i];
                y = b0 * x + rz1;
                rz1 = b1 * x - a1 * y + rz2;
                rz2 = b2 * x - a2 * y;
                r[i] = x + w * (y - x);
            }
        }
    }
    zl[0] = lz1;
    zl[1] = lz2;
    zr[0] = rz1;
    zr[1] = rz2;
    *hc_tag = HC_MAGIC | (uint32_t)c;
}

/* hicut.h: the delay's return bus (stock's {cap, len, l, r, silent, stereo}), as fx34.c fx34_mix_b2 sees it */
void hicut_ret(void *bus)
{
    const struct {
        uint32_t cap, len;
        float *l, *r;
        uint8_t silent, stereo;
    } *b = bus;
    uint8_t *m = master_block_b2();
    if (!m || !b)
        return;
    int n = (int)(b->len ? b->len : b->cap);
    if (n <= 0 || n > 4096 || b->silent)
        return;
    volatile float *z = (volatile float *)(m + HICUT_DLY_OFFSET);
    hicut((const uint8_t *)APP_FX, b->l, b->stereo ? b->r : 0, n, hicut_coef48, z, z + 2);   /* row 0: the delay */
}

/* hicut.h: FX3's / FX4's wet (fx34.c), the delay's 48 kHz coefficients, the state in their own block. A tag of 0 (the
   effect starting, fx34.c: state zeroed) starts the filter from rest at its entry at once (no fade-in from the dry wet) */
void hicut_wet48(const void *store, float *l, float *r, int n, float *z)
{
    uint32_t *tag = (uint32_t *)(z + 4);
    if (!*tag)
        *tag = HC_MAGIC | (uint32_t)entry(store);
    hicut((const uint8_t *)store, l, r, n, hicut_coef48, z, z + 2);
}

/*
 * 2.6: a Type switch (Plate <-> Room) while the reverb sounds no longer cuts its tail to silence with a click, and no
 * longer clears all 12 lines (208 KB) inside one audio block. fx2_core reads the Type through fx_type (fxtype_thunk.S):
 * with bank 2 live it gets the Type the lines hold (rv_type), so it never clears them itself, and the switch happens here:
 *   block 1    the old Type once more, faded out across the block;
 *   blocks 2-3 the lines cleared, half a block each (112 KB, 96 KB: under the delay's 128 KB, which the unit takes in
 *              a block), the wet silent;
 *   then       the new Type starts, from empty lines as before (3 blocks, 8 ms, later).
 * Without bank 2, fx2_core reads stock's lookup and switches as before.
 */
#define PARAM_TYPE 0x198
#define STEP_TAG  0x52530000u                          /* "RS" */
#define RCC_AHB4ENR (*(volatile uint32_t *)0x580244e0u)

static int rv_type(const void *store)
{
    if (!(RCC_AHB4ENR & (1u << 28)) || S->magic != MAGIC || S->alg >= ALGS)
        return fw_setting(store, PARAM_TYPE);           /* not started: fx2_core starts it with the selected Type */
    return (int)S->alg;
}

/* fxtype_thunk.S fx_type, bank 2 live: the Type a block plays. 0x198: the reverb's (above); 0x197: the delay's (fx34.c) */
int dly_type_b2(const void *store, unsigned param);
int fx_type_b2(const void *store, unsigned param)
{
    if (param == PARAM_TYPE)
        return rv_type(store);
    return dly_type_b2(store, param);
}

static void clear_bufs(float *state, int from, int to)
{
    for (int i = from; i < to; i++) {
        float *b = BUF(state, i);                       /* 8 floats a pass, two at a store, as fx2.c clear() */
        if (b)
            for (float *e = b + bufs[i].len; b < e; b += 8)
                __asm__ volatile("strd %1, %1, [%0]\n\tstrd %1, %1, [%0, #8]\n\t"
                                 "strd %1, %1, [%0, #16]\n\tstrd %1, %1, [%0, #24]" ::"r"(b), "r"(0) : "memory");
    }
}

/* fx2.c clear()'s small state: Room's positions, filters and modulation, from the start */
static void rv_restart(void)
{
    S->er_pos = 0;
    for (int k = 0; k < 4; k++)
        S->in_ap_pos[k] = 0;
    for (int k = 0; k < 8; k++) {
        S->line_pos[k] = 0;
        S->line_ap_pos[k] = 0;
        S->lp[k] = 0.0f;
    }
    for (int k = 0; k < 4; k++)
        S->lfo[k] = (uint32_t)k * 0x40000000u;
    struct fxedit *fe = fxedit_b2();
    if (fe)
        for (int k = 0; k < 8; k++)
            fe->room_len[k] = 0.0f;                     /* Room's lines start at their size */
}

static void rv_run(float *state, const float *in, float *outl, float *outr, int n, const uint8_t *store, unsigned alg)
{
    if (alg == ALG_ROOM && store) {                     /* Room only with bank 2 live and a store */
        float v_size = (float)fw_setting(store, P_SIZE) * 0.001f;
        struct room_params rp = {
            exp2_fast((v_size - 0.5f) * 2.0f),
            (float)fw_setting(store, P_MOD) * 0.02f,
            (float)fw_setting(store, P_EARLY) * 0.0005f,
            (float)fw_setting(store, P_WIDTH) * 0.001f,
        };
        room(state, in, outl, outr, n, &rp);
    }
    else
        fw_plate_core(state, in, outl, outr, n);
}

/* hicut_thunk.S rv_core, bank 2 live: the core for the Type the lines hold (S->alg, set by fx2_core), then the High
   Cut; a switch as above */
void rv_core_b2(float *state, const float *in, float *outl, float *outr, int n)
{
    if (!(((volatile uint32_t *)state)[bufs[6].word] & 1u << 29))   /* buffer 6 not at RVF_DTCM yet: still in SDRAM */
        rvf_move((volatile uint32_t *)state);           /* 2.7: the lines in fast RAM, at the first call (above) */
    const uint8_t *store = 0;
    uint8_t *obj = FX2_OBJ;
    if (obj) {
        unsigned row = (*(uint32_t *)(obj + OBJ_ID) >> 8) & 0xff;
        if (row < 5)
            store = (const uint8_t *)(APP_FX + row * 0x18u);
    }
    unsigned alg = S->alg, want = store && fw_setting(store, PARAM_TYPE) == ALG_ROOM ? ALG_ROOM : ALG_PLATE;
    uint32_t step = S->step;
    step = (step & 0xffff0000u) == STEP_TAG ? step & 0xffffu : 0;
    if (want == alg && !step)
        rv_run(state, in, outl, outr, n, store, alg);
    else if (!step) {                                   /* the old Type's last block, faded out */
        rv_run(state, in, outl, outr, n, store, alg);
        float g = 1.0f, dg = 1.0f / (float)(n > 0 ? n : 1);
        for (int i = 0; i < n; i++) {
            g -= dg;
            outl[i] *= g;
            outr[i] *= g;
        }
        S->step = STEP_TAG | 1u;
    } else {                                            /* the lines cleared, the wet silent; then the new Type */
        clear_bufs(state, step == 1 ? 0 : 9, step == 1 ? 9 : 12);
        for (int i = 0; i < n; i++)
            outl[i] = outr[i] = 0.0f;
        if (step == 1)
            S->step = STEP_TAG | 2u;
        else {
            rv_restart();
            S->alg = want;
            S->step = 0;
        }
    }
    hicut(store, outl, outr, n, hicut_coef, HC_L, HC_R);
}
