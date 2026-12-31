/*
 * A pad's Reverse (POS) modulated (2.11): CC, LFO, VEL, KEY, ENV, MOD SEQ, LIVE REC, EXP .. turn a sample round, at the
 * note's start and while it sounds. Original 1010music Blackbox, firmware 3.1.9. Flash bank 2.
 *
 * THE RULE. The slots are added up as on any knob (Amount x source); 1 is one step of a CC (1 / 127). 1 or more: On,
 * backwards. -1 or less: Off. Between the two the row says it, On or Off. A MIDI CC moves the row itself (ccabs.c), 0 Off,
 * 1 and more On, as Main+'s Filter.
 * A NOTE'S START. Stock's voice start reads the pad's Reverse byte once, for the place it starts at and its way. The sample's
 * lookup just before it is ours (wavetable_b2.c wt_find_b2): the side is written there (rv_find). A source that begins with
 * the note is not there yet: LFO 2 / 3 on Retrig start again in the next block, EXP .. LINR are at 0 until then, the pad they
 * listen to may start after this one: rv_find looks at what each will be when rv_block first looks at the note.
 * An LFO that starts again with the note (1; 2 / 3 on Retrig, Once) begins at 0 on many waves (Sine, Tri+, ExpUp), where the row
 * says it, and is past a step some blocks later: the note would turn right after its start, and end there. It starts on the side
 * its slots are going to instead (ahead), and stays there (HELD) until they are past a step, or the row is turned. So does a note
 * that still sounds when another of its pad starts LFO 2 / 3 again: on the side it has.
 * WHILE IT SOUNDS. Once a block (rv_block), each voice whose side is no more what its slots say goes the other way from
 * where it is: the next frame it reads is its last one's neighbour, as stock's Ping-Pong turns, so it does not click. Per
 * voice: a chord's notes may differ. A looped note outside its loop waits until it is in it (stock would jump to the other end).
 * A note whose first look says the other side after all begins again from there.
 * THE CARD. The way back is asked for ahead (hints, keep): the streamer keeps what a turn needs next, at rest too.
 * CLIP AND SLICER pads don't play from a voice but from stock's segments, which stay where they are in time: what is read there
 * is turned (stretch_dsp.c slip_read), and rv_side says which way, read by read. A Clip's row is a setting of its own (P_CREV).
 * A Slicer has no Reverse row: the same slots are its Direction's: On is Reversed, else the slice's own Direction.
 * A slice that follows another (Play Thru), or a Clip that waited for its place in the bar, starts without a note: LFO 2 / 3, which
 * started again in the block after the note's, are late by that when they are in time with it. Its side is theirs SETTLE blocks on.
 * Wavetable and Oscillator pads have no direction, a Multisample pad no POS page: left alone.
 * No pad with a slot: nothing of this runs (padfx.h PF_REV).
 */
#include <stdint.h>
#include "core/j3.h"
#include "modulation/lfo.h"
#include "stepmod/stepmod.h"
#include "modulation/duckpad.h"
#include "liverec/liverec.h"
#include "midi/ccabs.h"
#include "wavetable/wt_voice.h"
#include "padfx/padfx.h"
#include "scripts/scr.h"

#pragma GCC optimize("O2", "no-tree-loop-distribute-patterns")
#define FN(a) ((a) | 1u)
#define U32(p, o) (*(const volatile uint32_t *)((const uint8_t *)(p) + (o)))
#define I32(p, o) (*(const volatile int32_t *)((const uint8_t *)(p) + (o)))
#define F32(p, o) (*(const volatile float *)((const uint8_t *)(p) + (o)))
#define fw_setting    ((int (*)(const void *store, unsigned param))FN(0x08093e9c))
#define fw_post       ((int (*)(void *, uint32_t, uint32_t, int32_t, int32_t, int32_t))FN(0x0804c59c))
#define fw_lookup     ((int (*)(uint32_t pool, uint32_t pad_id, int note, int vel, uint32_t *out))FN(0x08055054))
#define fw_hint       ((void (*)(uint32_t src, int32_t frame))FN(0x0806375c))      /* the streamer: three blocks from there */
#define fw_frames     ((int32_t (*)(uint32_t src))FN(0x080636f0))
#define fw_sum        ((float (*)(const void *par))FN(0x0806fb30))
#define fw_rev_start  ((int32_t (*)(const uint8_t *A, const uint8_t *v))FN(0x08056e84))      /* where a Reverse note begins, past Start */
#define fw_clock      ((void (*)(uint32_t out[2], const uint8_t *engine))FN(0x08069c38))
#define fw_lfo_start  ((void (*)(uint8_t *lfo, const float *tempo, const uint32_t clock[2]))FN(0x0806f018))
#define fw_lfo_value  ((void (*)(uint8_t *lfo, int frames))FN(0x0806f108))
#define fw_crit_in    ((void (*)(void))FN(0x08087fd8))
#define fw_crit_out   ((void (*)(void))FN(0x08088024))
#define ENGINE_PTR    (*(const volatile uint32_t *)(0x2400a9c0u + 0x9a74u))
#define TRIGS         (*(const volatile uint16_t *)(0x2405ff70u + 14))     /* duck_thunk.S: pads a voice started on, taken by lfo_tick */
#define ENG_LAST_SEQ  0x12810u
#define ENG_TEMPO     0x18u
#define ENG_EVENTS    (0x128e0u + 4u)      /* the pads' lists of events, 0x604 bytes each (FUN_0804f4d4), pad 1's the third */
#define PADS_VT       0x080d0890u
#define fw_set        ((void (*)(void *store, unsigned param, int value))FN(0x08093ecc))
#define E_REC         0x143u               /* the engine records: a LIVE REC take, for a pad with a slot of it */
#define APP_PADS      (0x24020088u + 0x1840u)      /* the app's pad stores: + row * 0xf0 + col * 0x30 */
#define PAD_STEP      0x1390u
#define CELL_A        0xdc0u               /* a pad's Sample part, behind its Clip / Slicer part */
#define B_SLICER      0x254u
#define LAYER         0x410u
/* a Sample part */
#define P_MODE        0x8b
#define MODE_CLIP     1
#define MODE_SLICER   2
#define A_ID          0x18u
#define A_SAMPLES     0x20u
#define A_POOL        0x24u
#define A_VOICES      0x2cu
#define A_COUNT       0x6cu
#define A_START       0xf8u
#define A_LOOPS       0xfcu
#define A_LOOPE       0x100u
#define A_LENGTH      0x104u
#define A_LOOPMODE    0x108u               /* 0 None, 1 Forward, 2 Bidirect */
#define A_REVERSE     0x10cu
#define A_MULTI       0x574u
#define A_GRAN        0x589u
/* a voice */
#define VOICE         0x540u
#define VOICES        32u
#define POOL_NEXT     0xa908u              /* the number the next note gets */
#define V_NUM         8u
#define V_SRC         0xcu
#define V_POS         0x10u
#define V_FWD         0x24u
#define V_STAGE       0x2cu                /* its envelope: 0 over, 1 attack .. 4 release */
#define V_ENV         0x50u
#define V_VEL         0x88u
#define V_KEY         0x90u
#define V_START       0x1b8u               /* Start's modulation */
#define V_LFO1        0x4e8u
#define V_LFO1_VALUE  0x524u
#define L_LFO1        0x350u               /* a Clip's or a Slicer's layer: its note's LFO 1 */
#define V_GRAN        0x528u               /* where a Granular voice's grains are counted from */
#define BLOCK         128

