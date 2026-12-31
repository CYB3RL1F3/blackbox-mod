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
 *   Sample / Multi pads   (Granular ones too: the same class of engine pad) envmod.c's slot setup calls stock's FUN_08056810 through seq_setup: a SEQ slot goes in the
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
 *   FX 3 / FX 4 knobs     (2.13) set up on the same way; no module of stock's reads them, fx34.c does (seqsrc_fx_value).
 *   FX 1 - FX 4 sends     fxsend.c (GUI side) asks for a state per SEQ slot (seqsrc_send) and its send mix reads the
 *                         values (seqsrc_send_y), in the same gain law as the LFOs. (2.7: 32 for the sends, 8 in
 *                         struct seqsrc and 24 in J3_SEQX.)
 *   A pad's second filter and delay (2.9): their slots never reach those setups (own_setup): padfx.c reads them from
 *                         the app's cell, asks for their states (seqsrc_state) and gives them back.
 *   SCRIPT (2.13, scr.h): a slot that says a script goes the same ways to the same places and reads the script's own value
 *                         (scr_value; slot_source, the one place that knows both): it needs no state. On a send or a macro
 *                         it has one all the same, for the 10 ms that a jump takes there (follow_script).
 * States are found by their slot (owner, target, slot), so a slot set again (a project loaded again) reuses its own.
 * When the 32 for pads and FX are all taken, the pads' states whose slot no longer says SEQ (the app's cell, as
 * fxsend.c reads it) are freed first; then a new slot gets no state (and stays silent).
 *
 * 2.7: EXP1 / EXP2 / PUMP / LINR triggered by pad 2..16 (duckpad.h, the MOD page's Pad row). seqsrc_fx_b2 runs on
 * every slot command (stock's FUN_080519e0 is the engine's first stop for each, bl @0x0805218c): a per-pad code gets
 * its own envelope attached by stock's own path for a global source (FUN_0804e890, what FUN_080519e0 does for 0x12
 * with engine + 0xd600), so it works on every cell where EXP1 works and nowhere else; the message is then left with
 * pad 1's stock code, so every module handler that sees it next (FUN_0805f32c's broadcast) treats it as EXP1.
 */
#include <stdint.h>
#include "core/j3.h"
#include "stepmod/stepmod.h"
#include "liverec/liverec.h"
#include "modulation/lfo.h"
#include "modulation/duckpad.h"
#include "midi/ccabs.h"
#include "files/saveload.h"
#include "padfx/padfx.h"
#include "macro/macro.h"
#include "clips/clipspd.h"
#include "scripts/scr.h"

#define FN(addr) ((addr) | 1u)
typedef void (*setup_fn)(uint8_t *pad, uint8_t *cmd);
typedef void (*attach_fn)(float amount, void *param, const void *source, int slot);
typedef void (*fxattach_fn)(uint8_t *mgr, const void *source, uint32_t cell, unsigned target, unsigned slot, int amount);
#define fw_setup     ((setup_fn)FN(0x08056810))     /* a Sample / Multi pad's slot setup (its list) */
#define fw_setup_b   ((setup_fn)FN(0x08067018))     /* a Clip / Slicer pad's */
#define fw_fx_setup  ((setup_fn)FN(0x080519e0))     /* the engine's, for a cell that is not a pad (delay, reverb) */
#define fw_attach    ((attach_fn)FN(0x0806fcd4))    /* a source onto a parameter's slot */
#define fw_fx_attach ((fxattach_fn)FN(0x0804e890))  /* a source object onto cell `cell`'s target (vtable + 0x40) */

#define fw_crit_in ((void (*)(void))FN(0x08087fd8))      /* vPortEnterCritical */
#define fw_crit_out ((void (*)(void))FN(0x08088024))     /* vPortExitCritical */

#define SRC_VELOCITY 0xd
#define PAD_LIST 0x4ec
#define PAD_COUNT 0x54c
#define PAD_B_NOTHING 0xb70        /* class B: the source stock attaches for "none" */
#define LAYER_STEP 0x410
#define FX_MGR 0xfc00u             /* the engine's FX cells (FUN_080519e0's r0 + 0xfc00) */
#define CELL_DELAY 0x400u          /* the first cell id that is no pad's: the Delay, the Reverb, the sequences (0x10000 ..) */
#define SAMPLES_PER_GLIDE 2400.0f  /* 0.05 s at 48 kHz */
#define SEND_MIN_RAMP 480.0f       /* the sends: 10 ms at least (stock's send mix has no ramp of its own) */
#define MAX_STEP 4800u             /* a gap over 100 ms (the first block, a clock jump) counts as none */

#define APP_PADS (0x24020088u + 0x1840u)
#define CELL_MODS 0x10

#define SS_PADS 32u                /* pads and FX cells: set up by the engine (audio task) */
#define SS_SENDS 8u                /* the FX sends: by fxsend.c (GUI task); 8 here, */
#define SS_SENDS_ALL 32u           /* 2.7: 24 more in J3_SEQX (j3.h): a state for 32 SEQ slots on the sends */
#define OWN_PAD 0x100u             /* + p (0..15) */
#define OWN_SEND 0x200u            /* + fxsend.c's send index (0..63), macro.h MAC_SEND + a macro's (64..67) */
#define OWN_FX 0x8000u             /* | the FX cell's id (15 bits) */

struct ss {
    uint16_t owner;                /* 0 = free */
    uint16_t target;
    float value;                   /* + 4: what a parameter reads */
    float to, inc;                 /* the glide: value moves by inc a sample until it is at `to` */
    union {
        float rate;                /* 1 / the glide in samples; 0: at once */
        const float *script;       /* BY_SCRIPT: where its script's value is */
    };
    int16_t last;                  /* stepmod_value last seen (its low 15 bits), -1 none; BY_SCRIPT: follow_script's */
    uint8_t slot, seq;             /* 1 .. 16; 0: none, or a script */
};
/* struct ss target of a send's or a macro's state, which has no setting: what moves its value when no sequence does (seq 0) */
#define BY_HAND 0xfffeu            /* nothing: it stays as it is */
#define BY_SCRIPT 0xffffu          /* a script (follow_scripts) */
struct seqsrc {
    uint32_t pads;                 /* states 0..31 in use (written by the audio task only) */
    uint32_t sends;                /* send states 0..31 in use (send_ss; GUI task only) */
    uint32_t last;                 /* the sample clock at the last tick */
    struct ss s[SS_PADS + SS_SENDS];
    uint32_t dp;                   /* 2.7: bit p (1..15): an EXP / PUMP / LINR envelope of pad p + 1 was attached this
                                      boot (dp_obj); bit 31: one is not at rest (dp_tick). 0 at boot (j3.c) */
};
_Static_assert(sizeof(struct seqsrc) <= J3_SEQSRC_BYTES, "j3.h gives the SEQ states J3_SEQSRC_BYTES");

