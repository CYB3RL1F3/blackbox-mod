/*
 * The SEQ modulation source (V2.3): a MOD sequence's steps move a parameter. Original 1010music Blackbox, firmware
 * 3.1.9. Flash bank 2: it runs only with bank 2 live (duck_block's per-block call, rename_thunk.S's dispatcher for the
 * three slot setups, fxsend.c for the sends); without it a SEQ slot does nothing.
 *
 * A slot's source code is 0x4000 | glide << 5 | seq (stepmod.h). Each slot routed from SEQ has its own state here (in
 * the J3 block): its value (0..1, a float at + 4: what a parameter reads, like every source) and its glide. Once per
 * audio block (seqsrc_tick, from duck_block, before the engine's control tick) a state follows its sequence: the step's
 * value / 127, reached by a straight line over the glide time on the sample clock (so at any tempo), a new step
 * restarting from the value reached; glide 0.00 s: the value of the step from this block on. No sequence, one that is
 * not MOD or not playing: 0 at once. Two slots on one sequence keep their own glides.
 *
 * Where the states go (the engine's slot setups, audio task; each through rename_thunk.S, stock's own call without
 * bank 2):
 *   Sample / Multi pads   envmod.c's slot setup calls stock's FUN_08056810 through seq_setup: a SEQ slot goes in the
 *                         pad's list as velocity (so stock replaces whatever the slot held) and its source is put back
 *                         (stock's voice attach, FUN_0805623c, skips a code it does not know); the state is attached
 *                         to the pad's own copy of the parameter (pad + the voice's offset + 4), which FUN_0805623c
 *                         copies whole into every voice it starts, sources included. A slot set to anything else
 *                         gets a silent source there again (stock's attach of the new source, if any, follows).
 *   Clip / Slicer pads    envmod.c's class B setup calls stock's FUN_08067018 through seq_setup_b: both layers'
 *                         parameters, as envmod.c does for ENV (Pitch counts double there).
 *   Delay / reverb        stock's FX cell setup (FUN_080519e0, bl @0x0805218c) through seq_fx: stock's own attach for
 *                         a source object (FUN_0804e890, its path for the engine's global sources: the cell's
 *                         vtable + 0x40, as for MIDI).
 *   FX 1 - FX 4 sends     fxsend.c (GUI side) asks for a state per slot (seqsrc_send) and its send mix reads the
 *                         values (seqsrc_send_y), in the same gain law as the LFOs.
 * Granular pads: none of these (stock's Granular class has its own slot setup, which drops what it does not know),
 * so SEQ does nothing there, as ENV / LFO 2 / LFO 3.
 * States are found by their slot (owner, target, slot), so a slot set again (a project loaded again) reuses its own.
 * When the 32 for pads and FX are all taken, the pads' states whose slot no longer says SEQ (the app's cell, as
 * fxsend.c reads it) are freed first; then a new slot gets no state (and stays silent).
 */
#include <stdint.h>
#include "j3.h"
#include "stepmod.h"
#include "liverec.h"

#define FN(addr) ((addr) | 1u)
typedef void (*setup_fn)(uint8_t *pad, uint8_t *cmd);
typedef void (*attach_fn)(float amount, void *param, const void *source, int slot);
typedef void (*fxattach_fn)(uint8_t *mgr, const void *source, uint32_t cell, unsigned target, unsigned slot, int amount);
#define fw_setup     ((setup_fn)FN(0x08056810))     /* a Sample / Multi pad's slot setup (its list) */
#define fw_setup_b   ((setup_fn)FN(0x08067018))     /* a Clip / Slicer pad's */
#define fw_fx_setup  ((setup_fn)FN(0x080519e0))     /* the engine's, for a cell that is not a pad (delay, reverb) */
#define fw_attach    ((attach_fn)FN(0x0806fcd4))    /* a source onto a parameter's slot */
#define fw_fx_attach ((fxattach_fn)FN(0x0804e890))  /* a source object onto cell `cell`'s target (vtable + 0x40) */