enum { KIND_VEL, KIND_KEY, KIND_LFO1, KIND_ENV, KIND_NONE, KIND_PLAIN, KIND_LFO, KIND_SEQ, KIND_EXP };     /* the first four: the note's own */
#define STEP          (0.9f / 127.0f)      /* one step of a CC (0.9: the sum's rounding) */
#define HELD          4u                   /* rv.age: the note started on the side its LFO is going to, .. */
#define HELD_ROW      3u                   /* .. bit: its row then */
#define SETTLE        4u                   /* blocks: an LFO in time with the slices jumps 2 or 3 after a slice's first read */

uint8_t *j3_block_b2(void);
uint8_t *master_block_b2(void);
const void *pf_global(const uint8_t *engine, const uint8_t *B, unsigned code);             /* padfx.c: a source every pad shares, or of its engine part */
float pf_lfo_shape(const struct lfo *l, uint32_t phase);
const void *seqsrc_state(unsigned p, unsigned target, unsigned slot, unsigned code);       /* seqsrc.c (code 0: given back) */
float seqsrc_next(const void *state);                                                      /* seqsrc.c: a MOD SEQ state's value after its next block */
void fxs_lfo_gone(const uint8_t *j3, struct lfo_state *ls, unsigned p, unsigned gone);     /* fxsend.c */
extern const void *const wt_stream[1];                                                     /* wavetable_b2.c */

struct mslot { int32_t amount; uint16_t src, dest; int16_t slot; uint16_t _r; };
static const struct pf_src none;

/* ---- GUI ---- */
void rv_init(struct pf *f)
{
    for (unsigned p = 0; p < 16u; p++) {
        struct rv_pad *d = &f->rv.p[p];
        d->par.e[0].src = &d->row;
        d->par.e[0].amt = 1.0f;
        d->par.n = 1;
        d->par.hi = 1.0f;
    }
}

/* pad p's slots on Reverse, as read_pad (padfx.c) does its own: to the audio side when they are not what they were. The row at
   once. A CC, MIDI Vol or MIDI Pan slot ccabs.c moves the row for is no source */
void rv_read(struct pf *f, uint8_t *j, unsigned p, const uint8_t *st)
{
    struct rv *r = &f->rv;
    struct rv_pad *d = &r->p[p];
    const unsigned bit = 1u << p;
    const struct mslot *m = *(const struct mslot *const *)(st + 0x10u);
    unsigned n = m ? *(const volatile uint16_t *)(st + 0x14u) : 0u, q = 0, any = 0;
    struct pf_mail t[3];
    uint32_t sig = 1;
    for (; n && n <= 12u; n--, m++) {
        if (m->dest != P_REVERSE)
            continue;
        any = 1;
        if ((uint16_t)m->slot > 2u || !m->src || q > 2u ||
            (((m->src & 0x8000u) || (m->src | 1u) == 0x1du) && cca_moves(st, P_REVERSE, m->src)))
            continue;
        t[q].code = m->src;
        t[q].k = 0;
        t[q].slot = (uint8_t)m->slot;
        t[q].amt = m->amount;
        sig = (sig ^ (uint32_t)m->amount ^ (uint32_t)m->src << 12 ^ (uint32_t)m->slot << 9) * 0x01000193u;
        q++;
    }
    const int mode = fw_setting(st, P_MODE), row = fw_setting(st, mode == MODE_CLIP ? P_CREV : P_REVERSE) > 0;
    if (mode != MODE_SLICER || d->mode != MODE_SLICER)      /* (a Slicer's: rv_dir) */
        *(volatile float *)&d->row.v = row && mode != MODE_SLICER ? 1.0f : 0.0f;
    d->mode = (uint8_t)mode;
    const unsigned alone = mode == MODE_CLIP && row;        /* a Clip's row that is On is ours without any slot */
    any |= alone;
    sig ^= alone << 31;
    r->held = (uint16_t)(any ? r->held | bit : r->held & ~bit);
    if (sig == d->sig)
        return;
    if (!d->sig && !q && !alone) {
        d->sig = sig;
        return;
    }
    if (__atomic_load_n(&r->req, __ATOMIC_ACQUIRE) & bit) {     /* the audio side has not taken the last one: next frame */
        f->seen[p].word = 0;
        r->held |= (uint16_t)bit;                               /* (awake until it is told) */
        return;
    }
    *(volatile uint8_t *)&d->nmail = PF_BUSY;
    __asm__ volatile("" ::: "memory");
    for (unsigned i = 0; i < q; i++)
        d->mail[i] = t[i];
    __asm__ volatile("" ::: "memory");
    *(volatile uint8_t *)&d->nmail = (uint8_t)q;
    d->sig = sig;
    __atomic_fetch_or(&r->req, bit, __ATOMIC_SEQ_CST);
    pf_open(j, PF_REV);
}