_Static_assert((SS_SENDS_ALL - SS_SENDS) * sizeof(struct ss) <= J3_SEQX_BYTES, "j3.h gives the extra send states J3_SEQX_BYTES");
uint8_t *j3_block_b2(void);        /* padshape.c */

/* send state k (0..31): 0..7 in struct seqsrc, 8..31 in J3_SEQX */
static inline __attribute__((always_inline)) struct ss *send_ss(const struct seqsrc *q, unsigned k)
{
    return k < SS_SENDS ? (struct ss *)&q->s[SS_PADS + k]
                        : (struct ss *)((uint8_t *)q - J3_SEQSRC + J3_SEQX) + (k - SS_SENDS);
}

static struct seqsrc *seqsrc_of(void)
{
    uint8_t *j = j3_block_b2();
    return j ? (struct seqsrc *)(j + J3_SEQSRC) : 0;
}

/* ---- 2.7: EXP1 / EXP2 / PUMP / LINR triggered by pad 2..16 (duckpad.h) ----
   Each (shape, pad) has its own envelope, worked out exactly as duck.c works out pad 1's (the same constants, stages
   and float operations: test_duckpad.py compares them bit for bit), in master.c's block after LFO 2 / 3's state. An
   envelope is worked out only if a slot was attached to it this boot, and then only in a block where its pad started a
   voice since the last one or while it is not at rest. Its value is at + 4: what a parameter reads, like every source.
   The trigger: duck_state.trigs (duck_thunk.S: a bit per pad, row * 4 + col, set at every voice start), read here
   before lfo_tick clears it, in the same block as duck_block reads pad 1's flag. */
#define DP_OFFSET (LFO_OFFSET + 0x600u)
#define DP_MAGIC 0x44504144u       /* "DAPD" */
#define DUCK_TRIGS (*(volatile const uint16_t *)(0x2405ff70u + 14))
static inline __attribute__((always_inline)) uint32_t duck_trigs(void)    /* (the load alone: gcc widens a volatile one again) */
{
    uint32_t v;
    __asm__ volatile("ldrh %0, %1" : "=r"(v) : "m"(DUCK_TRIGS));
    return v;
}
enum { DP_IDLE, DP_ATTACK, DP_HOLD, DP_RELEASE };
#define DP_STEPS 32
struct dp_env {
    uint8_t stage, _r[3];
    float value;                   /* + 4 */
    float timer;
};
struct dp_state {
    uint32_t magic;
    uint16_t use[4], run[4];       /* per shape, bit pad: attached this boot / not at rest */
    uint32_t _r;
    struct dp_env e[4][16];
};
_Static_assert(sizeof(struct lfo_state) <= 0x600u && 0x600u + sizeof(struct dp_state) <= LFO_WL,
               "the envelopes sit in master.c's LFO block between struct lfo_state and fxsend.c's list (WL_OFFSET)");
/* duck.c's tables, the same numbers (test_duckpad.py compares them with bank 1's) */
static const float dp_curve[3][DP_STEPS + 1] = {
    { 1.00000f, 0.86474f, 0.74760f, 0.64614f, 0.55826f, 0.48216f, 0.41624f, 0.35915f,
    0.30970f, 0.26687f, 0.22978f, 0.19765f, 0.16983f, 0.14573f, 0.12486f, 0.10678f,
    0.09112f, 0.07756f, 0.06582f, 0.05565f, 0.04684f, 0.03920f, 0.03260f, 0.02687f,
    0.02191f, 0.01762f, 0.01390f, 0.01068f, 0.00789f, 0.00547f, 0.00338f, 0.00157f,
    0.00000f },
    { 1.00000f, 0.78085f, 0.63500f, 0.52758f, 0.44390f, 0.37638f, 0.32060f, 0.27375f,
    0.23391f, 0.19974f, 0.17025f, 0.14470f, 0.12250f, 0.10319f, 0.08639f, 0.07180f,
    0.05916f, 0.04825f, 0.03889f, 0.03090f, 0.02415f, 0.01850f, 0.01384f, 0.01005f,
    0.00704f, 0.00471f, 0.00296f, 0.00171f, 0.00088f, 0.00037f, 0.00011f, 0.00001f,
    0.00000f },
    { 1.00000f, 0.96875f, 0.93750f, 0.90625f, 0.87500f, 0.84375f, 0.81250f, 0.78125f,
    0.75000f, 0.71875f, 0.68750f, 0.65625f, 0.62500f, 0.59375f, 0.56250f, 0.53125f,
    0.50000f, 0.46875f, 0.43750f, 0.40625f, 0.37500f, 0.34375f, 0.31250f, 0.28125f,
    0.25000f, 0.21875f, 0.18750f, 0.15625f, 0.12500f, 0.09375f, 0.06250f, 0.03125f,
    0.00000f },
};
static const float dp_attack[4] = {1.0f, 1.0f, 5.0f, 4.0f};
static const float dp_hold[4] = {0.0f, 0.0f, 100.0f, 25.0f};
static const float dp_release[4] = {250.0f, 500.0f, 300.0f, 300.0f};
static const uint8_t dp_shape[4] = {0, 0, 1, 2};

uint8_t *master_block_b2(void);    /* padshape.c */