#define SRC_VELOCITY 0xd
#define PAD_LIST 0x4ec
#define PAD_COUNT 0x54c
#define PAD_B_NOTHING 0xb70        /* class B: the source stock attaches for "none" */
#define LAYER_STEP 0x410
#define FX_MGR 0xfc00u             /* the engine's FX cells (FUN_080519e0's r0 + 0xfc00) */
#define SAMPLES_PER_GLIDE 2400.0f  /* 0.05 s at 48 kHz */
#define SEND_MIN_RAMP 480.0f       /* the sends: 10 ms at least (stock's send mix has no ramp of its own) */
#define MAX_STEP 4800u             /* a gap over 100 ms (the first block, a clock jump) counts as none */

#define APP_PADS (0x24020088u + 0x1840u)
#define CELL_MODS 0x10

#define SS_PADS 32u                /* pads and FX cells: set up by the engine (audio task) */
#define SS_SENDS 8u                /* the FX sends: by fxsend.c (GUI task) */
#define OWN_PAD 0x100u             /* + p (0..15) */
#define OWN_SEND 0x200u            /* + fxsend.c's send index (0..63) */
#define OWN_FX 0x8000u             /* | the FX cell's id (15 bits) */

struct ss {
    uint16_t owner;                /* 0 = free */
    uint16_t target;
    float value;                   /* + 4: what a parameter reads */
    float to, inc;                 /* the glide: value moves by inc a sample until it is at `to` */
    float rate;                    /* 1 / the glide in samples; 0: at once */
    int16_t last;                  /* stepmod_value last seen (its low 15 bits), -1 none */
    uint8_t slot, seq;
};
struct seqsrc {
    uint32_t pads;                 /* states 0..31 in use (written by the audio task only) */
    uint32_t sends;                /* states 32..39 in use (GUI task only) */
    uint32_t last;                 /* the sample clock at the last tick */
    struct ss s[SS_PADS + SS_SENDS];
};
_Static_assert(sizeof(struct seqsrc) <= J3_SEQSRC_BYTES, "j3.h gives the SEQ states J3_SEQSRC_BYTES");

uint8_t *j3_block_b2(void);        /* padshape.c */

static struct seqsrc *seqsrc_of(void)
{
    uint8_t *j = j3_block_b2();
    return j ? (struct seqsrc *)(j + J3_SEQSRC) : 0;
}

/* ---- the tick ---- */
static void follow(struct ss *t, float steps, int *cur, uint32_t *got)
{
    unsigned n = t->seq;
    int v = -1;
    if (n) {
        if (!(*got >> n & 1u)) {
            cur[n] = stepmod_value(n);
            *got |= 1u << n;
        }
        v = cur[n];
    }
    if (v < 0) {                                  /* no value: 0 at once */
        t->value = t->to = t->inc = 0.0f;
        t->last = -1;
        return;
    }
    if ((int16_t)(v & 0x7fff) != t->last) {      /* a new step: from where the value is now */
        unsigned x = (unsigned)v & 0xffu;
        t->last = (int16_t)(v & 0x7fff);
        t->to = (float)(x > 127u ? 127u : x) * (1.0f / 127.0f);
        t->inc = (t->to - t->value) * t->rate;
    }
    float y = t->value + t->inc * steps;
    if (t->rate == 0.0f || (t->inc >= 0.0f ? y >= t->to : y <= t->to))
        y = t->to;
    t->value = y;
}

void mon_block(uint8_t *j);         /* monitor.c: the title bar readout's look at this block */

/* duck_block, once per audio block (bank 2 live) */
void seqsrc_tick(const uint8_t *engine)
{
    struct seqsrc *q = seqsrc_of();
    if (!q)
        return;
    mon_block((uint8_t *)q - J3_SEQSRC);
    if (*(const uint16_t *)((uint8_t *)q - J3_SEQSRC + J3_FXS + 14u))   /* LIVE REC's gate (fxsend.c struct fxs lr_gate,
                                                   liverec_eng.c LR_GATE): 0 while no lane is in use, where lr_tick
                                                   would return at once */
        lr_tick(engine, (uint8_t *)q - J3_SEQSRC);   /* liverec_eng.c: REC, the takes, capture and playback */
    uint32_t now = *(const uint32_t *)engine, step = now - q->last;
    q->last = now;
    uint32_t a = q->pads, b = q->sends;
    if (!(a | b))
        return;
    float steps = step > MAX_STEP ? 0.0f : (float)step;
    int cur[17];
    uint32_t got = 0;
    for (; a; a &= a - 1u)
        follow(&q->s[__builtin_ctz(a)], steps, cur, &got);
    for (; b; b &= b - 1u)
        follow(&q->s[SS_PADS + (unsigned)__builtin_ctz(b)], steps, cur, &got);
}