/* pad 1's Clip / Slicer part, as padfx.c pad0_of: 0 while the engine is not there */
static uint8_t *pad0_of(const uint8_t *engine)
{
    uint32_t p = U32(engine, ENG_LAST_SEQ);
    for (unsigned i = 0; i < 2; i++) {
        if ((p & 3u) || p - 0xc0000000u >= 0x4000000u - 0x15000u)
            return 0;
        p = *(const uint32_t *)(p + 0x10);
    }
    return !(p & 3u) && p - 0xc0000000u < 0x4000000u - 0x15000u && *(const uint32_t *)p == PADS_VT ? (uint8_t *)p : 0;
}
static uint8_t *part_of(uint8_t *P0, unsigned p)
{
    return P0 + ((p & 3u) * 4u + (p >> 2)) * PAD_STEP;
}
/* a note of a Wavetable or Oscillator pad: its source is no sample (wt_voice.c wt_source) */
static int silent(const uint8_t *j, const uint8_t *v) { return U32(v, V_SRC) == (uint32_t)j + J3_WT + WTA_SRC; }

static void turn(uint8_t *v) { *(volatile uint8_t *)&v[V_FWD] ^= 1u; }
/* a looped note that is not in its loop yet, or any more: it can't go `want` from here. On the loop's very end it can if it has
   just come round, not if it comes there for the first time: a block later both can */
static int outside(const uint8_t *A, int want, int32_t pos)
{
    return I32(A, A_LOOPMODE) && (want ? pos <= I32(A, A_LOOPS) : pos >= I32(A, A_LOOPE));
}

/* The row was set, by hand or by a CC (stock's post to the engine, insedit.c): the pad's sounding notes go that way now. Stock
   gives the byte to the next note only. A pad with slots: rv_block does it, by the slots. Bidirect: a change turns the leg
   that plays, another tap turns it back. A note that has to be in its loop first: rv_block has the pad until it is, where there
   is a state (a CC on the row: there is); else it goes on as it was. The audio task has to wait for these few stores */
int rv_post(void *bus, uint32_t cell, uint32_t id, int32_t value, int32_t a, int32_t b)
{
    uint8_t *A = 0, *j = j3_block_b2();
    const uint32_t engine = ENGINE_PTR;
    const unsigned p = (cell >> 8 & 3u) * 4u + (cell & 3u);
    if (!(cell & ~0x303u) && j && !(engine & 3u) && engine - 0x24000000u < 0x80000u - ENG_LAST_SEQ - 4u &&
        (A = pad0_of((const uint8_t *)engine)))
        A = part_of(A, p) + CELL_A;
    const int want = value > 0, was = A ? A[A_REVERSE] : 0, sample = A && !*(A - CELL_A + 0x29u);
    const int r = fw_post(bus, cell, id, value, a, b);
    if (!A || U32(A, A_ID) != cell || A[A_MULTI])
        return r;
    struct pf *f = pf_state(j);
    struct rv *o = f ? &f->rv : 0;
    if (o && sample)                          /* (another's row is another setting: rv_row, rv_dir) */
        *(volatile float *)&o->p[p].row.v = want ? 1.0f : 0.0f;
    if (want == was || (o && (o->pads >> p & 1u)))
        return r;
    unsigned wait = 0;
    fw_crit_in();
    A[A_REVERSE] = (uint8_t)want;
    const unsigned n = U32(A, A_COUNT);
    for (unsigned i = 0; i < n && i < 16u; i++) {
        uint8_t *v = (uint8_t *)U32(A, A_VOICES + 4u * i);
        const uint32_t at = ((uint32_t)v - U32(A, A_POOL)) / VOICE;
        const int32_t pos = I32(v, V_POS);
        unsigned late = 0;
        if (at >= VOICES || !v[0] || !v[V_STAGE] || silent(j, v))
            continue;
        if (I32(A, A_LOOPMODE) == 2 || v[V_FWD] == want) {
            if (!outside(A, want, pos))
                turn(v);
            else if (o)
                late = 1;
            else if (pos == I32(A, want ? A_LOOPS : A_LOOPE))
                turn(v);
        }
        if (o) {
            o->num[at] = U32(v, V_NUM);
            o->side[at] = (uint8_t)((unsigned)want ^ late);
            o->age[at] = 3;
            wait |= late;
        }
    }
    if (wait) {
        o->p[p].A = A;
        o->p[p].part = 1;
        o->pads |= (uint16_t)(1u << p);
    }
    fw_crit_out();
    if (wait)
        pf_open(j, PF_REV);
    return r;
}

/* the app's pad `store`, if it plays in that mode */
static struct rv_pad *pad_in(const uint8_t *store, int mode)
{
    const uint32_t at = (uint32_t)store - APP_PADS;
    uint8_t *j = j3_block_b2();
    struct pf *f = j ? pf_state(j) : 0;
    return f && at < 4u * 0xf0u && fw_setting(store, P_MODE) == mode ? &f->rv.p[at / 0xf0u * 4u + at % 0xf0u / 0x30u] : 0;
}
/* a Clip's. On: into the pad, where stock's set has just found no such setting (it is in none that is Off: padfx.c shed). The audio
   side has it in its next block if the pad is with it (a slot, or On until now), else after the next frame's look */