/* duck_block's step for one envelope (src/modulation/duck.c), shape i */
static void dp_step(volatile struct dp_env *e, unsigned i, float dt, int trig)
{
    float v = e->value, timer = e->timer;
    int stage = trig ? DP_ATTACK : e->stage;
    if (stage == DP_ATTACK) {
        v += dt / dp_attack[i];
        if (v >= 1.0f) {
            v = 1.0f;
            stage = DP_HOLD;
            timer = 0.0f;
        }
    } else if (stage == DP_HOLD) {
        timer += dt;
        if (timer >= dp_hold[i]) {
            stage = DP_RELEASE;
            timer = 0.0f;
        }
    } else if (stage == DP_RELEASE) {
        timer += dt;
        float x = timer / dp_release[i] * (float)DP_STEPS;
        int k = (int)x;
        if (k >= DP_STEPS) {
            v = 0.0f;
            stage = DP_IDLE;
        } else {
            const float *c = dp_curve[dp_shape[i]];
            v = c[k] + (c[k + 1] - c[k]) * (x - (float)k);
        }
    }
    e->stage = (uint8_t)stage;
    e->value = v;
    e->timer = timer;
}

/* the envelopes due this block (seqsrc_tick, only while a used pad was hit or one moves): the new summary word */
static __attribute__((noinline)) uint32_t dp_tick(uint32_t step, uint32_t dpm)
{
    uint8_t *m = master_block_b2();
    dpm &= 0xffffu;
    if (!m)
        return dpm;
    struct dp_state *d = (struct dp_state *)(m + DP_OFFSET);
    if (d->magic != DP_MAGIC)
        return dpm;
    if (step > MAX_STEP)
        step = 0;
    float dt = (float)step / 48.0f;
    unsigned trigs = DUCK_TRIGS, any = 0;
    for (unsigned s = 0; s < 4; s++) {
        unsigned go = d->use[s] & (trigs | d->run[s]), run = 0;
        if (!go)
            continue;                              /* (run[s], always within use[s], is 0 as well) */
        for (; go; go &= go - 1u) {
            unsigned p = (unsigned)__builtin_ctz(go);
            volatile struct dp_env *e = &d->e[s][p];
            dp_step(e, s, dt, (int)(trigs >> p & 1u));
            if (e->stage != DP_IDLE)
                run |= 1u << p;
        }
        d->run[s] = (uint16_t)run;
        any |= run;
    }
    return any ? dpm | 0x80000000u : dpm;
}

/* the envelope of a per-pad code, marked in use (audio task: the slot setup); 0 without master.c's block. The first
   attach of a boot starts every envelope at rest (SDRAM is not cleared at boot; the summary word is) */
static void *dp_obj(struct seqsrc *q, unsigned code)
{
    uint8_t *m = master_block_b2();
    if (!m || !q)
        return 0;
    struct dp_state *d = (struct dp_state *)(m + DP_OFFSET);
    if (!(q->dp & 0xffffu) || d->magic != DP_MAGIC) {
        for (unsigned i = 0; i < sizeof *d / 4; i++)
            ((volatile uint32_t *)d)[i] = 0;
        d->magic = DP_MAGIC;
    }
    unsigned s = DP_SHAPE(code), p = DP_PAD(code);
    d->use[s] |= (uint16_t)(1u << p);
    q->dp |= 1u << p;
    return &d->e[s][p];
}

/* where the envelope of a per-pad code has its value, marked in use; 0 without master.c's block. For the GUI task
   (macro.c): the audio task marks some too and works them out, so it is held off meanwhile */
const float *seqsrc_pad_shape(unsigned code)
{
    fw_crit_in();
    const struct dp_env *envelope = dp_obj(seqsrc_of(), code);
    fw_crit_out();
    return envelope ? &envelope->value : 0;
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
    } else if (t->target >= BY_HAND)              /* (BY_SCRIPT: follow_scripts) */
        return;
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

/* the states in use follow their sequences (seqsrc_tick, a leaf of its own: a block with none in use needs no frame) */
static __attribute__((noinline)) void follow_all(struct seqsrc *q, uint32_t a, uint32_t b, uint32_t step)
{
    float steps = step > MAX_STEP ? 0.0f : (float)step;
    int cur[17];
    uint32_t got = 0;
    for (; a; a &= a - 1u)
        follow(&q->s[__builtin_ctz(a)], steps, cur, &got);
    for (; b; b &= b - 1u)
        follow(send_ss(q, (unsigned)__builtin_ctz(b)), steps, cur, &got);
}

/* A send's or a macro's state follows its script. Stock's send mix has no ramp of its own: where the curve breaks by more
   than SCRIPT_BREAK in a block, the state goes to it in a line of SEND_MIN_RAMP, as to a MOD SEQ's step, and is on it from
   then on. Another jump on the way begins the line again, as the next step does; a curve that only moves on is met where
   the line ends: begun again in every block, it would take the top off a fast one.
   to: the script's value a block ago; inc: how much it has moved in a block, on a line what the state moves by a sample;
   last: LINE_NONE, on a line that less the samples it has left (below 0: a step of a MOD SEQ put here is always new),
   less STOOD too where a jump would begin it again: the script stood still in the block before, or the line began there */
#define SCRIPT_BREAK 0.02f
#define BLOCK_SAMPLES 128
#define LINE_NONE (-1)
#define STOOD 0x400                /* (more than the samples of a line) */

static inline __attribute__((always_inline)) int is_break(float by)
{
    return !(by <= SCRIPT_BREAK && by >= -SCRIPT_BREAK);
}

static void follow_script(struct ss *t)
{
    const float now = *t->script, moved = now - t->to;
    const int line = LINE_NONE - t->last;
    int left = line & (STOOD - 1);
    t->to = now;
    if (!line && !is_break(moved - t->inc)) {
        t->value = now;
        t->inc = moved;
        return;
    }
    if (!line || ((line & STOOD) && is_break(moved))) {
        left = (int)SEND_MIN_RAMP;
        t->inc = (now - t->value) * (1.0f / SEND_MIN_RAMP);
    } else if (moved != 0.0f)
        t->inc = (now - t->value) / (float)left;
    left -= BLOCK_SAMPLES;
    if (left > 0) {
        t->value += t->inc * (float)BLOCK_SAMPLES;
        t->last = (int16_t)(LINE_NONE - left - (!line || moved == 0.0f ? STOOD : 0));
        return;
    }
    t->value = now;
    t->inc = moved;
    t->last = LINE_NONE;
}

