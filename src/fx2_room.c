/*
 * Room, the reverb slot's second algorithm (Type: Room). Original 1010music Blackbox, firmware 3.1.9.
 * Moved here from fx2.c in 3.3.v so it lives in flash bank 2 (build.sh BANK2_SRCS): bank 1 was down to ~2 KB and note
 * repeat needs room there. Leaf DSP: no calls out of bank 2. fx2_core (bank 1) only calls it when bank 2 is live.
 * The reverb's High Cut is here too (below, after Room): rv_core_b2 now makes the Room call.
 */
#include "fx2.h"
#include "hicut.h"
#include "hicut_coef.inc"
#include "live.h"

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
    float depth = rp->mod, er_lvl = rp->early, side = rp->width;

    unsigned ep = S->er_pos, ip[4], lpos[8], apos[8];
    float lp[8];
    uint32_t lfo[4] = {S->lfo[0], S->lfo[1], S->lfo[2], S->lfo[3]};
    for (int k = 0; k < 4; k++)
        ip[k] = S->in_ap_pos[k];
    for (int k = 0; k < 8; k++) {
        lpos[k] = S->line_pos[k];
        if (lpos[k] >= len[k])
            lpos[k] = 0;                     /* Size turned down: wrap into the shorter line */
        apos[k] = S->line_ap_pos[k];
        lp[k] = S->lp[k];
    }
    for (int i = 0; i < n; i++) {
        float x = in[i];
        er[ep] = x;
        float el = 0.0f, erv = 0.0f;
        for (int t = 0; t < ER_TAPS; t++) {
            el += er_gain[t] * er[(ep - er_tap_l[t]) & (ER_LEN - 1)];
            erv += er_gain[t] * er[(ep - er_tap_r[t]) & (ER_LEN - 1)];
        }
        ep = (ep + 1) & (ER_LEN - 1);

        float d = 0.5f * (el + erv);
        for (int k = 0; k < 4; k++)
            d = allpass(in_ap[k], &ip[k], in_ap_len[k], k < 2 ? 0.75f : 0.625f, d);

        float o[8], rd[8];
        for (int k = 0; k < 8; k++)
            rd[k] = line[k][lpos[k]];
        for (int m = 0; m < 4; m++) {        /* modulated reads: delay = len - depth - wobble, interpolated */
            int k = mod_line[m];
            lfo[m] += lfo_inc[m];
            float off = depth * (1.0f + tri(lfo[m]));
            int io = (int)off;
            float fr = off - (float)io;
            unsigned a = lpos[k] + (unsigned)io, ln = len[k];
            a = a >= ln ? a - ln : a;
            unsigned b = a + 1 >= ln ? 0 : a + 1;
            rd[k] = line[k][a] + fr * (line[k][b] - line[k][a]);
        }
        for (int k = 0; k < 8; k++) {
            float v = rd[k];
            v = allpass(lap[k], &apos[k], line_ap_len[k], 0.5f, v);
            lp[k] += lpc * (v - lp[k]);
            o[k] = lp[k] * g[k];
        }
        /* fast Hadamard 8x8, scaled 1/sqrt(8) */
        float a0 = o[0] + o[1], a1 = o[0] - o[1], a2 = o[2] + o[3], a3 = o[2] - o[3];
        float a4 = o[4] + o[5], a5 = o[4] - o[5], a6 = o[6] + o[7], a7 = o[6] - o[7];
        float b0 = a0 + a2, b1 = a1 + a3, b2 = a0 - a2, b3 = a1 - a3;
        float b4 = a4 + a6, b5 = a5 + a7, b6 = a4 - a6, b7 = a5 - a7;
        const float sc = 0.35355339f;
        float h[8] = {(b0 + b4) * sc, (b1 + b5) * sc, (b2 + b6) * sc, (b3 + b7) * sc,
                      (b0 - b4) * sc, (b1 - b5) * sc, (b2 - b6) * sc, (b3 - b7) * sc};
        float sl = 0.0f, sr = 0.0f;
        for (int k = 0; k < 8; k++) {
            line[k][lpos[k]] = d + h[k];
            lpos[k] = lpos[k] + 1 >= len[k] ? 0 : lpos[k] + 1;
            sl += out_sign_l[k] * o[k];
            sr += out_sign_r[k] * o[k];
        }
        float mid = 0.5f * (sl + sr), sd = 0.5f * (sl - sr) * side;
        /* 1.78 = +5 dB: the 3.1.o report, Room sat about 5 dB under the Plate at the same send */
        outl[i] = 1.78f * (er_lvl * el + 0.3f * (mid + sd));
        outr[i] = 1.78f * (er_lvl * erv + 0.3f * (mid - sd));
    }
    S->er_pos = ep;
    for (int k = 0; k < 4; k++)
        S->in_ap_pos[k] = (uint16_t)ip[k];
    for (int m = 0; m < 4; m++)
        S->lfo[m] = lfo[m];
    for (int k = 0; k < 8; k++) {
        S->line_pos[k] = (uint16_t)lpos[k];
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
 * Where it shows: the cell's store gets it last, after FX OUT's three (fx2_defaults_last), so stock's list fill
 * (FUN_080a50fc, every store entry in order) puts it in the 8th slot of the Plate page, bottom right, which was empty
 * (Type, Decay, Predelay, Damping | Level, Low Cut, Output). Room's page is full with its own four (the knob screen shows
 * 8 slots, FUN_080a87b6), so it is also the 4th knob of the RVB OUT page (fxout_list), bottom right: Level, Low Cut,
 * Output, Hi Cut, for either Type.
 *
 * No clicks: a new cut-off keeps the filter's state and slides the coefficients across one block (a straight line
 * between two stable biquads stays stable: the (a1, a2) stability triangle is convex); switching it on starts the
 * filter from rest and cross-fades from the unfiltered wet over one block, switching it off cross-fades back.
 * State: 4 floats + a tag word in backup SRAM, in the two gaps next to live.h's state: 0x38800a98 (L, 8 bytes:
 * fxout.c's state ends there) and 0x38800af4 (R + tag, 12 bytes: live.h's ends there, FX2_OBJ is at 0x38800b00).
 * fx2_core has switched backup SRAM on before it calls here. The tag says the state is ours and which entry it was
 * left at; anything else (a cold start, a reflash) is Off, and the state is cleared when the filter starts.
 * CPU: ~11 instructions a sample a channel when on (~160 samples a block), 0 when Off.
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
#define HC_R   ((volatile float *)0x38800af4u)          /* R z1, z2 */
#define HC_TAG (*(volatile uint32_t *)0x38800afcu)      /* HC_MAGIC | the entry the state was left at */
#define HC_MAGIC 0x48430000u                            /* "HC" */
_Static_assert(LIVE_STATE + sizeof(struct live_state) <= 0x38800af4u, "live.h's state runs into the High Cut's");