void rv_row(uint32_t cell, int32_t value)
{
    if (cell & ~0x303u)
        return;
    uint8_t *st = (uint8_t *)APP_PADS + (cell >> 8) * 0xf0u + (cell & 3u) * 0x30u;
    struct rv_pad *d = pad_in(st, MODE_CLIP);
    if (d && value > 0 && fw_setting(st, P_CREV) <= 0) {
        pf_ensure(st, P_CREV);
        fw_set(st, P_CREV, value);
    }
    if (d)
        *(volatile float *)&d->row.v = value > 0 ? 1.0f : 0.0f;
    pf_ask();
}
/* a Slicer's, while a LIVE REC take records it: the hand, heard at once as it will be when the take plays (else 0: rv_block) */
void rv_dir(const uint8_t *store, int reversed)
{
    struct rv_pad *d = pad_in(store, MODE_SLICER);
    for (unsigned i = 0; d && i < (d->nmail & 3u); i++)
        if (LR_IS_SRC(d->mail[i].code))
            *(volatile float *)&d->row.v = reversed ? 1.0f : 0.0f;
}

/* ---- audio: the sum ---- */
/* pad q starts a note in this block: it has, or its turn is still to come (stock plays the pads one after the other, column by
   column) and its events are there. The five types that start one: a note, .. (FUN_080596b0) */
static int hits(const uint8_t *engine, unsigned q)
{
    if (TRIGS >> q & 1u)
        return 1;
    const uint8_t *l = engine + ENG_EVENTS + ((q & 3u) * 4u + (q >> 2) + 2u) * 0x604u;
    const uint32_t id = (q >> 2) << 8 | (q & 3u);
    unsigned n = U32(l, 0x600u);
    for (; n && n <= 64u; n--, l += 0x18u) {
        const uint32_t t = U32(l, 0) & 0xffu;
        if (t == 2u ? U32(l, 8u) == id && U32(l, 0xcu) < 0x80u : t == 5u || t == 0x11u || t == 0x18u || t == 0x1au)
            return 1;
    }
    return 0;
}

/* LFO 2 / 3: its phase a block (lfo.c lfo_tick) */
static uint32_t lfo_step(const struct lfo *at)
{
    static const float beats[15] = {128.0f, 64.0f, 32.0f, 16.0f, 8.0f, 4.0f, 2.0f, 4.0f / 3.0f, 1.0f,
                                    2.0f / 3.0f, 0.5f, 1.0f / 3.0f, 0.25f, 1.0f / 6.0f, 0.125f};
    const uint8_t *m = master_block_b2();
    if (!m)
        return 0;
    const float bpm = ((const struct lfo_state *)(m + LFO_OFFSET))->bpm;
    return (uint32_t)(bpm * (4294967296.0f / (60.0f * 48000.0f)) / beats[at->rate < 15u ? at->rate : 5u] * (float)BLOCK);
}
/* one that runs on (Free), after its next block */
static float lfo_next(const struct lfo *at)
{
    struct lfo l;
    l.phase = at->phase + (at->done ? 0u : lfo_step(at));     /* (stopped by Once, and Free since: it stays there) */
    l.from = l.phase < at->phase ? at->to : at->from;
    l.to = at->to;
    l.wave = at->wave;
    return pf_lfo_shape(&l, l.phase + at->offset);
}

/* a source every note of the pad shares. next: as it will be when rv_block first looks at a note that starts now */
static inline __attribute__((always_inline)) float value_of(const struct rv *r, unsigned kind, const void *src, const int next)
{
    if (!next || kind == KIND_PLAIN)
        return F32(src, 4u);
    if (kind == KIND_LFO)
        return lfo_next((const struct lfo *)src);
    if (kind == KIND_SEQ)
        return seqsrc_next(src);
    return hits(r->engine, kind - KIND_EXP) ? 1.0f : F32(src, 4u);     /* KIND_EXP + the pad it listens to */
}
/* those slots, added up */
static float common(const struct rv *r, const struct rv_pad *d, const int next)
{
    float x = 0.0f;
#pragma GCC unroll 3
    for (unsigned s = 0; s < 3u; s++) {
        const unsigned kind = d->kind[s];
        const void *src = d->par.e[s + 1u].src;
        if (kind >= KIND_PLAIN && src)
            x += d->par.e[s + 1u].amt * value_of(r, kind, src, next);
    }
    return x;
}

/* the slots on the note's own four: at[KIND_VEL .. KIND_ENV] */
static float own(const struct rv_pad *d, const float at[4])
{
    float x = 0.0f;
#pragma GCC unroll 3
    for (unsigned s = 0; s < 3u; s++)
        if (d->kind[s] <= KIND_ENV)
            x += d->par.e[s + 1u].amt * at[d->kind[s]];
    return x;
}

static inline __attribute__((always_inline)) int row_of(const struct rv_pad *d)
{
    const struct pf_src *s = (const struct pf_src *)d->par.e[0].src;     /* (0 while a take plays: liverec_eng.c has it) */
    return s && s->v > 0.5f;
}
static inline __attribute__((always_inline)) int side_of(const struct rv_pad *d, float x)
{
    return x > STEP ? 1 : x < -STEP ? 0 : row_of(d);
}

/* LFO 1 is a note's own, in its voice (a Clip's or a Slicer's: in its layer), 0x40 bytes: a copy */
static void lfo1_copy(uint32_t o[16], const uint8_t *at)
{
#pragma GCC unroll 1
    for (unsigned i = 0; i < 16u; i++)
        o[i] = U32(at, 4u * i);
}
#define O_WAVE(o)     ((uint8_t)(o)[2])
#define O_PHASE       4u
#define O_STEP        5u                   /* its phase a frame */
/* .. of the note that starts, two blocks on: stock's own functions on the copy (the voice's settings are in place, the lookup
   comes after). Its Random keeps what it had until its first cycle is over */