/* ---- states ---- */
static float rate_of(unsigned code, float least)
{
    float g = (float)STEPMOD_SRC_GLIDE(code) * SAMPLES_PER_GLIDE;
    if (g < least)
        g = least;
    return g > 0.0f ? 1.0f / g : 0.0f;
}

/* the state of (owner, target, slot) among n from `first`, or a free one (add); -1 none */
static int find(const struct seqsrc *q, uint32_t used, unsigned first, unsigned n, uint32_t owner, unsigned target,
                unsigned slot, int add)
{
    int free_ = -1;
    for (unsigned i = 0; i < n; i++) {
        const struct ss *t = &q->s[first + i];
        if (!(used >> i & 1u)) {
            if (free_ < 0)
                free_ = (int)i;
        } else if (t->owner == owner && t->target == target && t->slot == slot)
            return (int)i;
    }
    return add ? free_ : -1;
}

/* the app's cell of pad p still has a SEQ slot on (target, slot) */
static int still_seq(unsigned p, unsigned target, unsigned slot)
{
    const uint8_t *cell = (const uint8_t *)APP_PADS + (p >> 2) * 0xf0u + (p & 3u) * 0x30u;
    const uint8_t *e = *(const uint8_t *const *)(cell + CELL_MODS);
    unsigned n = e ? *(const uint16_t *)(cell + CELL_MODS + 4) : 0u;
    for (unsigned i = 0; i < n && i < 32; i++, e += 12)
        if (*(const uint16_t *)(e + 6) == target && *(const uint16_t *)(e + 8) == slot && STEPMOD_IS_SRC(*(const uint16_t *)(e + 4)))
            return 1;
    return 0;
}

static void fill(struct ss *t, uint32_t owner, unsigned target, unsigned slot, unsigned code, float least, int fresh)
{
    if (fresh) {
        t->value = t->to = t->inc = 0.0f;
        t->last = -1;
    }
    t->target = (uint16_t)target;
    t->slot = (uint8_t)slot;
    t->seq = (uint8_t)(STEPMOD_SRC_SEQ(code) <= 16u ? STEPMOD_SRC_SEQ(code) : 0u);
    t->rate = rate_of(code, least);
    t->owner = (uint16_t)owner;
}

/* audio side: slot (owner, target, slot) now has source `code`. A SEQ code: its state (0 if none is free). Anything
   else: its state, if it had one, is freed; *had says whether it had */
static struct ss *pad_slot(uint32_t owner, unsigned target, unsigned slot, unsigned code, int *had)
{
    struct seqsrc *q = seqsrc_of();
    *had = 0;
    if (!q)
        return 0;
    int seq = STEPMOD_IS_SRC(code), i = find(q, q->pads, 0, SS_PADS, owner, target, slot, seq);
    if (i < 0 && seq) {                           /* all taken: free the pads' slots that no longer say SEQ */
        for (uint32_t m = q->pads; m; m &= m - 1u) {
            unsigned k = (unsigned)__builtin_ctz(m);
            struct ss *t = &q->s[k];
            if ((t->owner & ~0xfu) == OWN_PAD && !still_seq(t->owner & 0xfu, t->target, t->slot)) {
                q->pads &= ~(1u << k);
                t->owner = 0;
            }
        }
        i = find(q, q->pads, 0, SS_PADS, owner, target, slot, 1);
    }
    if (i < 0)
        return 0;
    struct ss *t = &q->s[i];
    int in_use = (int)(q->pads >> i & 1u);
    *had = in_use;
    if (!seq) {
        q->pads &= ~(1u << i);
        t->owner = 0;
        return 0;
    }
    fill(t, owner, target, slot, code, 0.0f, !in_use);
    q->pads |= 1u << i;
    return t;
}

