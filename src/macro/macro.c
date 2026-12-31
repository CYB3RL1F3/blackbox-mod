/*
 * MAC1 .. MAC4 (macro.h). Original 1010music Blackbox, firmware 3.1.9. Bank 2, leaf code: it calls stock at fixed addresses and
 * bank 2 only.
 *
 * WHAT MOVES. The engine has four sources nobody feeds ("mod5" .. "mod8"); every stock parameter with a slot on one reads its
 * value once a block, as it reads LFO 2. A macro's setting sits in the project's EQ record (macro.h); mac_look, in the GUI frame,
 * sees it change (a knob, a finger, a CC, a load) and opens padfx.h's gate for the audio task; mac_tick then takes the value a
 * quarter of the way there a block - 90 % in 24 ms, at the end within 75 ms: a CC's steps of 0.8 % become 0.2 % at most - and
 * closes the gate. At rest nothing runs: the value stays where it is. A project that comes in sets the four at once.
 *
 * SOURCES OF ITS OWN (2.13: macro.h MAC_OWN_*). A CC turns the knob itself (ccabs.c). A MOD SEQ, the macro's LFO and
 * EXP1 .. LINR of a pad keep the gate open and are added to the knob's value, times their Amounts, then held in 0 .. 1.
 * Each is this block's: seqsrc_tick has the pads' shapes and the MOD SEQs ready before mac_tick, which works the LFO out
 * itself. A LIVE REC take that plays is the hand: it takes the knob's place, eased as the knob is.
 *
 * WHERE. Mute and Solo (the Mixer's view with its Mute flag): the four plain buttons in its side strips get this file's vtable,
 * which is stock's own on the plain Mixer. On Mute / Solo a strip is a bar like the FX grid's sends: MAC1 left above, MAC2 left
 * below, MAC3 right above, MAC4 right below, each beside its knob. A drag sets it; a tap makes the bars bright: the four knobs
 * turn the macros and no more the picked pad's Level and Pan, until the next tap. "..." opens its MOD page (macro.h
 * MAC_OWN_*); it is outlined red while a LIVE REC take on it is armed, all red while it records, as a knob's small box.
 * The strips are drawn with the layer that holds still; one that changes is drawn alone, over itself (strip_show), not the view.
 */
#include <stdint.h>
#include "macro/macro.h"
#include "padfx/padfx.h"
#include "stepmod/stepmod.h"
#include "modulation/duckpad.h"
#include "liverec/liverec.h"
#include "scripts/scr.h"

#pragma GCC optimize("no-tree-loop-distribute-patterns")

#define FN(addr) ((addr) | 1u)
typedef void (*num_fn)(void *table, int param, int type, const char *label, int min, int max, const char *xml);
typedef int (*get_fn)(const void *store, int param);
typedef void (*set_fn)(void *store, int param, int value);
typedef void (*conv_fn)(void *display, const void *surface, const uint16_t *r, void *buffer);
typedef void (*touch_fn)(uint8_t *w, const int32_t *pt, int finger);
typedef void (*draw_fn)(uint8_t *w, const uint8_t *dc);
typedef int (*msg_fn)(uint8_t *v, const uint16_t *msg);
typedef void (*vfn)(void);
#define fw_register_num ((num_fn)FN(0x0808c12c))
#define fw_get     ((get_fn)FN(0x08093e9c))          /* a store's value, 0 when it has none */
#define fw_set     ((set_fn)FN(0x08093ecc))          /* writes only an id that is there */
#define fw_add     ((set_fn)FN(0x08093ef6))
#define fw_attr    ((void *(*)(void *, const char *))FN(0x0804a4c4))        /* FindAttribute(name) */
#define fw_qint    ((int (*)(void *, int32_t *))FN(0x0804a03c))             /* its number */
#define fw_convert ((conv_fn)FN(0x08041ec0))         /* a piece of the GUI's 8-bit surface into a screen's buffer (DMA2D, waited for) */
#define fw_btn_draw ((draw_fn)FN(0x080a3b6d))        /* a plain button's own */
#define fw_btn_down ((touch_fn)FN(0x080a3835))
#define fw_btn_up  ((touch_fn)FN(0x080a3899))
#define fw_mix_msg ((msg_fn)FN(0x080b5c71))          /* the Mixer view's message handler */
#define fw_turns   ((void (*)(int32_t *, int32_t, uint32_t))FN(0x080b0cc4))    /* a knob's last turns: one more */
#define fw_speed   ((int (*)(int32_t *))FN(0x080b0ce0))                        /* ... how fast they come: 1 .. 6 */
#define fw_scroll  ((void (*)(int32_t *, int32_t))FN(0x080b0b74))
#define fw_place   ((void (*)(int32_t *, int32_t))FN(0x080b074c))
#define TICK_NOW   (**(const volatile uint32_t *const *)0x080b107cu)           /* (that code's own literal) */

#define APP        ((uint8_t *)0x24020088u)
#define APP_CHANGED 0x8cc4u                          /* the project has changes */
#define REGISTRY   (*(uint8_t *const volatile *)0x2401f4fcu)
#define R_FXSRC    0x54u
#define GUI        (*(uint8_t *const volatile *)0x24002e6cu)
#define GUI_VIEW   0x2b4u
#define GUI_REDRAW 0x2b8u                            /* the still layer is drawn in this frame */
#define GUI_SURFACE 0x274u                           /* the 8-bit surface both layers are drawn on, cleared before each */
#define DISPLAY    ((uint8_t *)0x24001facu)
#define V_MIXER    0x3e258u
#define MIXER_VT   0x080f0f10u
#define MX_MUTE    0x1e40u                           /* Mute or Solo is up */
#define MX_STRIP   0x29c8u                           /* its four side strips: plain buttons, 0xa0 apart, stock's order .. */
#define STRIP_SIZE 0xa0u
#define BTN_VT     0x080efe48u
#define W_PARENT   0x2cu
#define CC_SRC     0x8000u                           /* a slot's source from here on: a CC (ccabs.c) */
#define ENGINE_PLAYS 0x38u                           /* in the engine, a byte: the transport runs; */
#define ENGINE_EXP1 0xd604u                          /* .. EXP1's value (duck.c: pad 1's), */
#define ENGINE_SHAPE 0x64u                           /* .. from it to EXP2's, PUMP's, LINR's */
#define SOLO       ((volatile uint8_t *)0x2405ff60u)  /* solo.c struct solo_state: + 4 Solo is up, + 5 asked for */