static float lfo1_next(const uint8_t *engine, const uint8_t *v, uint32_t o[16])
{
    uint32_t clock[2];
    lfo1_copy(o, v + V_LFO1);
    float tempo = F32(engine, ENG_TEMPO);
    fw_clock(clock, engine);
    fw_lfo_start((uint8_t *)o, &tempo, clock);
    if (O_WAVE(o) == 10u)                            /* (a cycle that ends draws from stock's rand(): not here) */
        o[O_PHASE] = o[O_STEP] = 0;
    fw_lfo_value((uint8_t *)o, BLOCK);
    fw_lfo_value((uint8_t *)o, BLOCK);
    return F32(o, 0x3cu);
}

static uint32_t a_32nd(uint32_t step) { return step > 1u << 26 ? 1u : (1u << 27) / (step + !step); }     /* of a cycle, in blocks */

/* The side the slots are GOING to, for a note that starts: the sum's, as soon as the LFOs that start again with it (LFO 2 / 3 on
   Retrig or Once, LFO 1, which only moves with its note) take it past a step, in their cycle; the other slots as they are. None
   does: the row's. -1: no such LFO, nothing is about to move. next: as value_of; n: the note's own four; o: its LFO 1, before the
   block that rv_block's (a read's) look after next sees.
   From that second look on, first = 1: the first step of an Offset of 50 or 100 % (it is a hair before the wave's jump) is no side.
   Square, Sqr+, Random only jump, once: as they are then. Drift goes on to a value the note's first block draws: it is found at the
   first look, which asks again. first: the block it begins at (SETTLE: past a jump that is still to come). A look ahead of a half more
   each time, at most a 32nd of a cycle: 1 to 9 as a rule, some 45 for an LFO that is never past a step */
static __attribute__((noinline)) int ahead(const struct rv *r, const struct rv_pad *d, unsigned p, const int next, const float n[4],
                                           uint32_t o[16], uint32_t first)
{
    struct { struct lfo l; uint32_t step, part; float amt; } m[3];
    float still = 0.0f, amt1 = 0.0f;
    unsigned k = 0;
    for (unsigned s = 0; s < 3u; s++) {
        const unsigned kind = d->kind[s];
        const void *src = d->par.e[s + 1u].src;
        const float amt = d->par.e[s + 1u].amt;
        if (kind == KIND_LFO1)
            amt1 += amt;
        else if (kind <= KIND_ENV)
            still += amt * n[kind];
        else if (kind != KIND_NONE && src) {
            const struct lfo *at = (const struct lfo *)src;
            if (kind != KIND_LFO || !at->trig) {
                still += amt * value_of(r, kind, src, next);
                continue;
            }
            struct lfo *l = &m[k].l;
            l->from = at->from;
            l->to = at->to;
            l->phase = at->phase;
            l->wave = at->wave;
            l->trig = at->trig;
            l->offset = at->offset;
            m[k].amt = amt;
            m[k].step = at->done ? 0u : lfo_step(at);
            if (TRIGS >> p & 1u) {               /* it starts again in this block's lfo_tick */
                l->phase = 0;
                l->from = l->to;
                m[k].step = lfo_step(at);
            }
            m[k].part = a_32nd(m[k].step);
            const uint64_t on = (uint64_t)m[k].step * first + l->phase;
            l->phase = (uint32_t)on;
            if (on >> 32) {                      /* into its next cycle: Random and Drift go to their next draw; Once: over */
                l->from = l->to;
                if (l->trig == 2u) {
                    l->phase = 0xffffffffu;
                    m[k].step = 0;
                }
            }
            k++;
        }
    }
    if (!k && amt1 == 0.0f)
        return -1;
    const uint32_t step1 = o[O_STEP] * BLOCK, phase1 = o[O_PHASE] + step1 * (first - 1u);
    const uint32_t part1 = a_32nd(step1);
    const int jumps1 = O_WAVE(o) == 3u || O_WAVE(o) == 7u || O_WAVE(o) == 10u;
    for (uint32_t t = 0, by;; t += by) {
        float x = still;
        by = 0;                              /* (0: no LFO has more to say) */
        for (unsigned i = 0; i < k; i++) {
            const struct lfo *l = &m[i].l;
            const int jumps = l->wave - 6u < 3u;
            const uint64_t at = l->phase + (uint64_t)m[i].step * (jumps ? 0u : t);
            uint32_t phase = (uint32_t)at;
            if (!(at >> 32))
                by = jumps || (by && by < m[i].part) ? by : m[i].part;
            else if (l->trig == 2u || l->wave >= 8u)     /* over, or on to what is not drawn yet */
                phase = 0xffffffffu;
            x += m[i].amt * pf_lfo_shape(l, phase + l->offset);
        }
        if (amt1 != 0.0f) {
            const uint64_t on = (uint64_t)step1 * (jumps1 ? 0u : t);
            o[O_PHASE] = phase1 + (uint32_t)on;
            fw_lfo_value((uint8_t *)o, 0);
            x += amt1 * F32(o, 0x3cu);
            if (!jumps1 && !(on >> 32))
                by = by && by < part1 ? by : part1;
        }
        if (x > STEP || x < -STEP)
            return x > 0.0f;
        if (!by || t > 300000u)
            return row_of(d);
        by = by < (t + 2u) >> 1 ? by : (t + 2u) >> 1;
    }
}