/* the sends and the macros that follow a script, once the scripts have run in this block (tick_scr) */
static __attribute__((noinline)) void follow_scripts(const struct seqsrc *q)
{
    for (uint32_t left = q->sends; left; left &= left - 1u) {
        struct ss *t = send_ss(q, (unsigned)__builtin_ctz(left));
        if (t->target == BY_SCRIPT)
            follow_script(t);
    }
}

/* something waits for the bar */
static __attribute__((noinline)) void bar_waits(const uint8_t *engine, uint8_t *sl)
{
    uint32_t bars = *(const volatile uint32_t *)(sl + SL_BARS);
    if (bars >> 31)
        sg_bar(engine, sl);                       /* 2.10, seqgrp.c: a loaded .seqgrp's bar */
    if (bars << 16)
        cf_tick(engine, sl);                      /* 2.8, clipfile.c: a loaded .clip's note at the bar */
}

/* the block's end with PF_REV: the slots on Reverse (revmod.c) after all their sources, and what the other bits say. The gate is
   what is left (this task's own look at it, as in tick) */
static __attribute__((noinline)) void tick_rev(const uint8_t *engine, uint8_t *j, struct pf *f, unsigned g)
{
    rv_lfos(f);
    if (g & 1u) {
        pdfx_tick(engine, f);
        pfx_tick(engine, f);
        g = pf_idle(f) ? f->lfos | f->late ? PF_WATCH : 0u : 1u;
    } else if (g & PF_WATCH) {
        pdfx_quiet(engine, f);
        g = PF_WATCH;
    } else
        g = 0;
    rv_block(engine, f);
    typedef uint32_t __attribute__((may_alias)) word;
    _Static_assert(!(__builtin_offsetof(struct pf, rv.pads) & 3u) && __builtin_offsetof(struct rv, req) == __builtin_offsetof(struct rv, pads) + 2u,
                   "both in one word");
    PF_GATE(j) = (uint8_t)(g | (*(const volatile word *)&f->rv.pads ? PF_REV : 0u));
}

/* a block with PF_MAC (2.12): the macros move first (macro.c), then what the other bits say, as tick does it without them. A bit of
   its own that another part adds (16, 32 ..): the same way, its work and its `stay` here */
static __attribute__((noinline)) void tick_mac(const uint8_t *engine, uint8_t *j, struct pf *f, unsigned g)
{
    unsigned stay = g & PF_MAC && mac_tick(engine, j) ? PF_MAC : 0u;
    if (g & PF_SPD && spd_tick())                  /* a Clip's Speed, Texture (clipspd.inc) */
        stay |= PF_SPD;
    const unsigned grn = g & (PF_GRN | PF_TXM);               /* a Granular pad's grains (grain.c), slots on Texture's two (txmod.c): f is
                                                      there, both bits are opened by what is in it */
    if (grn) {
        gr_lfos(f);                                /* before padfx.c's tick runs LFO 2 / 3 alone */
        txm_lfos(f);
    }
    g &= PF_REV | PF_WATCH | 1u;
    PF_GATE(j) = (uint8_t)g;
    if (g & PF_REV)
        tick_rev(engine, j, f, g);
    else if (g & PF_WATCH)
        pdfx_quiet(engine, f);
    else if (g) {
        pdfx_tick(engine, f);
        pfx_tick(engine, f);
        if (pf_idle(f))
            PF_GATE(j) = f->lfos | f->late ? PF_WATCH : 0;
    }
    if (grn & PF_GRN) {                            /* after every source has moved */
        gr_block(engine, f);
        if (f->gr.on | *(const volatile uint16_t *)&f->gr.used | *(const volatile uint16_t *)&f->gr.req)
            stay |= PF_GRN;
    }
    if (grn & PF_TXM && txm_block(engine, f))
        stay |= PF_TXM;
    PF_GATE(j) = (uint8_t)(PF_GATE(j) | stay);
}

/* a block with PF_SCR (2.13, scr_eng.c): the scripts first, a macro that follows one reads this block's value */
static __attribute__((noinline)) void tick_scr(const uint8_t *engine, uint8_t *j, struct pf *f, unsigned g)
{
    const unsigned stay = scr_tick(engine, j) ? PF_SCR : 0u, others = g & (PF_SCR - 1u);
    follow_scripts((const struct seqsrc *)(j + J3_SEQSRC));
    PF_GATE(j) = 0;
    if (others)
        tick_mac(engine, j, f, others);
    PF_GATE(j) = (uint8_t)(PF_GATE(j) | stay);
}

/* a block, after LIVE REC's tick. pf: some pad has its filter or its delay in use, or a repeat still sounds */
static inline __attribute__((always_inline)) void tick(const uint8_t *engine, uint8_t *j, const int pf)
{
    struct seqsrc *q = (struct seqsrc *)(j + J3_SEQSRC);
    uint8_t *sl = *(uint8_t *const *)(j + J3_SL);
    if (sl && *(const volatile uint32_t *)(sl + SL_BARS))
        bar_waits(engine, sl);
    uint32_t now = *(const uint32_t *)engine, step = now - q->last;
    q->last = now;
    uint32_t dpm = q->dp;
    if (dpm && (dpm & (duck_trigs() | 0x80000000u)))
        q->dp = dp_tick(step, dpm);               /* 2.7: the per-pad duck envelopes, only while one is hit or moving */
    uint32_t a = q->pads, b = q->sends;
    if (a | b)
        follow_all(q, a, b, step);
    const uint32_t at = pf ? *(const volatile uint32_t *)(j + J3_PF) : 0u;
    if (at > PF_PAGES) {                            /* (padfx.h pf_state) */
        const int g = *(const int8_t *)(uintptr_t)&PF_GATE(j);        /* (below 0: PF_SCR) */
        /* PF_WATCH alone, more than it (PF_REV), or less: one comparison for the three, so that a block without PF_REV costs
           what it did in 2.10 */
        __asm__ goto("cmp %0, %1\n\tblo %l[all]\n\tbne %l[rev]" :: "r"(g), "I"(PF_WATCH) : "cc", "memory" : all, rev);
        pdfx_quiet(engine, (struct pf *)(at & ~PF_DOZE));
        return;
    rev:
        /* .. and here one for PF_REV's own, more than those three, or PF_SCR (2.13: a block without it costs what it did in 2.12) */
        __asm__ goto("cmp %0, %1\n\tbls %l[own]\n\tbmi %l[scr]" :: "r"(g), "I"(PF_REV | PF_WATCH | 1u) : "cc", "memory" : own, scr);
        tick_mac(engine, j, (struct pf *)(at & ~PF_DOZE), (unsigned)g);
        return;
    own:
        tick_rev(engine, j, (struct pf *)(at & ~PF_DOZE), (unsigned)g);
        return;
    scr:
        tick_scr(engine, j, (struct pf *)(at & ~PF_DOZE), (unsigned)g);
        return;
    all:;
        struct pf *f = (struct pf *)(at & ~PF_DOZE);
        pdfx_tick(engine, f);   /* 2.9, padfx.c: after the sources above */
        pfx_tick(engine, f);    /* padfx_dsp.c */
        if (pf_idle(f))         /* (this task's own look at it: the GUI opens it again after what it is for) */
            PF_GATE(j) = f->lfos | f->late ? PF_WATCH : 0;
    } else if (pf) {            /* (nothing of 2.9 was used: no such pad) */
        const int g = *(const int8_t *)(uintptr_t)&PF_GATE(j) & ~(int)(PF_REV | PF_WATCH | 1u);
        if (__builtin_expect(g < 0, 0))
            tick_scr(engine, j, 0, (unsigned)g);
        else
            tick_mac(engine, j, 0, (unsigned)g);
    }
}
static __attribute__((noinline)) void tick_pf(const uint8_t *engine, uint8_t *j, unsigned g)
{
    if (g & 0xffu)
        lr_tick(engine, j);
    tick(engine, j, 1);
}