enum { H_NONE, H_BAR, H_DRAG, H_DOTS };
#define AWAY (-32768)                                /* last[]: the finger is beside its strip */

uint8_t *j3_block_b2(void);                          /* padshape.c */
uint8_t *master_block_b2(void);                      /* padshape.c */
float pf_lfo_shape(const struct lfo *l, uint32_t phase);      /* padfx.c: lfo.c's shapes */

static const uint16_t ids[MACS] = {P_MAC1, P_MAC1 + 1u, P_MAC1 + 2u, P_MAC4};
static const char xml[MACS][8] = {"macro1", "macro2", "macro3", "macro4"};
static const char label[MACS][8] = {"MAC1:", "MAC2:", "MAC3:", "MAC4:"};
static const char name[MACS][8] = {"MAC1", "MAC2", "MAC3", "MAC4"};

/* their LFOs, each one number of four settings (macro.h) */
static const uint16_t lfo_ids[MACS] = {P_MACL1, P_MACL2, P_MACL3, P_MACL4};
static const char lfo_xml[MACS][12] = {"macro1lfo", "macro2lfo", "macro3lfo", "macro4lfo"};
#define LFO_NUMBER_TOP 0xfffff                       /* 20 bits */

enum { TRIG_FREE, TRIG_RETRIG, TRIG_ONCE };          /* lfo.c's three */
#define LFO_OFFSET_TOP 1000u                         /* Offset 100 %, */
#define LFO_OFFSET_STEP 4294967u                     /* .. one of the 1000 as phase: 1000 is just under a turn */

static inline int32_t clamp(int32_t v, int32_t lo, int32_t hi) { return v < lo ? lo : v > hi ? hi : v; }

void mac_register(void *table)
{
    for (unsigned k = 0; k < MACS; k++) {
        fw_register_num(table, ids[k], 8, label[k], 0, MAC_TOP, xml[k]);
        fw_register_num(table, lfo_ids[k], 8, label[k], 0, LFO_NUMBER_TOP, lfo_xml[k]);
    }
}

/* our entry `id` of the record: v, once; at 0 none, as savexml.c leaves out our other settings at their default: the last one takes
   its place (only ours come after stock's). 0: no place left (never, 22 of 96) */
static int record(uint8_t *st, unsigned id, int32_t v)
{
    const unsigned n = *(const uint16_t *)(st + 0xau);
    if (!v) {
        uint32_t *e = *(uint32_t *const *)(st + 4);
        for (unsigned i = MAC_STOCK; i < n; i++)
            if ((e[2u * i] & 0xffffu) == id) {
                e[2u * i] = e[2u * n - 2u];
                e[2u * i + 1u] = e[2u * n - 1u];
                *(uint16_t *)(st + 0xau) = (uint16_t)(n - 1u);
                break;
            }
        return 1;
    }
    fw_set(st, id, v);
    if (fw_get(st, id) == v)
        return 1;
    fw_add(st, id, v);
    return *(const uint16_t *)(st + 0xau) != n;
}

/* where each setting of an LFO is in its number: its lowest bit, its bits, what its list starts with, its last value */
static const struct {
    uint8_t shift, start;
    uint16_t mask, last;
} lfo_parts[MAC_L_N] = {
    [MAC_L_WAVE] = {.shift = 0, .mask = 0xf, .start = 5, .last = 11},              /* Sine+ (lfo.c's lists) */
    [MAC_L_RATE] = {.shift = 4, .mask = 0xf, .start = 5, .last = 14},              /* 1 bar */
    [MAC_L_TRIG] = {.shift = 8, .mask = 3, .start = TRIG_FREE, .last = TRIG_ONCE},
    [MAC_L_OFFSET] = {.shift = 10, .mask = 0x3ff, .start = 0, .last = LFO_OFFSET_TOP},
};

/* a setting is kept as what differs from its start value, so the start values make 0; what no list has reads as the
   start value */
int32_t mac_lfo_part(int32_t number, unsigned part)
{
    const uint32_t start = lfo_parts[part].start;
    const uint32_t value = ((uint32_t)number >> lfo_parts[part].shift & lfo_parts[part].mask) ^ start;
    return (int32_t)(value <= lfo_parts[part].last ? value : start);
}

int32_t mac_lfo_with(int32_t number, unsigned part, int32_t value)
{
    const uint32_t mask = lfo_parts[part].mask, shift = lfo_parts[part].shift;
    const uint32_t kept = (uint32_t)number & ~(mask << shift);
    return (int32_t)(kept | (((uint32_t)value ^ lfo_parts[part].start) & mask) << shift);
}

/* the number with nothing in it that no list has: only such numbers go into the project */
static int32_t lfo_clean(int32_t number)
{
    int32_t clean = 0;
    for (unsigned part = 0; part < MAC_L_N; part++)
        clean = mac_lfo_with(clean, part, mac_lfo_part(number, part));
    return clean;
}

/* the number a file's <params> give an attribute, 0 without it */
static int32_t file_number(void *params, const char *attribute)
{
    int32_t number = 0;
    void *found = fw_attr(params, attribute);
    if (found)
        fw_qint(found, &number);
    return number;
}

/* disk task: the record (the loader's own copy, on the heap) was reset just before: a file without ours leaves none,
   and each is in it once, whatever was there */
void mac_load(void *el, uint8_t *store)
{
    for (unsigned k = 0; el && k < MACS; k++) {
        record(store, ids[k], clamp(file_number(el, xml[k]), 0, MAC_TOP));
        record(store, lfo_ids[k], lfo_clean(file_number(el, lfo_xml[k])));
    }
}