/* A note starts on voice v: its side, where stock is about to read it */
void rv_find(const struct pf *cf, uint32_t id, int note, int vel, const uint8_t *v)
{
    struct pf *f = (struct pf *)(uintptr_t)cf;
    struct rv *r = &f->rv;
    const unsigned p = (id >> 8 & 3u) * 4u + (id & 3u);
    if (!(r->pads >> p & 1u))
        return;
    const struct rv_pad *d = &r->p[p];
    uint8_t *A = d->A;
    if (!A || U32(A, A_ID) != id)
        return;
    if (A[A_MULTI]) {                /* it has no Reverse to turn: its row's, not what the pad's last note left */
        A[A_REVERSE] = (uint8_t)row_of(d);
        return;
    }
    const uint32_t pool = U32(A, A_POOL), at = ((uint32_t)v - pool) / VOICE;
    if (at >= VOICES)
        return;
    float n[4] = {(float)vel * 0.01f - 1.0f, (float)(note - 60) / 60.0f, 0.0f, 1.0f};
    uint32_t o[16];
    o[2] = o[O_PHASE] = o[O_STEP] = 0;
    for (unsigned s = 0; s < 3u; s++)
        if (d->kind[s] == KIND_LFO1) {
            n[KIND_LFO1] = lfo1_next(r->engine, v, o);
            break;
        }
    int want = ahead(r, d, p, 1, n, o, 1);
    r->age[at] = want < 0 ? 0u : HELD | (unsigned)row_of(d) << HELD_ROW;
    if (want < 0)
        want = side_of(d, common(r, d, 1) + own(d, n));
    A[A_REVERSE] = (uint8_t)want;
    r->num[at] = U32(pool, POOL_NEXT);
    r->side[at] = (uint8_t)want;
}

/* ---- audio: the notes that sound ---- */
/* the note was started on the wrong side (what its slots read came one block late): from the other end instead, as stock's voice
   start works the place out (0x08058978) */
static __attribute__((noinline)) void start_over(const uint8_t *A, uint8_t *v, int want)
{
    const uint32_t src = U32(v, V_SRC);
    const int32_t n = fw_frames(src);
    int32_t at = I32(A, A_START) + (int32_t)((float)n * fw_sum(v + V_START));
    if (want)
        at += fw_rev_start(A, v);
    at = at >= n ? n - 1 : at;
    at = at < 0 ? 0 : at;
    *(volatile int32_t *)(v + V_POS) = at;
    *(volatile int32_t *)(v + V_POS + 4u) = 0;
    if (A[A_GRAN]) {
        *(volatile int32_t *)(v + V_GRAN) = at;
        *(volatile int32_t *)(v + V_GRAN + 4u) = 0;
    }
    *(volatile uint8_t *)&v[V_FWD] = (uint8_t)(want ^ 1);
}

static int32_t before(int32_t frame, int32_t by) { return frame > by ? frame - by : 0; }

/* the pad at rest: what its next note may start with, forwards or backwards, stays in the streamer (three blocks of 8,192 frames
   a call; the last frame's own block is the third from 0x4000 before it) */
static __attribute__((noinline)) void keep(const uint8_t *A, const uint8_t *j)
{
    const uint32_t id = U32(A, A_ID);
    uint32_t src = 0;
    if (A[A_MULTI] || wt_source((uint8_t *)(uintptr_t)j + J3_WT, id, wt_stream) || !fw_lookup(U32(A, A_SAMPLES), id, 60, 127, &src) || !src || fw_frames(src) < 1)
        return;
    const int32_t s = I32(A, A_START), e = s + I32(A, A_LENGTH);
    fw_hint(src, s);
    fw_hint(src, before(s, 0x6000));
    fw_hint(src, before(e, 0x4000));
    if (I32(A, A_LOOPMODE))
        fw_hint(src, before(I32(A, A_LOOPE), 0x4000));
}

/* ... and a sounding note: what the other way reads next */
static __attribute__((noinline)) void hints(const uint8_t *A, const uint8_t *v, int32_t pos)
{
    const uint32_t src = U32(v, V_SRC);
    if (v[V_FWD])
        fw_hint(src, before(pos, 0x6000));
    else {
        fw_hint(src, pos);
        if (I32(A, A_LOOPMODE))
            fw_hint(src, before(I32(A, A_LOOPE), 0x4000));
    }
}

/* a note of pad p has started since lfo.c's last tick, and LFO 2 / 3 on Reverse starts again with it: in the next */
static __attribute__((noinline)) int starts_again(const struct rv_pad *d)
{
    for (unsigned s = 0; s < 3u; s++)
        if (d->kind[s] == KIND_LFO && d->par.e[s + 1u].src && ((const struct lfo *)d->par.e[s + 1u].src)->trig)
            return 1;
    return 0;
}
static inline __attribute__((always_inline)) int again(const struct rv_pad *d, unsigned p) { return (TRIGS >> p & 1u) && starts_again(d); }