/* duck_block, once per audio block (bank 2 live) */
void seqsrc_tick(const uint8_t *engine)
{
    uint8_t *j = j3_block_b2();
    if (!j)
        return;
    mon_block(j);
    const unsigned g = *(const uint16_t *)(j + J3_FXS + 14u);   /* two gates (fxsend.c struct fxs lr_gate): liverec_eng.c LR_GATE,
                                                   0 while no lane is in use; padfx.h PF_GATE */
    if (g) {
        if (__builtin_expect(g > 0xffu, 0)) {
            tick_pf(engine, j, g);                /* (apart: with both closed a block is 2.8's) */
            return;
        }
        lr_tick(engine, j);                       /* liverec_eng.c: REC, the takes, capture and playback */
    }
    tick(engine, j, 0);
}

/* ---- states ---- */
static float rate_of(unsigned code, float least)
{
    float g = (float)STEPMOD_SRC_GLIDE(code) * SAMPLES_PER_GLIDE;
    if (g < least)
        g = least;
    return g > 0.0f ? 1.0f / g : 0.0f;
}

/* the pads' and FX cells' state of (owner, target, slot), or a free one (add); -1 none */
static inline __attribute__((always_inline)) int find(const struct seqsrc *q, uint32_t used, uint32_t owner, unsigned target,
                                                      unsigned slot, int add)
{
    const struct ss *t = q->s;
    for (uint32_t left = used; left; left >>= 1, t++)
        if (__builtin_expect(t->owner == owner, 0) && (left & 1u) && t->target == target && t->slot == slot)
            return (int)(t - q->s);
    return add && ~used ? __builtin_ctz(~used) : -1;
}
_Static_assert(SS_PADS == 32u, "a bit of `used` each");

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

/* What is written before this is there before what is written after it, for the audio task, which may come in between */
#define IN_THIS_ORDER() __asm__ volatile("" ::: "memory")

/* a state of a MOD SEQ slot */
static inline __attribute__((always_inline)) void fill(struct ss *t, uint32_t owner, unsigned target, unsigned slot, unsigned code,
                                                       float least, int fresh)
{
    const unsigned seq = STEPMOD_SRC_SEQ(code) <= STEPMOD_SEQS ? STEPMOD_SRC_SEQ(code) : 0u;
    if (fresh || !seq) {
        t->value = t->to = t->inc = 0.0f;
        t->last = -1;
    }
    t->target = (uint16_t)target;                 /* (a send's, BY_HAND: it is no script's any more, then ..) */
    IN_THIS_ORDER();
    t->rate = rate_of(code, least);               /* (.. its address goes) */
    t->slot = (uint8_t)slot;
    IN_THIS_ORDER();
    t->seq = (uint8_t)seq;
    t->owner = (uint16_t)owner;
}

/* a state of a send's or a macro's slot that says a script, whose value is at `script`; it goes there from where it is */
static void fill_script(struct ss *t, uint32_t owner, unsigned slot, const float *script, int fresh)
{
    if (!fresh && t->target == BY_SCRIPT && t->script == script)
        return;
    t->target = BY_HAND;
    IN_THIS_ORDER();
    t->seq = 0;
    IN_THIS_ORDER();
    if (fresh)
        t->value = 0.0f;
    t->to = t->value;
    t->inc = 0.0f;
    t->last = LINE_NONE;
    t->slot = (uint8_t)slot;
    t->script = script;
    t->owner = (uint16_t)owner;
    IN_THIS_ORDER();
    t->target = BY_SCRIPT;
}

/* all taken: the pads' states whose slot no longer says SEQ are free again */
static __attribute__((noinline)) void free_unused(struct seqsrc *q)
{
    for (uint32_t m = q->pads; m; m &= m - 1u) {
        unsigned k = (unsigned)__builtin_ctz(m);
        struct ss *t = &q->s[k];
        const uint32_t p = t->owner - OWN_PAD;
        if (p < 16u && !pf_ours(t->target) &&     /* (padfx.c, revmod.c give their own back) */
            !still_seq(p, t->target, t->slot)) {
            q->pads &= ~(1u << k);
            t->owner = 0;
        }
    }
}

/* audio side: slot (owner, target, slot) now has source `code`. A SEQ code: its state (0 if none is free). Anything
   else: its state, if it had one, is freed; *had says whether it had */