/* one of our settings is v now: into the open project, which has changes then; the next frame looks at it */
static void set_in_project(unsigned id, int32_t v)
{
    uint8_t *j = j3_block_b2(), *st = (uint8_t *)MAC_STORE;
    if (j && fw_get(st, id) != v && record(st, id, v)) {
        APP[APP_CHANGED] = 1;
        EQ_LOOK(j) = 1;
    }
}

void mac_set(unsigned k, int32_t v)
{
    if (k < MACS)
        set_in_project(ids[k], clamp(v, 0, MAC_TOP));
}

int32_t mac_lfo_get(unsigned k)
{
    return k < MACS ? fw_get((const void *)MAC_STORE, lfo_ids[k]) : 0;
}

void mac_lfo_set(unsigned k, int32_t number)
{
    if (k < MACS)
        set_in_project(lfo_ids[k], lfo_clean(number));
}

void mac_watch(void)
{
    const uint8_t *st = (const uint8_t *)MAC_STORE;
    uint8_t *j;
    if ((*(const uint16_t *)(st + 0xau) > MAC_STOCK || *(const uint16_t *)(st + 0x14u)) && (j = j3_block_b2()))
        EQ_LOOK(j) = 1;
}

/* ---- the audio task ---- */
#define EACH_MACRO ((1u << MACS) - 1u)               /* the lowest four bits: a bit a macro */
#define LFO_LAST_PHASE 0xffffffffu                   /* a cycle's end */
#define LFO_LONGEST_STEP 4800u                       /* samples: a longer gap (it did not run) counts as none (lfo.c) */
#define LFO_PHASE_PER_BEAT (4294967296.0f / (60.0f * 48000.0f))     /* a sample's phase, a beat a cycle at 1 bpm */

/* the next random number, -1 .. 1: lfo.c's own row of them */
static inline __attribute__((always_inline)) float next_random(uint32_t *seed)
{
    *seed = *seed * 1664525u + 1013904223u;
    return (float)(int32_t)*seed * (1.0f / 2147483648.0f);
}

/* Random's and Drift's two numbers move up: a cycle begins */
static inline __attribute__((always_inline)) void next_cycle(struct lfo *l, uint32_t *seed)
{
    l->from = l->to;
    l->to = next_random(seed);
}

/* an LFO `step` of phase further. At its cycle's end a Once stops there, another begins the next */
static inline __attribute__((always_inline)) void advance_lfo(struct lfo *l, uint32_t step, uint32_t *seed)
{
    const uint32_t before = l->phase, after = before + step;
    l->phase = after;
    if (after >= before)
        return;
    if (l->trig == TRIG_ONCE) {
        l->done = 1;
        l->phase = LFO_LAST_PHASE;
    } else
        next_cycle(l, seed);
}

/* the LFOs of the macros in `which` (bit k) at this block, as lfo.c has a pad's: the same steps and shapes, to the bit.
   What a note is to a pad's, PLAY is to a macro's: Retrig and Once start over there */
static __attribute__((noinline, optimize("O2"))) void run_lfos(const uint8_t *engine, struct mac *m, uint32_t which)
{
    static const float beats[] = {128.0f, 64.0f, 32.0f, 16.0f, 8.0f, 4.0f, 2.0f, 4.0f / 3.0f, 1.0f,
                                  2.0f / 3.0f, 0.5f, 1.0f / 3.0f, 0.25f, 1.0f / 6.0f, 0.125f};
    const uint8_t *master = master_block_b2(), plays = engine[ENGINE_PLAYS];
    const uint32_t clock = *(const uint32_t *)engine;
    const int starts = plays && !m->was_playing;
    uint32_t samples = clock - m->lfo_clock;
    m->lfo_clock = clock;
    m->was_playing = plays;
    if (!master)
        return;
    if (samples > LFO_LONGEST_STEP)
        samples = 0;
    const float per_sample = ((const struct lfo_state *)(master + LFO_OFFSET))->bpm * LFO_PHASE_PER_BEAT;
    for (; which; which &= which - 1u) {
        struct lfo *l = &m->lfo[__builtin_ctz(which)];
        if (starts && l->trig != TRIG_FREE) {
            l->phase = 0;
            l->done = 0;
            next_cycle(l, &m->random);
        } else if (!l->done)
            advance_lfo(l, (uint32_t)(per_sample / beats[l->rate] * (float)samples), &m->random);
        l->value = pf_lfo_shape(l, l->phase + l->offset);
    }
}

#define EASE_SHARE 0.25f                             /* of what is left, a block; */
#define EASE_NEAR 0.0005f                            /* .. nearer than this: there */

/* macro k one block nearer to `to`; its two bits of *on go down when it is there */
static inline __attribute__((always_inline)) float ease(struct mac *m, unsigned k, float to, uint32_t *on)
{
    float v = m->cur[k];
    const float d = to - v;
    if ((*on >> (k + 4u) & 1u) || (d < EASE_NEAR && d > -EASE_NEAR)) {
        v = to;
        *on &= ~(0x11u << k);
    } else
        v += d * EASE_SHARE;
    m->cur[k] = v;
    return v;
}

/* macro k's value v with what its slots add, 0 .. 1 */
static inline __attribute__((always_inline)) float with_sources(const struct mac *m, unsigned k, float v)
{
    const float *const volatile *value = m->seqv[k];
    const float *amount = m->seqa[k];
#pragma GCC unroll 3
    for (unsigned i = 0; i < 3u; i++) {
        const float *source = value[i];
        if (source)
            v += amount[i] * *source;
    }
    if (v < 0.0f)
        return 0.0f;
    return v > 1.0f ? 1.0f : v;
}

/* a block with a source on some macro. A take that plays is where its macro goes, in the knob's place; it may start or
   stop in any block, so a macro with one is always on its way */