/* -> 1: a turn waits */
static int voices(struct rv *r, struct rv_pad *d, uint8_t *A, const uint8_t *j, unsigned p)
{
    const unsigned n = U32(A, A_COUNT), beat = r->beat + p * 4u;
    int wait = 0;
    if (!n) {
        if (!(beat & 63u))
            keep(A, j);
        return 0;
    }
    if (n > 16u)
        return 0;
    const uint32_t pool = U32(A, A_POOL);
    const float shared = common(r, d, 0);
    const int all = side_of(d, shared), hold = again(d, p);
    const unsigned held = d->moves;
    for (unsigned i = 0; i < n; i++) {
        uint8_t *v = (uint8_t *)U32(A, A_VOICES + 4u * i);
        const uint32_t at = ((uint32_t)v - pool) / VOICE;
        if (at >= VOICES || !v[0] || !v[V_STAGE] || r->num[at] != U32(v, V_NUM))
            continue;
        const unsigned mark = r->age[at], age = mark & 3u;
        if (age < 3u)
            r->age[at] = (uint8_t)(mark + 1u);
        if (!age)
            continue;                        /* its sources are still what they were as it started: rv_find has seen past them */
        float n4[4], x = shared;             /* (n4: read for the kinds that make d->need, no other) */
        int want = all;
        if (d->need) {                       /* (ENV: a note in its attack sounds, however slow) */
            n4[KIND_VEL] = F32(v, V_VEL);
            n4[KIND_KEY] = F32(v, V_KEY);
            n4[KIND_LFO1] = F32(v, V_LFO1_VALUE);
            n4[KIND_ENV] = v[V_STAGE] == 1u ? 1.0f : F32(v, V_ENV);
            x += own(d, n4);
            want = side_of(d, x);
        }
        if (mark & held) {
            if (age == 1u) {                 /* the first look: once more, by what its slots are now */
                uint32_t o[16];
                lfo1_copy(o, v + V_LFO1);
                want = ahead(r, d, p, 0, n4, o, 1);
                want = want < 0 ? r->side[at] : want;
            } else if (x <= STEP && x >= -STEP && (unsigned)row_of(d) == mark >> HELD_ROW)
                want = r->side[at];          /* its LFO is still on its way */
            else
                r->age[at] = 3;
        }
        if (hold && age > 1u)                /* it stays on this look's side while the LFO is on its way from 0 again */
            r->age[at] = (uint8_t)(3u | HELD | (unsigned)row_of(d) << HELD_ROW);
        const int32_t pos = I32(v, V_POS);
        if (want != r->side[at]) {
            if (age == 1u) {
                start_over(A, v, want);
                r->side[at] = (uint8_t)want;
            } else if (!outside(A, want, pos)) {
                turn(v);
                r->side[at] = (uint8_t)want;
            } else
                wait = 1;
        }
        if (!((beat + at) & 7u))
            hints(A, v, pos);
    }
    return wait;
}

/* ---- audio: the slots ---- */
/* .. of the sources that seqsrc_state knows: what value_of does with this one. A script's value is the coming block's already
   (scr_eng.c, THE CLOCK): read as it is */
static inline __attribute__((always_inline)) unsigned kind_of(unsigned code)
{
    if (DP_IS(code))
        return KIND_EXP + DP_PAD(code);
    return SCR_IS_SRC(code) ? KIND_PLAIN : KIND_SEQ;
}

static __attribute__((noinline)) void bind(const uint8_t *engine, const uint8_t *j, struct pf *f, uint8_t *B, unsigned p)
{
    struct rv *r = &f->rv;
    struct rv_pad *d = &r->p[p];
    const unsigned bit = 1u << p, nmail = d->nmail > 3u ? 0u : d->nmail;
    unsigned seqs = 0, lfos = 0, had = r->lfos >> (p * 2u) & 3u, need = 0, moves = 0;
    uint8_t *m = master_block_b2();
    struct lfo_state *ls = m ? (struct lfo_state *)(m + LFO_OFFSET) : 0;
    d->A = B + CELL_A;
    d->part = B[0x29] ? 2u : 1u;
    if (d->part == 1u)                               /* a Clip or a Slicer until now: its reads go through slip_read no more */
        slip_pad(&r->slip, r->beat, p, 0, 0);
    for (unsigned i = 0; i < nmail; i++)
        if (STEPMOD_IS_SRC(d->mail[i].code))
            seqs |= 1u << d->mail[i].slot;
    for (unsigned s = 0; s < 3u; s++) {
        d->par.e[s + 1u].src = 0;
        d->par.e[s + 1u].amt = 0.0f;
        d->kind[s] = KIND_NONE;
        if (d->seqs & ~seqs & 1u << s)               /* a MOD SEQ slot no more: its state is given back */
            seqsrc_state(p, P_REVERSE, s, 0);
    }
    d->seqs = (uint8_t)seqs;
    for (unsigned i = 0; i < nmail; i++) {
        const unsigned code = d->mail[i].code, s = d->mail[i].slot;
        const void *src = &none;
        unsigned kind;
        if (LR_IS_SRC(code)) {                       /* below, once the others are in place */
            d->kind[s] = KIND_PLAIN;
            continue;
        }
        if (code == 0x0du || code == 0x0eu || code == 4u || code == 1u) {
            kind = code == 0x0du ? KIND_VEL : code == 0x0eu ? KIND_KEY : code == 4u ? KIND_LFO1 : KIND_ENV;
            need = 1;
        } else if (code == 5u || code == 6u) {
            kind = KIND_LFO;
            src = ls ? &ls->l[p][code - 5u] : 0;
            lfos |= src ? 1u << (code - 5u) : 0u;
        } else if ((src = pf_global(engine, B, code)) != 0)
            kind = DP_IS_GLOBAL(code) ? KIND_EXP : KIND_PLAIN;
        else {
            src = seqsrc_state(p, P_REVERSE, s, code);
            kind = kind_of(code);
        }
        if (!src)
            continue;
        d->kind[s] = (uint8_t)kind;
        d->par.e[s + 1u].src = src;
        d->par.e[s + 1u].amt = (float)d->mail[i].amt * 0.001f;
        if ((kind == KIND_LFO || kind == KIND_LFO1) && d->mail[i].amt)
            moves = HELD;
    }
    unsigned n = 0;
    for (unsigned s = 0; s < 4u; s++)
        if (d->par.e[s].src)
            d->par.ord[n++] = (uint8_t)s;
    d->par.n = n;
    d->need = (uint8_t)need;
    d->moves = (uint8_t)moves;                       /* (0: no note is held any more, it goes back to its row) */
    r->lfos = (r->lfos & ~(3u << (p * 2u))) | lfos << (p * 2u);
    f->lent = r->lfos | f->gr.lfos | f->tx.lfos;     /* (padfx.c lfos_whose) */
    if ((had & ~lfos) && ls)                         /* LFO 2 / 3 no longer read here: worked out no more */
        fxs_lfo_gone(j, ls, p, had & ~lfos);
    if (!(r->pads & bit)) {                          /* the pad's first: its notes go the way they went */
        const uint8_t *A = d->A;
        const uint32_t pool = U32(A, A_POOL), c = A[A_MULTI] ? 0u : U32(A, A_COUNT);
        for (unsigned i = 0; i < c && i < 16u; i++) {
            const uint8_t *v = (const uint8_t *)U32(A, A_VOICES + 4u * i);
            const uint32_t at = ((uint32_t)v - pool) / VOICE;
            if (at >= VOICES || silent(j, v))
                continue;
            r->num[at] = U32(v, V_NUM);
            r->side[at] = I32(A, A_LOOPMODE) == 2 ? A[A_REVERSE] : v[V_FWD] ^ 1u;
            r->age[at] = 3;
        }
    }
    r->pads |= (uint16_t)bit;
    for (unsigned i = 0; i < nmail; i++) {
        const struct pf_mail *t = &d->mail[i];
        if (!LR_IS_SRC(t->code))
            continue;
        uint8_t *P = d->part == 2u ? B : B + CELL_A;     /* the slot's setup, as the control tick would hand it over */
        struct { uint32_t type, z4, id, target, slot; uint16_t code; int16_t amt; } c =
            {0x3a, 0, U32(P, 0x18u), P_REVERSE, t->slot, t->code, (int16_t)t->amt};
        lr_setup_pad(P, (uint8_t *)&c, 1);
        lr_setup_end();
    }
}