/* chopmode_b2.c chop_rows_register (bank 2 present, while the app is built): the registry is one table for every cell */
void hicut_register(void *table)
{
    fw_register_list(table, P_HICUT, "Hi Cut:", hicut_names, HICUT_OFF + 1, "fxouthicut");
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

/* One block of the core's stereo out at 29.8 kHz, in place. Audio task. */
static void hicut(const uint8_t *store, float *l, float *r, int n)
{
    int c = entry(store);
    uint32_t tag = HC_TAG;
    int p = (tag & 0xffff0000u) == HC_MAGIC && (tag & 0xffffu) < HICUT_OFF ? (int)(tag & 0xffffu) : HICUT_OFF;
    if (c == HICUT_OFF && p == HICUT_OFF)
        return;                                         /* Off: not a single sample touched */
    if (n <= 0 || !l)
        return;
    if (!r)
        r = l;
    float lz1 = HC_L[0], lz2 = HC_L[1], rz1 = HC_R[0], rz2 = HC_R[1];
    if (p == HICUT_OFF || !(sane(lz1) && sane(lz2) && sane(rz1) && sane(rz2)))
        lz1 = lz2 = rz1 = rz2 = 0.0f;                   /* starting: from rest */
    const float *k = hicut_coef[p == HICUT_OFF ? c : p];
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
        const float *t = hicut_coef[c == HICUT_OFF ? p : c];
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
    HC_L[0] = lz1;
    HC_L[1] = lz2;
    HC_R[0] = rz1;
    HC_R[1] = rz2;
    HC_TAG = HC_MAGIC | (uint32_t)c;
}

/* hicut_thunk.S rv_core, bank 2 live: the core fx2_core picked (S->alg, set there just before), then the High Cut */
void rv_core_b2(float *state, const float *in, float *outl, float *outr, int n)
{
    const uint8_t *store = 0;
    uint8_t *obj = FX2_OBJ;
    if (obj) {
        unsigned row = (*(uint32_t *)(obj + OBJ_ID) >> 8) & 0xff;
        if (row < 5)
            store = (const uint8_t *)(APP_FX + row * 0x18u);
    }
    if (S->alg == ALG_ROOM && store) {                  /* fx2_core sets Room only with bank 2 live and a store */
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
    hicut(store, outl, outr, n);
}