static __attribute__((noinline, optimize("O2"))) int tick_sources(const uint8_t *engine, struct mac *m)
{
    const uint32_t seq = m->seq, uses = m->uses;
    uint32_t on = m->on;
    if (uses & EACH_MACRO)
        run_lfos(engine, m, uses & EACH_MACRO);
    for (uint32_t go = (on | on >> 4 | seq) & EACH_MACRO; go; go &= go - 1u) {
        const unsigned k = (unsigned)__builtin_ctz(go);
        float to = m->to[k], v;
        if (uses & MAC_USES_TAKE(k)) {
            on |= 1u << k;
            if (*m->take_flags[k] & LR_U_PLAYING)
                to = m->take_amount[k] * *m->take_value[k];
        }
        v = (on | on >> 4) >> k & 1u ? ease(m, k, to, &on) : m->cur[k];
        MAC_VALUE(engine, k) = seq >> k & 1u ? with_sources(m, k, v) : v;
    }
    m->on = on;                                      /* (no GUI code comes in between) */
    return (int)seq;                                 /* (never 0: the next block too) */
}

/* a block with none: the macros that move, until they are there */
static __attribute__((noinline, optimize("O2"))) int tick_moving(const uint8_t *engine, struct mac *m)
{
    uint32_t on = m->on;
    for (uint32_t go = (on | on >> 4) & EACH_MACRO; go; go &= go - 1u) {
        const unsigned k = (unsigned)__builtin_ctz(go);
        MAC_VALUE(engine, k) = ease(m, k, m->to[k], &on);
    }
    m->on = on;                                      /* (as above) */
    return on != 0u;
}

__attribute__((optimize("O2"))) int mac_tick(const uint8_t *engine, uint8_t *j)
{
    struct mac *m = MAC(j);
    return m->seq ? tick_sources(engine, m) : tick_moving(engine, m);
}

/* ---- once a GUI frame ---- */
struct mslot {
    int32_t amount;
    uint16_t src, dest;
    int16_t slot;
    uint16_t _r;
};

/* where a source of macro k that is no MOD SEQ has its value; 0: it has none to add (none, a CC, which turns the knob,
   a LIVE REC take, which takes the knob's place) */
static const float *source_value(struct mac *m, unsigned k, unsigned code)
{
    const uint32_t engine = ENGINE_NOW;
    if (code == MAC_LFO_SRC)
        return &m->lfo[k].value;
    if (DP_IS(code))
        return seqsrc_pad_shape(code);
    if (!DP_IS_GLOBAL(code) || !engine)
        return 0;
    return (const float *)(engine + ENGINE_EXP1 + (DP_GLOBAL(0) - code) * ENGINE_SHAPE);
}

/* the take of a LIVE REC slot is macro k's from now on. 0: the slot has none (nothing recorded, no lane free). Another
   lane than before: none while its two addresses change, or the audio task had one lane's flags with another's value */
static int take_lane(struct mac *m, unsigned k, unsigned code, float amount)
{
    const volatile uint8_t *flags = 0;
    const float *value = lr_lane_value(code, &flags);
    if (!value || !flags)
        return 0;
    if (value != m->take_value[k]) {
        __atomic_fetch_and(&m->uses, (uint8_t)~MAC_USES_TAKE(k), __ATOMIC_SEQ_CST);
        m->take_value[k] = value;
        m->take_flags[k] = flags;
    }
    m->take_amount[k] = amount;
    return 1;
}

/* slot i of macro k is `amount` of the source `code` from now on; 0: nothing is added there */
static int bind_slot(uint8_t *j, struct mac *m, unsigned k, unsigned i, unsigned code, float amount)
{
    const float *value = m->at[k][i] ? seqsrc_send_at(j + J3_FXS, m->at[k][i]) : source_value(m, k, code);
    m->seqa[k][i] = amount;
    __asm__ volatile("" ::: "memory");
    *(const float *volatile *)&m->seqv[k][i] = value;
    return value != 0;
}

/* what macro k's three slots need of mac_tick: MAC_USES_* */
static unsigned slot_uses(struct mac *m, unsigned k, const uint16_t *code, const float *amount)
{
    unsigned uses = 0;
    for (unsigned i = 0; i < 3u; i++) {
        if (code[i] == MAC_LFO_SRC)
            uses |= MAC_USES_LFO(k);
        if (LR_IS_SRC(code[i]) && take_lane(m, k, code[i], amount[i]))
            uses |= MAC_USES_TAKE(k);
    }
    return uses;
}

/* the record's slots moved: each macro's MOD SEQs get their states (as a send's: a CC moves the knob, ccabs.c), its
   other sources their values' places */
static __attribute__((noinline)) void slots(uint8_t *j, struct mac *m, const struct mslot *e, unsigned n)
{
    unsigned was = m->seq, now = 0;
    const unsigned used = m->uses;
    unsigned uses = 0, rec_slots = 0;
    for (unsigned k = 0; k < MACS; k++) {
        uint16_t code[3];
        float amt[3];
        for (unsigned i = 0; i < 3u; i++) {
            *(volatile uint16_t *)&code[i] = 0;
            *(volatile float *)&amt[i] = 0.0f;
        }
        for (unsigned i = 0; i < n; i++)
            if (mac_index(e[i].dest) == (int)k && (unsigned)e[i].slot < 3u) {
                code[e[i].slot] = e[i].src;
                amt[e[i].slot] = (float)clamp(e[i].amount, -MAC_TOP, MAC_TOP) * 0.001f;
            }
        if (seqsrc_send(j + J3_FXS, MAC_SEND + k, code, m->at[k]))
            now |= 1u << k;
        for (unsigned i = 0; i < 3u; i++) {
            if (bind_slot(j, m, k, i, code[i], amt[i]))
                now |= 1u << k;
            if (LR_IS_SRC(code[i]))
                rec_slots |= 1u << k;
        }
        uses |= slot_uses(m, k, code, amt);
        if (uses & ~used & MAC_USES_LFO(k)) {        /* an LFO just picked starts at its beginning */
            m->lfo[k].phase = 0;
            m->lfo[k].done = 0;
        }
    }
    now |= uses >> MAC_TAKE_BIT;
    __asm__ volatile("" ::: "memory");
    m->rec_slots = (uint8_t)rec_slots;
    m->uses = (uint8_t)uses;
    m->seq = (uint8_t)now;
    const unsigned back = (was & ~now) | (used & ~uses) >> MAC_TAKE_BIT;
    if (back)
        __atomic_fetch_or(&m->on, back, __ATOMIC_SEQ_CST);     /* the knob's value again */
    if (was | now)
        pf_open(j, PF_MAC);
}