/* LFO 2 / 3 run while a slot here reads them: before padfx.c's tick, which would otherwise run its own alone (lfos_quiet) */
void rv_lfos(const struct pf *f)
{
    uint8_t *m = f->rv.lfos ? master_block_b2() : 0;
    if (m)
        ((struct lfo_state *)(m + LFO_OFFSET))->active |= f->rv.lfos;
}

void rv_block(const uint8_t *engine, struct pf *f)
{
    struct rv *r = &f->rv;
    uint8_t *P0 = pad0_of(engine), *j = j3_block_b2();
    if (!P0 || !j)
        return;
    r->beat++;
    r->engine = engine;
    const unsigned req = __atomic_load_n(&r->req, __ATOMIC_ACQUIRE);
    for (unsigned go = r->pads | req; go; go &= go - 1u) {
        const unsigned p = (unsigned)__builtin_ctz(go), bit = 1u << p;
        uint8_t *B = part_of(P0, p);
        struct rv_pad *d = &r->p[p];
        if ((req & bit) || (d->part != (B[0x29] ? 2u : 1u) && !(d->nmail & PF_BUSY))) {     /* new slots, or the pad plays with
                                                                                                its other part */
            bind(engine, j, f, B, p);
            __atomic_fetch_and(&r->req, (uint16_t)~bit, __ATOMIC_SEQ_CST);
        }
        int last = !d->nmail;                       /* no slot any more: the row alone, until the notes are as it says */
        if (d->part == 1u) {
            if (voices(r, d, B + CELL_A, j, p))
                last = 0;
            if (last)
                B[CELL_A + A_REVERSE] = (uint8_t)row_of(d);
        } else {
            if (B[B_SLICER] && !engine[E_REC])
                *(volatile float *)&d->row.v = 0.0f;
            if (slip_pad(&r->slip, r->beat, p, B, !last || (!B[B_SLICER] && row_of(d))))
                last = 0;
        }
        if (last)
            r->pads &= (uint16_t)~bit;
    }
}

int rv_side(unsigned p, const uint8_t *B, unsigned L, struct slip_lay *y, int start)
{
    const uint8_t *j = j3_block_b2(), *l = B + L * LAYER;
    const struct pf *f = j ? pf_state(j) : 0;
    if (!f || !(f->rv.pads >> p & 1u))
        return 0;
    const struct rv *r = &f->rv;
    const struct rv_pad *d = &r->p[p];
    const uint32_t age = r->beat - y->beat;
    float n[4] = {0.0f, 0.0f, 0.0f, 0.0f};
    if (d->need) {
        n[KIND_VEL] = F32(l, 0x2acu);
        n[KIND_KEY] = F32(l, 0x2b4u);
        n[KIND_LFO1] = F32(l, L_LFO1 + 0x3cu);
        n[KIND_ENV] = (TRIGS >> p & 1u) || l[0x4bcu] == 1u ? 1.0f : F32(l, 0x4e0u);
    }
    if (!d->moves)
        y->held = 0;
    if (start || (y->held && age < (y->held == 2u ? SETTLE : 2u))) {     /* as rv_find; the first look, as voices */
        if (!start && (!age || y->held == 2u))
            return y->side;
        const int noted = TRIGS >> p & 1u;
        uint32_t o[16];
        lfo1_copy(o, l + L_LFO1);
        if (start && noted)                              /* (its first block has moved LFO 1 once, LFO 2 / 3 start again after it) */
            o[O_PHASE] += o[O_STEP] * BLOCK;
        const int want = ahead(r, d, p, start, n, o, start && !noted ? SETTLE : 1u);
        if (start) {
            y->beat = r->beat;
            y->held = want < 0 ? 0 : noted ? 1 : 2;
            y->row = (uint8_t)row_of(d);
        }
        if (want >= 0) {
            y->side = (uint8_t)want;
            return want;
        }
    }
    const float x = common(r, d, start) + own(d, n);
    if (y->held) {
        if (x <= STEP && x >= -STEP && row_of(d) == y->row)
            return y->side;
        y->held = 0;
    }
    const int side = side_of(d, x);
    if (again(d, p)) {                                   /* another note, in this block: as voices */
        y->held = 1;
        y->side = (uint8_t)side;
        y->row = (uint8_t)row_of(d);
        y->beat = r->beat - SETTLE;
    }
    return side;
}