static uint32_t pad_owner(const uint8_t *pad)
{
    uint32_t id = *(const uint32_t *)(pad + 0x18);
    return OWN_PAD + ((id >> 8) & 3u) * 4u + (id & 3u);
}

static const uint32_t silent[2];   /* a source that reads 0 */

/* ---- Sample / Multi pads (envmod.c env_mod_setup's calls of FUN_08056810) ---- */
static const struct {
    uint16_t target, param;        /* the voice's parameter (envmod.c's table); the pad's own copy is at + 4 */
} targets[] = {
    {2, 0x150}, {4, 0x150}, {9, 0x47c}, {10, 0x4b0}, {11, 0x448}, {0x11, 0x334}, {0x3c, 0x388}, {0x3e, 0x3bc},
    {0x40, 0x3f0}, {0x5c, 0x288}, {0x5d, 0x2bc}, {0x62, 0x184}, {0x8f, 0x1b8}, {0x90, 0x1ec}, {0x91, 0x220},
    {0x92, 0x254}, {200, 0x2f8},
};

static void setup_a(uint8_t *pad, uint8_t *cmd);
static void setup_b(uint8_t *pad, uint8_t *cmd);

/* each pad slot setup, then LIVE REC's take put back if the setup took it off its parameter (liverec_eng.c: the block
   the setup lands in plays the take, not the hand) */
void seqsrc_setup_b2(uint8_t *pad, uint8_t *cmd)
{
    setup_a(pad, cmd);
    lr_setup_end();
}

void seqsrc_setup_b_b2(uint8_t *pad, uint8_t *cmd)
{
    setup_b(pad, cmd);
    lr_setup_end();
}

static void setup_a(uint8_t *pad, uint8_t *cmd)
{
    uint16_t *source = (uint16_t *)(cmd + 0x14), code = *source;
    unsigned target = *(const uint32_t *)(cmd + 0xc) & 0xffffu, slot = *(const uint32_t *)(cmd + 0x10) & 0xffu;
    int had;
    if (lr_setup_pad(pad, cmd, 0)) {               /* liverec_eng.c: an LREC code, set up there; the slot's SEQ state goes */
        pad_slot(pad_owner(pad), target, slot, code, &had);
        return;
    }
    if (!STEPMOD_IS_SRC(code)) {
        fw_setup(pad, cmd);
        pad_slot(pad_owner(pad), target, slot, code, &had);
        if (!had)
            return;
    } else {
        *source = SRC_VELOCITY;                    /* stock replaces the slot's entry ... */
        fw_setup(pad, cmd);
        *source = code;
        uint8_t *e = pad + PAD_LIST;               /* ... which then says SEQ: stock's voice attach skips it */
        uint32_t n = *(const uint32_t *)(pad + PAD_COUNT);
        for (uint32_t i = 0; i < n && i < 8; i++, e += 12)
            if (*(uint16_t *)(e + 4) == target && e[8] == slot && *(uint16_t *)(e + 6) == SRC_VELOCITY)
                *(uint16_t *)(e + 6) = code;
    }
    struct ss *t = STEPMOD_IS_SRC(code) ? pad_slot(pad_owner(pad), target, slot, code, &had) : 0;
    float amount = (float)*(const int16_t *)(cmd + 0x16) * 0.001f;
    for (unsigned k = 0; k < sizeof targets / sizeof *targets; k++)
        if (targets[k].target == target) {
            fw_attach(t ? (target == 10 ? amount * 14.0f : amount) : 0.0f, pad + targets[k].param + 4,
                      t ? (const void *)t : (const void *)silent, (int)slot);
            break;
        }
}

/* ---- Clip / Slicer pads (envmod.c env_mod_setup_b's call of FUN_08067018) ---- */
static const struct {
    uint16_t target, param;        /* the first layer's parameter (envmod.c's table) */
} targets_b[] = {
    {2, 0x2b8}, {4, 0x2b8}, {0x11, 0x484}, {0x3c, 0x514}, {0x3e, 0x548}, {0x40, 0x57c}, {0x5c, 0x2f4}, {0x62, 0x26c},
    {200, 0x448},
};