#define STORE_ENTRIES 4u                             /* in a record of settings: where they are, id and value a pair, */
#define STORE_COUNT 0xau                             /* .. how many */

/* what the record says of one of our settings, 0: nothing (ours come after stock's: a short look) */
static int32_t recorded(const uint8_t *st, unsigned id)
{
    const uint32_t *entry = *(const uint32_t *const *)(st + STORE_ENTRIES);
    const unsigned count = *(const uint16_t *)(st + STORE_COUNT);
    for (unsigned i = MAC_STOCK; entry && i < count; i++)
        if ((entry[2u * i] & 0xffffu) == id)
            return (int32_t)entry[2u * i + 1u];
    return 0;
}

/* macro k's LFO gets the settings of `number`. The first time nobody reads it yet: Random's and Drift's two numbers are
   drawn, or they would stand still for a cycle. A Trig turned lets a Once that is over go on */
static void read_lfo(struct mac *m, unsigned k, int32_t number)
{
    struct lfo *l = &m->lfo[k];
    const uint8_t trig = (uint8_t)mac_lfo_part(number, MAC_L_TRIG);
    if (!m->lfo_read[k]) {
        next_cycle(l, &m->random);
        next_cycle(l, &m->random);
    }
    m->lfo_read[k] = number + 1;
    l->wave = (uint8_t)mac_lfo_part(number, MAC_L_WAVE);
    l->rate = (uint8_t)mac_lfo_part(number, MAC_L_RATE);
    l->offset = (uint32_t)mac_lfo_part(number, MAC_L_OFFSET) * LFO_OFFSET_STEP;
    if (l->trig != trig) {
        l->trig = trig;
        *(volatile uint8_t *)&l->done = 0;           /* (after the Trig: the audio task may come in between) */
    }
}

static void strips(struct mac *m);

void mac_look(uint8_t *j)
{
    struct mac *m = MAC(j);
    const uint8_t *st = (const uint8_t *)MAC_STORE;
    const uint16_t *e = *(const uint16_t *const *)(st + 4);
    unsigned n = *(const uint16_t *)(st + 0xau), ns = *(const uint16_t *)(st + 0x14u), go = 0;
    int32_t v[MACS];
    for (unsigned k = 0; k < MACS; k++)
        *(volatile int32_t *)&v[k] = 0;              /* (never bank 1's memset: test_bank2.py) */
    for (unsigned i = MAC_STOCK; e && i < n; i++) {
        int k = mac_index(e[4u * i]);
        if (k >= 0)
            v[k] = clamp(*(const int32_t *)(e + 4u * i + 2u), 0, MAC_TOP);
    }
    for (unsigned k = 0; k < MACS; k++) {
        const int32_t number = recorded(st, lfo_ids[k]);
        if (m->lfo_read[k] != number + 1)
            read_lfo(m, k, number);
    }
    const struct mslot *s = *(const struct mslot *const *)(st + 0x10);
    uint32_t sig = 0;
    if (!s || ns > 64u)
        ns = 0;
    for (unsigned i = 0; i < ns; i++)
        sig = (sig ^ (uint32_t)s[i].amount ^ ((uint32_t)s[i].src << 16 | s[i].dest) ^ (uint32_t)s[i].slot << 8 ^ 0x5bd1u) * 0x01000193u;
    if (sig != m->sig) {
        m->sig = sig;
        slots(j, m, s, ns);
    }
    const unsigned jump = m->jump;
    m->jump = 0;
    unsigned rest = 1;
    for (unsigned k = 0; k < MACS; k++) {
        const unsigned bit = 1u << k;
        m->val[k] = (int16_t)v[k];
        if (v[k] || (m->seq & bit)) {
            rest = 0;
            if (!(m->up & bit)) {                    /* from 0: the sends that are shut and follow it are opened first (fx34.c, */
                m->up |= (uint8_t)bit;               /* the next frame), then it moves: no step */
                if (mac_opens(j, k) && !jump)
                    continue;
            }
        } else if ((m->up & bit) && !m->sent[k] && !(m->on & 0x11u * bit)) {
            m->up &= (uint8_t)~bit;                  /* it has come down: shut again */
            mac_opens(j, k);
        }
        if (v[k] != m->sent[k]) {
            m->sent[k] = (int16_t)v[k];
            m->to[k] = (float)v[k] * 0.001f;
            go |= bit;
        }
    }
    if (jump)
        go = (go | (m->on & 15u)) << 4;
    if (go) {
        __atomic_fetch_or(&m->on, go, __ATOMIC_SEQ_CST);
        pf_open(j, PF_MAC);
    }
    EQ_LOOK(j) = (uint8_t)(!rest || m->up || go || ns || n > MAC_STOCK);
    strips(m);
}

/* ---- the strips ---- */
struct surface {                                     /* the GUI's: 8 bits a pixel, its first row the glass's top one */
    uint8_t *px;
    uint16_t w, h;
    uint8_t format, turn;
};
#define ST_H 109                                     /* a strip, from its foot: "..." 22 rows, a line, the bar 86 */
#define ST_DOTS 22
#define ST_BAR 86
#define ST_ROOM (ST_BAR - 2)
#define ST_GREY 1
#define ST_INK 3
#define ST_CYAN 5
#define ST_RED 6                                     /* a LIVE REC take's (liverec_ui.c's box of a pad) */
#define ST_TAKE 25                                   /* in strip_now's word: its take, two bits */
#define ST_BLACK 14
#define ST_MARK 22                                   /* the grey needles' (ccvis.c) */
#define ST_DARK 26                                   /* dark cyan */
#define ST_MARGIN 5                                  /* a drag this near an end is at it */
#define ST_DRAG 4                                    /* a finger that moved less: a tap */
#define FONT ((const uint8_t *)0x080ecdc4u)          /* stock's 6 x 8 */