static struct ss *pad_slot(uint32_t owner, unsigned target, unsigned slot, unsigned code, int *had)
{
    struct seqsrc *q = seqsrc_of();
    *had = 0;
    if (!q)
        return 0;
    uint8_t *j = (uint8_t *)q - J3_SEQSRC;
    struct pf *f = pf_state(j);
    const uint32_t rest = f ? f->seqs : 0;        /* (those that rest, seqsrc_rest, are in use too) */
    const int seq = STEPMOD_IS_SRC(code);
    int i;
    for (unsigned looks = 0; (i = find(q, q->pads | rest, owner, target, slot, seq)) < 0; looks++) {
        if (!seq || looks)
            return 0;
        free_unused(q);
    }
    struct ss *t = &q->s[i];
    int in_use = (int)((q->pads | rest) >> i & 1u);
    *had = in_use;
    if (rest >> i & 1u) {                         /* its own, that rested: from the step of this block on */
        int cur[17];
        uint32_t got = 0;
        follow(t, 0.0f, cur, &got);
        f->seqs &= ~(1u << i);
    }
    if (!seq) {
        q->pads &= ~(1u << i);
        t->owner = 0;
        return 0;
    }
    fill(t, owner, target, slot, code, 0.0f, !in_use);
    q->pads |= 1u << i;
    return t;
}

/* a slot that says a sequence or a script: what it reads is worked out in bank 2, stock does not know it */
static inline __attribute__((always_inline)) int is_ours(unsigned code)
{
    return STEPMOD_IS_SRC(code) || SCR_IS_SRC(code);
}

/* what a slot that says a script (SCR_IS_SRC) reads: the script's value for `pad`, SCR_ALL no pad's */
static inline __attribute__((always_inline)) const void *script_source(unsigned code, unsigned pad)
{
    return SCR_SOURCE(scr_value(code, pad));
}

/* Audio side: what slot (owner, target, slot) reads for a source that is_ours. pad: whose slot it is, and whose sound a
   script hears (SCR_ALL: no pad's); 0: no state is free. Any other code: 0. A state it had before and needs no more is
   given back, *had says whether it had one */
static inline __attribute__((always_inline)) const void *slot_source(uint32_t owner, unsigned pad, unsigned target, unsigned slot,
                                                                     unsigned code, int *had)
{
    const struct ss *state = pad_slot(owner, target, slot, code, had);
    return SCR_IS_SRC(code) ? script_source(code, pad) : state;
}

/* padfx.c, revmod.c, grain.c, txmod.c (audio task): the source of a MOD SEQ, a script or a per-pad EXP .. LINR slot on one of
   their settings, 0 none. Any other code: the slot's MOD SEQ state, if it had one, is given back (they do it before they
   read another in its place) */
const void *seqsrc_state(unsigned p, unsigned target, unsigned slot, unsigned code)
{
    int had;
    if (DP_IS(code))
        return dp_obj(seqsrc_of(), code);
    return slot_source(OWN_PAD + p, p, target, slot, code, &had);
}

/* revmod.c (audio task, as a note starts): what a state's next block will make of it. Its sequence is played before the pads: a
   step that begins with the note is there already, for the block after */
float seqsrc_next(const void *state)
{
    const struct ss *s = (const struct ss *)state;
    struct ss t;
    int cur[17];
    uint32_t got = 0;
    t.value = s->value;
    t.to = s->to;
    t.inc = s->inc;
    t.rate = s->rate;
    t.last = s->last;
    t.seq = s->seq;
    follow(&t, 128.0f, cur, &got);
    return t.value;
}

/* padfx.c (audio task): pad p's filter and delay went off (on 0) or are used again (on 1). Without a Glide a state is its
   sequence's step and nothing else: off, it keeps its place (f->seqs) and is not followed; on, it is what it would be */
void seqsrc_rest(struct pf *f, uint8_t *j, unsigned p, int on)
{
    struct seqsrc *q = (struct seqsrc *)(j + J3_SEQSRC);
    int cur[17];
    uint32_t got = 0;
    for (uint32_t a = q->pads | (on ? f->seqs : 0u); a; a &= a - 1u) {
        unsigned i = (unsigned)__builtin_ctz(a);
        struct ss *t = &q->s[i];
        if (t->owner != OWN_PAD + p || pf_index(t->target) < 0 || t->rate != 0.0f)
            continue;
        if (on) {
            follow(t, 0.0f, cur, &got);
            q->pads |= 1u << i;
            f->seqs &= ~(1u << i);
        } else {
            q->pads &= ~(1u << i);
            f->seqs |= 1u << i;
        }
    }
}

/* the pad (0 .. 15) of an engine's cell id, row << 8 | column */
static inline __attribute__((always_inline)) unsigned pad_of(uint32_t id)
{
    return ((id >> 8) & 3u) * 4u + (id & 3u);
}