static void setup_b(uint8_t *pad, uint8_t *cmd)
{
    unsigned code = *(const uint16_t *)(cmd + 0x14), target = *(const uint32_t *)(cmd + 0xc) & 0xffffu;
    unsigned slot = *(const uint32_t *)(cmd + 0x10) & 0xffffu;
    int had;
    struct ss *t = pad_slot(pad_owner(pad), target, slot, code, &had);
    if (lr_setup_pad(pad, cmd, 1))                 /* liverec_eng.c: an LREC code, set up there */
        return;
    if (!STEPMOD_IS_SRC(code)) {
        fw_setup_b(pad, cmd);                     /* stock attaches the new source (or its "none") to both layers */
        return;
    }
    float amount = (float)*(const int16_t *)(cmd + 0x16) * 0.001f;
    for (unsigned k = 0; k < sizeof targets_b / sizeof *targets_b; k++)
        if (targets_b[k].target == target) {
            if (target == 0x62)
                amount += amount;
            for (unsigned layer = 0; layer < 2; layer++)
                fw_attach(t ? amount : 0.0f, pad + targets_b[k].param + layer * LAYER_STEP,
                          t ? (const void *)t : (const void *)(pad + PAD_B_NOTHING), (int)slot);
            return;
        }
}

/* ---- delay / reverb (the engine's FX cell setup, FUN_080519e0) ---- */
void seqsrc_fx_b2(uint8_t *engine, uint8_t *cmd)
{
    uint16_t *source = (uint16_t *)(cmd + 0x14);
    unsigned code = *source, target = *(const uint16_t *)(cmd + 0xc), slot = *(const uint16_t *)(cmd + 0x10);
    uint32_t cell = *(const uint32_t *)(cmd + 8);
    int had;
    struct ss *t = pad_slot(OWN_FX | (cell & 0x7fffu), target, slot, code, &had);
    if (lr_setup_fx(engine, cmd))                  /* liverec_eng.c: an LREC code, set up there */
        return;
    if (t) {
        fw_fx_attach(engine + FX_MGR, t, cell, target, slot, *(const int16_t *)(cmd + 0x16));
        return;
    }
    if (STEPMOD_IS_SRC(code))
        *source = 0;                              /* no state free: the slot as "none" */
    fw_fx_setup(engine, cmd);
    *source = (uint16_t)code;
}

/* ---- the FX sends (fxsend.c) ---- */
/* GUI side: fxsend.c's send b (its s[] index), slot i (0..2) now has source `code`; 1 = it has a SEQ state */
int seqsrc_send(unsigned b, unsigned i, unsigned code)
{
    struct seqsrc *q = seqsrc_of();
    if (!q || b >= 64u || i >= 3u)
        return 0;
    int seq = STEPMOD_IS_SRC(code), k = find(q, q->sends, SS_PADS, SS_SENDS, OWN_SEND + b, 0, i, seq);
    if (k < 0)
        return 0;
    struct ss *t = &q->s[SS_PADS + (unsigned)k];
    uint32_t bit = 1u << k;
    if (!seq) {
        q->sends &= ~bit;                         /* off for the audio side first */
        t->owner = 0;
        return 0;
    }
    int fresh = !(q->sends & bit);
    if (fresh)
        t->owner = 0;                             /* not this slot's until it is filled in */
    fill(t, OWN_SEND + b, 0, i, code, SEND_MIN_RAMP, fresh);
    q->sends |= bit;
    return 1;
}

/* audio side: send b's SEQ slots, the sum of Amount x value (fxs: fxsend.c's block in the J3 block) */
float seqsrc_send_y(const uint8_t *fxs, unsigned b, const int16_t *amt)
{
    const struct seqsrc *q = (const struct seqsrc *)(fxs - J3_FXS + J3_SEQSRC);
    float y = 0.0f;
    for (uint32_t m = q->sends; m; m &= m - 1u) {
        const struct ss *t = &q->s[SS_PADS + (unsigned)__builtin_ctz(m)];
        if (t->owner == OWN_SEND + b && t->slot < 3u)
            y += (float)amt[t->slot] * t->value;
    }
    return y;
}