static inline uint8_t *mixer(uint8_t *gui) { return gui + V_MIXER; }
static inline uint8_t *strip_at(uint8_t *view, unsigned k) { return view + MX_STRIP + k * STRIP_SIZE; }
static int muting(const uint8_t *view) { return view[MX_MUTE] != 0; }
static inline void stir(struct mac *m) { EQ_LOOK((uint8_t *)m - J3_MAC) = 1; }       /* the strips: drawn at the next frame */

/* what strip k shows: the bar's rows, the grey line's place + 1 (0: none), the %, bright, its take; never 0 */
static uint32_t strip_now(const struct mac *m, unsigned k)
{
    uint32_t v = (uint32_t)m->val[k], line = 0, engine = ENGINE_NOW;
    const uint32_t take = m->rec_slots >> k & 1u ? mac_rec_mark(k) : MAC_TAKE_QUIET;
    if ((m->seq >> k & 1u) && engine)
        line = 1u + (uint32_t)(mac_value(engine, k) * (float)ST_ROOM + 0.5f);
    return (v * ST_ROOM + 500u) / 1000u | line << 8 | (v + 5u) / 10u << 16 | (uint32_t)m->bright << 24 |
           take << ST_TAKE | 0x80000000u;
}

/* THE SURFACE IS ONLY EVER WRITTEN, by words where stock's fills program the DMA2D and write each row's ends themselves: in SDRAM a
   store goes to memory unless its line was read (euclid_draw.c says why), so the conversion never meets an old one.
   n rows of a strip from p down: 30 pixels, the first and the last `edge`, the 28 between `in`. A strip stands at x 1 or at 288:
   1 or 0 bytes past a word */
typedef uint32_t __attribute__((may_alias)) word;
typedef uint16_t __attribute__((may_alias)) half;
static __attribute__((noinline, optimize("O2"))) uint8_t *rows(uint8_t *p, unsigned w, unsigned n, uint32_t edge, uint32_t in)
{
    in *= 0x01010101u;
    if (!((uintptr_t)p & 3u)) {
        const uint32_t first = edge | in << 8, last = (in & 0xffu) | edge << 8;
        for (; n; n--, p += w) {
            word *q = (word *)p;
            q[0] = first;
            q[1] = q[2] = q[3] = q[4] = q[5] = q[6] = in;
            *(half *)(q + 7) = (uint16_t)last;
        }
    } else if (((uintptr_t)p & 3u) == 1u) {
        for (; n; n--, p += w) {
            p[0] = (uint8_t)edge;
            *(half *)(p + 1) = (uint16_t)in;
            word *q = (word *)(p + 3);
            q[0] = q[1] = q[2] = q[3] = q[4] = q[5] = in;
            *(half *)(p + 27) = (uint16_t)in;
            p[29] = (uint8_t)edge;
        }
    }
    return p;
}

/* text t, 6 x 8, centred on a strip's 30 pixels, its top row y (from the strip's foot; `foot`: that row's first pixel); black where
   the bar's fill is bright */
static void strip_text(uint8_t *foot, unsigned w, int y, const char *t, uint32_t now)
{
    int len = 0, fill = ST_DOTS + 1 + (int)(now & 0xffu), line = (int)(now >> 8 & 0xffu);
    while (t[len])
        len++;
    uint8_t *p = foot - (uint32_t)y * w + (30 - (len * 6 - 1)) / 2;
    for (int r = 0; r < 8; r++, y--, p += w) {
        const int in = (now & 0xffu) && y <= fill && !(line && (unsigned)(y - (ST_DOTS + line)) < 2u);
        const uint8_t ink = in && (now >> 24 & 1u) ? ST_BLACK : ST_INK;
        uint8_t *q = p + 7;
        for (int c = 0; c < len; c++, q += 6)
            for (uint32_t bits = FONT[(uint32_t)(t[c] - 32) * 8u + (unsigned)r] & 0xfcu; bits; bits &= bits - 1u)
                q[-__builtin_ctz(bits)] = ink;
    }
}

/* what the "..." of a strip stands on, from its top row p down: grey; its take armed, an outline in red; it records,
   all red */
static void dots_ground(uint8_t *p, unsigned w, unsigned take)
{
    if (take == MAC_TAKE_QUIET) {
        rows(p, w, ST_DOTS, ST_GREY, ST_GREY);
        return;
    }
    p = rows(p, w, 1, ST_RED, ST_RED);
    p = rows(p, w, ST_DOTS - 2, ST_RED, take == MAC_TAKE_ARMED ? ST_GREY : ST_RED);
    rows(p, w, 1, ST_RED, ST_RED);
}

static void strip_draw(const uint8_t *w, unsigned k, uint32_t now, const struct surface *s)
{
    const int32_t *r = (const int32_t *)(w + 4);
    const uint32_t colour = now >> 24 & 1u ? ST_CYAN : ST_DARK;
    const unsigned f = now & 0xffu, line = now >> 8 & 0xffu, sw = s->w;
    unsigned pct = now >> 16 & 0xffu;
    if (s->format != 5 || s->turn != 1)
        return;
    uint8_t *foot = s->px + (uint32_t)(s->h - 1 - r[1]) * sw + r[0], *p = foot - (ST_H - 1u) * sw;
    p = rows(p, sw, 1, colour, colour);              /* the bar: its frame, what is empty of it, what is full */
    p = rows(p, sw, ST_ROOM - f, colour, ST_GREY);
    p = rows(p, sw, f + 1u, colour, colour);
    if (line)
        rows(foot - (ST_DOTS + 1u + line) * sw, sw, 2, colour, ST_MARK);
    p = rows(p, sw, 1, 0, 0);
    dots_ground(p, sw, now >> ST_TAKE & 3u);
    for (unsigned y = ST_DOTS / 2 - 2; y < ST_DOTS / 2; y++)
        for (unsigned x = 4; x < 30; x += 10)
            foot[x - y * sw] = foot[x + 1u - y * sw] = ST_INK;
    char t[5];
    unsigned i = 0;
    if (pct >= 100u)
        t[i++] = '1', pct -= 100u, t[i++] = '0';
    else if (pct >= 10u)
        t[i++] = (char)('0' + pct / 10u);
    t[i++] = (char)('0' + pct % 10u);
    t[i++] = '%';
    t[i] = 0;
    strip_text(foot, sw, ST_H - 1 - 5, name[k], now);
    strip_text(foot, sw, ST_H - 1 - 16, t, now);
    __asm__ volatile("dsb" ::: "memory");            /* in memory before the DMA2D reads it (its registers don't wait for our stores) */
}