static unsigned pad_number(const uint8_t *pad)
{
    return pad_of(*(const uint32_t *)(pad + 0x18));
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
   the setup lands in plays the take, not the hand). 2.7: a MIDI Vol / MIDI Pan slot src/midi/ccabs.c moves the knob for
   (cca_ctl) is set up with no source (the knob is the controller's value), its source put back in the message after; so is
   one that says SCRIPT and has no file yet */

/* 2.9: a slot on the pad filter's or the pad delay's settings, 2.11: on Reverse (padfx.c, revmod.c read the app's slots
   themselves), stays out of the
   pad: stock has no parameter for it and would give it one of the eight places of the pad's per-note list. What a setup
   says to others is said: a LIVE REC lane that was there lets go, or a new one binds; ccabs.c counts the bind */
static inline __attribute__((always_inline)) int own_setup(uint8_t *pad, uint8_t *cmd)
{
    if (__builtin_expect(!pf_ours(*(const uint32_t *)(cmd + 0xc) & 0xffffu), 1))
        return 0;
    cca_ctl(cmd);
    lr_setup_pad(pad, cmd, 1);
    return 1;
}

void seqsrc_setup_b2(uint8_t *pad, uint8_t *cmd)
{
    if (own_setup(pad, cmd))
        return;
    uint16_t *source = (uint16_t *)(cmd + 0x14), code = *source;
    if (cca_ctl(cmd) || code == SCR_SRC_NONE)
        *source = 0;
    setup_a(pad, cmd);
    lr_setup_end();
    *source = code;
}

void seqsrc_setup_b_b2(uint8_t *pad, uint8_t *cmd)
{
    if (own_setup(pad, cmd))
        return;
    uint16_t *source = (uint16_t *)(cmd + 0x14), code = *source;
    if (cca_ctl(cmd) || code == SCR_SRC_NONE)
        *source = 0;
    setup_b(pad, cmd);
    lr_setup_end();
    *source = code;
}

static void setup_a(uint8_t *pad, uint8_t *cmd)
{
    uint16_t *source = (uint16_t *)(cmd + 0x14), code = *source;
    unsigned target = *(const uint32_t *)(cmd + 0xc) & 0xffffu, slot = *(const uint32_t *)(cmd + 0x10) & 0xffu;
    const unsigned p = pad_number(pad);
    int had;
    if (lr_setup_pad(pad, cmd, 0)) {               /* liverec_eng.c: an LREC code, set up there; the slot's SEQ state goes */
        pad_slot(OWN_PAD + p, target, slot, code, &had);
        return;
    }
    const void *from = 0;
    if (!is_ours(code)) {
        fw_setup(pad, cmd);
        pad_slot(OWN_PAD + p, target, slot, code, &had);
        if (!had)
            return;
    } else {
        *source = SRC_VELOCITY;                    /* stock replaces the slot's entry ... */
        fw_setup(pad, cmd);
        *source = code;
        uint8_t *e = pad + PAD_LIST;               /* ... which then says SEQ or the script: stock's voice attach skips it */
        uint32_t n = *(const uint32_t *)(pad + PAD_COUNT);
        for (uint32_t i = 0; i < n && i < 8; i++, e += 12)
            if (*(uint16_t *)(e + 4) == target && e[8] == slot && *(uint16_t *)(e + 6) == SRC_VELOCITY)
                *(uint16_t *)(e + 6) = code;
        from = slot_source(OWN_PAD + p, p, target, slot, code, &had);
    }
    float amount = (float)*(const int16_t *)(cmd + 0x16) * 0.001f;
    for (unsigned k = 0; k < sizeof targets / sizeof *targets; k++)
        if (targets[k].target == target) {
            fw_attach(from ? (target == 10 ? amount * 14.0f : amount) : 0.0f, pad + targets[k].param + 4,
                      from ? from : (const void *)silent, (int)slot);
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
    const unsigned p = pad_number(pad);
    int had;
    const void *from = slot_source(OWN_PAD + p, p, target, slot, code, &had);
    if (lr_setup_pad(pad, cmd, 1))                 /* liverec_eng.c: an LREC code, set up there */
        return;
    if (!is_ours(code)) {
        fw_setup_b(pad, cmd);                     /* stock attaches the new source (or its "none") to both layers */
        return;
    }
    float amount = (float)*(const int16_t *)(cmd + 0x16) * 0.001f;
    for (unsigned k = 0; k < sizeof targets_b / sizeof *targets_b; k++)
        if (targets_b[k].target == target) {
            if (target == 0x62)
                amount += amount;
            for (unsigned layer = 0; layer < 2; layer++)
                fw_attach(from ? amount : 0.0f, pad + targets_b[k].param + layer * LAYER_STEP,
                          from ? from : (const void *)(pad + PAD_B_NOTHING), (int)slot);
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
    const uint8_t *j = code - 5u < 2u ? j3_block_b2() : 0;
    if (j)
        pdfx_lfo_use(j);                           /* padfx.c: an LFO 2 / 3 it may run alone */
    int own = pf_ours(target) || mac_index(target) >= 0;   /* (a pad's slot messages come here too, before they reach the
                                                      pad: one on its second filter, its delay or its Reverse has its
                                                      state in padfx.c, revmod.c, a macro's in macro.c, no other) */
    const void *from = pad_slot(OWN_FX | (cell & 0x7fffu), target, slot, own ? 0u : code, &had);
    if (code == 1u || code - 5u < 2u)
        lr_slot_env(engine, cmd);                  /* liverec_eng.c: a take's slot given ENV / LFO 2 / LFO 3 */
    if (lr_setup_fx(engine, cmd))                  /* liverec_eng.c: an LREC code, set up there */
        return;
    if (DP_IS(code)) {                             /* 2.7: EXP / PUMP / LINR on pad 2..16 */
        int amount = *(const int16_t *)(cmd + 0x16);
        void *o = DP_PAD(code) && amount != 0x1000 ? dp_obj(seqsrc_of(), code) : 0;
        *source = (uint16_t)DP_GLOBAL(DP_SHAPE(code));   /* left so: every module's own handler after this one (the
                                                   broadcast FUN_0805f32c, same message) sees pad 1's stock code */
        if (o)
            fw_fx_attach(engine + FX_MGR, o, cell, target, slot, amount);   /* stock's path for its own code
                                                   (FUN_080519e0 @0x08051a1e), with this pad's envelope */
        else
            fw_fx_setup(engine, cmd);              /* stock's own for pad 1's code: no master block, or the Amount
                                                      0x1000 (row 0x55's "on"), for which stock attaches another
                                                      object (engine + 0xd760 ...) that no pad feeds */
        return;
    }
    if (code >= SCR_SRC) {                         /* (no source of stock's) */
        if (SCR_IS_SRC(code) && !own)
            from = script_source(code, cell < CELL_DELAY ? pad_of(cell) : SCR_ALL);
        if (from) {
            fw_fx_attach(engine + FX_MGR, from, cell, target, slot, *(const int16_t *)(cmd + 0x16));
            return;
        }
        if (STEPMOD_IS_SRC(code) || SCR_IS_LISTED(code))
            *source = 0;                          /* no state free, or a script without its file: the slot as "none" */
    }
    fw_fx_setup(engine, cmd);
    *source = (uint16_t)(own && code - 5u < 2u ? 0u : code);   /* (padfx.c says itself which LFO 2 / 3 it reads: left "none", so
                                                   lfo.c does not write the slot down in the pad's eight places) */
}

/* fx34.c: where the MOD SEQ on this slot of FX 3's or FX 4's cell (its row: 3, 4) has its value; 0: it has no state. The state
   is set up above, as the Delay's; stock has no sum of FX 3's and FX 4's to read it, so they do (audio task; GUI task: the
   grey needles) */
const float *seqsrc_fx_value(unsigned row, unsigned target, unsigned slot)
{
    const struct seqsrc *q = seqsrc_of();
    const int i = q ? find(q, q->pads, OWN_FX | row << 8, target, slot, 0) : -1;
    return i < 0 ? 0 : &q->s[i].value;
}

/* ---- the FX sends (fxsend.c) ---- */
/* GUI side: the SEQ states pad p's four sends have, one look at each state: at[s x 3 + i] = the state of send s
   (FX 1 .. FX 4), slot i, + 1; 0 none (fxs: fxsend.c's block in the J3 block) */
__attribute__((optimize("O2"))) void seqsrc_pad(const uint8_t *fxs, unsigned p, uint8_t *at)
{
    const struct seqsrc *q = (const struct seqsrc *)(fxs - J3_FXS + J3_SEQSRC);
    for (unsigned i = 0; i < 12u; i++)
        at[i] = 0;
    for (unsigned first = 0; first < SS_SENDS_ALL; first += first ? SS_SENDS_ALL : SS_SENDS) {
        const struct ss *const row = send_ss(q, first), *const end = row + (first ? SS_SENDS_ALL - SS_SENDS : SS_SENDS);
        for (const struct ss *t = row; t != end; t++) {
            unsigned b = t->owner - OWN_SEND;      /* its s[] index: p x 2 + send, 32 more for FX 3 / FX 4 (a free one: 0) */
            if (__builtin_expect((b & ~0x21u) != p * 2u, 1))
                continue;
            const unsigned k = first + (unsigned)(t - row);
            if (t->slot < 3u && (q->sends >> k & 1u))
                at[((b & 1u) | (b >> 5) << 1) * 3u + t->slot] = (uint8_t)(k + 1u);
        }
    }
}

/* whose sound a script on send b hears: its pad's; a macro's own slots: no pad's */
static inline __attribute__((always_inline)) unsigned pad_of_send(unsigned b)
{
    return b < MAC_SEND ? (b & 31u) >> 1 : SCR_ALL;
}

/* GUI side: fxsend.c's send b (its s[] index), its three slots now have sources code[0..2] (anything but a SEQ's or a
   script's code: none); at: seqsrc_pad's for it, kept right. 1 = one of them has a state */
int seqsrc_send(const uint8_t *fxs, unsigned b, const uint16_t *code, uint8_t *at)
{
    struct seqsrc *q = (struct seqsrc *)((uint8_t *)(uintptr_t)fxs - J3_FXS + J3_SEQSRC);
    int any = 0;
    for (unsigned i = 0; i < 3u; i++) {
        unsigned k = at[i];
        if (!(code[i] | k))
            continue;
        const int ours = is_ours(code[i]), fresh = !k;
        if (fresh) {
            if (!ours || q->sends == 0xffffffffu)
                continue;                          /* nothing to do, or no state free: the slot stays silent */
            k = (unsigned)__builtin_ctz(~q->sends) + 1u;
            at[i] = (uint8_t)k;
        }
        uint32_t bit = 1u << (k - 1u);
        struct ss *t = send_ss(q, k - 1u);
        if (!ours) {
            q->sends &= ~bit;                      /* off for the audio side first */
            t->owner = 0;
            at[i] = 0;
            continue;
        }
        if (fresh)
            t->owner = 0;                          /* not this slot's until it is filled in */
        if (STEPMOD_IS_SRC(code[i]))
            fill(t, OWN_SEND + b, BY_HAND, i, code[i], SEND_MIN_RAMP, fresh);
        else
            fill_script(t, OWN_SEND + b, i, scr_value(code[i], pad_of_send(b)), fresh);
        q->sends |= bit;
        any = 1;
    }
    return any;
}
_Static_assert(SS_SENDS_ALL == 32u, "a bit of `sends` each");

/* GUI side (macro.c): where the state at[] says (its number + 1) has its value */
const float *seqsrc_send_at(const uint8_t *fxs, unsigned at)
{
    return &send_ss((const struct seqsrc *)(fxs - J3_FXS + J3_SEQSRC), at - 1u)->value;
}

/* send b's SEQ slots, the sum of Amount x value, state by state (fxs: fxsend.c's block in the J3 block) */
static inline __attribute__((always_inline)) float send_y(const uint8_t *fxs, unsigned b, const int16_t *amt)
{
    const struct seqsrc *q = (const struct seqsrc *)(fxs - J3_FXS + J3_SEQSRC);
    float y = 0.0f;
    for (uint32_t m = q->sends; m; m &= m - 1u) {
        const struct ss *t = send_ss(q, (unsigned)__builtin_ctz(m));
        if (t->owner == OWN_SEND + b && t->slot < 3u)
            y += (float)amt[t->slot] * t->value;
    }
    return y;
}

/* audio side: the send mixes' */
float seqsrc_send_y(const uint8_t *fxs, unsigned b, const int16_t *amt)
{
    return send_y(fxs, b, amt);
}

/* 2.7, GUI side (fxsend.c fxs_heard: the grey marker on the FX grid's send bars): the same sum, the same operations in
   the same order, from flash (the audio side's copy runs from ITCM, which GUI code does not call: src/b2/itcm.list) */
__attribute__((no_icf)) float seqsrc_send_yg(const uint8_t *fxs, unsigned b, const int16_t *amt)
{
    return send_y(fxs, b, amt);
}

/* GUI side (fxsend.c fxs_open_mask): the sends' SEQ states that follow a sequence, as seqsrc_send_y reads them: each its
   send (s[] index), | slot << 6 | sequence (1..16) << 8 in l[]; how many */
unsigned seqsrc_send_list(const uint8_t *fxs, uint16_t l[SS_SENDS_ALL])
{
    const struct seqsrc *q = (const struct seqsrc *)(fxs - J3_FXS + J3_SEQSRC);
    unsigned n = 0;
    for (uint32_t m = q->sends; m; m &= m - 1u) {
        const struct ss *t = send_ss(q, (unsigned)__builtin_ctz(m));
        unsigned b = t->owner - OWN_SEND;
        if (b < 64u && t->slot < 3u && t->seq - 1u < STEPMOD_SEQS)
            l[n++] = (uint16_t)(b | (unsigned)t->slot << 6 | (unsigned)t->seq << 8);
    }
    return n;
}