/* that piece of the surface onto the glass: into the still layer's buffer that is up, as stock's whole picture goes (FUN_0808f7e8,
   which then counts: an even count, the second buffer is up) */
static void strip_show(const uint8_t *w, const struct surface *s)
{
    const int32_t *r = (const int32_t *)(w + 4);
    const uint16_t x = (uint16_t)r[0], y = (uint16_t)r[1];
    const uint16_t c[6] = {x, y, 30, ST_H, x, y};
    fw_convert(DISPLAY, s, c, DISPLAY + (*(const volatile uint32_t *)(DISPLAY + 0x11c) & 1u ? 0x138 : 0x144));
}

/* the strips on the glass that say something else now (not while the whole layer is about to be drawn) */
static void strips(struct mac *m)
{
    uint8_t *gui = GUI, *v = mixer(gui);
    if (!gui || *(uint8_t *const *)(gui + GUI_VIEW) != v || !muting(v) || gui[GUI_REDRAW])
        return;
    for (unsigned k = 0; k < MACS; k++) {
        const uint32_t now = strip_now(m, k);
        if (!m->drawn[k] || m->drawn[k] == now)
            continue;
        const struct surface *s = (const struct surface *)(gui + GUI_SURFACE);
        const uint8_t *w = strip_at(v, k);
        strip_draw(w, k, now, s);
        strip_show(w, s);
        m->drawn[k] = now;
    }
}

/* a strip's macro, 0 .. 3 (stock's four stand in this order), *m; -1: the plain Mixer, stock's button */
static int strip_of(const uint8_t *w, struct mac **m)
{
    const uint8_t *view = *(const uint8_t *const *)(w + W_PARENT);
    uint8_t *j = j3_block_b2();
    if (!j || !view)
        return -1;
    *m = MAC(j);
    unsigned k = (uint32_t)(w - view - MX_STRIP) / STRIP_SIZE;
    if (k >= MACS)
        return -1;
    if (muting(view))
        return (int)k;
    (*m)->drawn[k] = 0;
    (*m)->held[k] = H_NONE;
    return -1;
}

static void st_draw(uint8_t *w, const uint8_t *dc)
{
    const uint8_t *view = *(const uint8_t *const *)(w + W_PARENT);
    struct mac *m;
    int k = dc[0] || (view && muting(view)) ? strip_of(w, &m) : -1;      /* (the plain Mixer's moving layer: its own, at once) */
    if (k < 0) {
        fw_btn_draw(w, dc);
        return;
    }
    if (!dc[0])
        return;                                      /* the layer that moves: nothing of ours */
    const uint32_t now = strip_now(m, (unsigned)k);
    strip_draw(w, (unsigned)k, now, *(const struct surface *const *)(dc + 4));
    m->drawn[k] = now;
}

static void st_down(uint8_t *w, const int32_t *pt, int finger)
{
    struct mac *m;
    int k = strip_of(w, &m);
    if (k < 0) {
        fw_btn_down(w, pt, finger);
        return;
    }
    if (m->held[k])
        return;                                      /* a second finger on the same bar */
    int32_t y = pt[1] - *(const int32_t *)(w + 8);
    m->held[k] = y < ST_DOTS ? H_DOTS : H_BAR;
    m->finger[k] = finger;
    m->down[k] = m->last[k] = (int16_t)y;
}

static void st_move(uint8_t *w, const int32_t *pt, int finger)
{
    struct mac *m;
    int k = strip_of(w, &m);
    if (k < 0 || !m->held[k] || m->finger[k] != finger)
        return;
    int32_t y = pt[1] - *(const int32_t *)(w + 8), d = y - m->down[k];
    m->last[k] = (uint32_t)(pt[0] - *(const int32_t *)(w + 4)) < 30u ? (int16_t)y : AWAY;
    if (m->held[k] == H_BAR && (d >= ST_DRAG || d <= -ST_DRAG))
        m->held[k] = H_DRAG;
    if (m->held[k] != H_DRAG)
        return;
    enum { LO = ST_DOTS + 1 + ST_MARGIN, SPAN = ST_BAR - 1 - 2 * ST_MARGIN };
    mac_set((unsigned)k, (clamp(y - LO, 0, SPAN) * 100 + SPAN / 2) / SPAN * 10);
    stir(m);
}

static void st_up(uint8_t *w, const int32_t *pt, int finger)
{
    struct mac *m;
    int k = strip_of(w, &m);
    if (k < 0) {
        fw_btn_up(w, pt, finger);
        return;
    }
    if (!m->held[k] || m->finger[k] != finger)
        return;
    const unsigned was = m->held[k];
    m->held[k] = H_NONE;
    if (was == H_BAR && m->last[k] != AWAY) {        /* a tap: whose the four knobs are */
        m->bright ^= 1u;
        stir(m);
    } else if (was == H_DOTS && (uint32_t)m->last[k] < ST_DOTS) {
        if (SOLO[4])
            SOLO[5] = 1;                             /* BACK comes to Solo again (solo.c: the next Mute screen is Solo; any other
                                                        way out forgets it) */
        fxs_mod_open(*(uint8_t **)(w + W_PARENT), MAC_CELL, ids[k], 0);
    }
}

/* stock's seventeen entries, the draw and the finger ours */
#define S(x) ((vfn)(x))
static const vfn strip_vt[17] = {S(0x080a3d03), S(st_draw), S(0x080aeb1d), S(0x080aebab), S(st_down), S(st_move), S(st_up),
    S(0x080a3323), S(0x080a3759), S(0x080a3317), S(0x080aeb5f), S(0x080a331b), S(0x080aec05), S(0x080a3321), S(0x080a3773),
    S(0x080a3979), S(0x080a377d)};

/* ---- the knobs (the Mixer view's message handler: rename_thunk.S mix_msg) ---- */
#define KNOB_UNIT 40                                 /* a pad page's knob on a percent: counts a step, .. */
#define KNOB_REST 10                                 /* .. steps past each end that turn nothing */
int mix_msg_b2(uint8_t *view, const uint16_t *msg)
{
    uint8_t *j;
    if (msg[0] != 0x32 || !muting(view) || msg[6] >= MACS || !(j = j3_block_b2()) || !MAC(j)->bright)
        return fw_mix_msg(view, msg);
    struct mac *m = MAC(j);
    const unsigned k = msg[6];
    struct mac_knob *o = &m->knob[k];
    const int32_t delta = (int16_t)msg[8], v = fw_get((const void *)MAC_STORE, ids[k]);
    if (o->at != v + 1) {
        o->scroll[2] = KNOB_UNIT;
        o->scroll[4] = MAC_TOP + 2 * KNOB_REST;
        o->scroll[5] = 0;
        fw_place(o->scroll, v + KNOB_REST);
    }
    fw_turns(o->ring, delta, TICK_NOW);
    fw_scroll(o->scroll, fw_speed(o->ring) * delta);
    const int32_t to = clamp(o->scroll[3] - KNOB_REST, 0, MAC_TOP);
    o->at = to + 1;
    mac_set(k, to);
    stir(m);
    return 0;
}

/* ---- the lists, the start ---- */
static const char script_name[] = "SCRIPT";          /* its rows: scr_ui.h */
_Static_assert(MAC_PAD_SCRIPT == LR_ROW + 1u && LR_ROW + MAC_PAD_OURS == MAC_PAD_SCRIPT + 1u, "LIVE REC, then SCRIPT");

const char *const *mac_pad_names(uint8_t *j, const char *const *b1, const char *lrec)
{
    struct mac *m = MAC(j);
    if (m->names[LR_ROW] != lrec) {
        for (unsigned i = 0; i < MAC_PAD_ROW - MAC_PAD_OURS; i++)
            m->names[i + (i >= LR_ROW ? MAC_PAD_OURS : 0u)] = b1[i];
        m->names[LR_ROW] = lrec;
        m->names[MAC_PAD_SCRIPT] = script_name;
        for (unsigned k = 0; k < MACS; k++)
            m->names[MAC_PAD_ROW + k] = name[k];
    }
    return m->names;
}

/* a macro's own list (macro.h MAC_OWN_*): what each row puts in a slot (EXP1 .. LINR: pad 1's, the Pad row has the
   others), */
const uint16_t mac_own_code[MAC_OWN_N] = {
    [MAC_OWN_NONE] = 0,
    [MAC_OWN_CC] = CC_SRC,
    [MAC_OWN_LFO] = MAC_LFO_SRC,
    [MAC_OWN_SEQ] = STEPMOD_SRC,
    [MAC_OWN_LREC] = LR_SRC,
    [MAC_OWN_SCRIPT] = SCR_SRC_NONE,
    [MAC_OWN_EXP1] = DP_GLOBAL(0),
    [MAC_OWN_EXP2] = DP_GLOBAL(1),
    [MAC_OWN_PUMP] = DP_GLOBAL(2),
    [MAC_OWN_LINR] = DP_GLOBAL(3),
};
/* .. and its name, by its place in the pads' list (mac_pad_names: none, VEL, CC, LFO .. MOD SEQ, LIVE REC, SCRIPT .. EXP1) */
static const uint8_t own_name_at[MAC_OWN_N] = {
    [MAC_OWN_NONE] = 0,
    [MAC_OWN_CC] = 2,
    [MAC_OWN_LFO] = 3,
    [MAC_OWN_SEQ] = LR_ROW - 1u,
    [MAC_OWN_LREC] = LR_ROW,
    [MAC_OWN_SCRIPT] = MAC_PAD_SCRIPT,
    [MAC_OWN_EXP1] = MAC_PAD_ROW - 4u,
    [MAC_OWN_EXP2] = MAC_PAD_ROW - 3u,
    [MAC_OWN_PUMP] = MAC_PAD_ROW - 2u,
    [MAC_OWN_LINR] = MAC_PAD_ROW - 1u,
};

unsigned mac_fx_list(uint8_t *j, unsigned cell)
{
    struct mac *m = MAC(j);
    uint32_t *e = (uint32_t *)(REGISTRY + R_FXSRC * 28u);
    if (!m->fxnames[0])
        return 0;
    if (cell == MAC_CELL && m->names[0]) {
        for (unsigned i = 0; i < MAC_OWN_N; i++)
            m->ownnames[i] = m->names[own_name_at[i]];
        e[2] = (uint32_t)m->ownnames;
        return e[3] = MAC_OWN_N;
    }
    const int fx = (cell >> 8 & 0x1fu) == 3u && cell != MAC_CELL;
    e[2] = fx ? (uint32_t)m->fxnames : MAC_FX_STOCK_NAMES;
    return e[3] = fx ? MAC_FXNAMES : MAC_FX_STOCK;
}

void mac_init(uint8_t *j)
{
    struct mac *m = MAC(j);
    uint8_t *r = REGISTRY, *gui = GUI, *v = mixer(gui);
    EQ_LOOK(j) = 1;                                  /* the project the unit starts with */
    if (r && !m->fxnames[0]) {
        const uint32_t *e = (const uint32_t *)(r + R_FXSRC * 28u);
        const char *const *stock = (const char *const *)e[2];
        if (stock && e[3] == MAC_FX_STOCK) {
            for (unsigned i = 0; i < MAC_FX_STOCK; i++)
                m->fxnames[i + (i >= MAC_FX_SCRIPT ? MAC_FX_OURS : 0u)] = stock[i];
            m->fxnames[MAC_FX_SCRIPT] = script_name;
            for (unsigned k = 0; k < MACS; k++)
                m->fxnames[MAC_FX_ROW + k] = name[k];
        }
    }
    if (gui && *(const uint32_t *)v == MIXER_VT)
        for (unsigned k = 0; k < MACS; k++)
            if (*(const uint32_t *)strip_at(v, k) == BTN_VT)
                *(const vfn **)strip_at(v, k) = strip_vt;
}
