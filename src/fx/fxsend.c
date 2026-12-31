/*
 * The FX screen's page order and each pad's FX 1 / FX 2 send modulation. Original 1010music Blackbox, firmware 3.1.9.
 * Flash bank 2: everything here runs only with bank 2 live (rename_thunk.S's dispatcher and theme.c's frame hook);
 * without it the FX button, the FX grid and the sends are stock's.
 *
 * PAGE ORDER. Stock's FX button (FUN_080a2e60, button 4) steps XY (screen 0x37, "FX A: Repeater / FX B: Crusher") ->
 * the FX grid (0x30) -> EQ (0x36) -> XY. Its three set_screen calls (@0x080a32b2 / 0x080a32be / 0x080a32ca) go to
 * fx_order_b2, which steps the grid -> the grid's FX 3 / FX 4 page (fx34.c fx34_next) -> XY -> EQ -> the grid: from any
 * other screen the grid comes first.
 *
 * "..." UNDER FX 1 / FX 2 (the FX grid, view GUI + 0x6bd40, ctor FUN_080abf48). Stock builds five plain buttons there
 * and uses two (the send bars' frames, + 0x25b0 / + 0x2650); the next two (+ 0x26f0 / + 0x2790), never shown by
 * stock, become "..." in the bottom row, and the FX 1 / FX 2 cells move up one row (y 56, 53 px high: the grid's row).
 * A press opens STOCK's MOD page (screen 0x13) for the picked pad (stock's own pick, + 0x28d4, while + 0x28e0 says
 * one is: the send bars show then; with none picked a press does nothing) and that send (0xd9 fx1send / 0xda fx2send):
 * Source / Amount x 3 and Learn, saved by stock as <modsource dest="fx1send" ...>. The view's vtable is a copy of
 * stock's in bank 2 with its notify replaced, put in place once by the GUI frame hook (fxs_frame) when bank 2 is live.
 *   The MOD page takes its target from the pad view's focused knob when it opens (0x0808b9f4), so the press leaves a
 *   request in the J3 block, and the frame hook (right after the GUI handled the open, before the frame is drawn) sets
 *   the page's pad and target through stock's setter (FUN_080b76a4) and refreshes it with stock's 0x66.
 *
 * WHAT A SEND'S SLOTS DO. Stock keeps them but its engine ignores them (the pad's engine list holds none).
 *   LFO 1 / 2 / 3, Amount a (+-1000): the send moves AROUND its fader x: x + a x the LFO's value, clamped to 0..1000.
 *     Audio side, at stock's four send mixes (FUN_0804db4c from the Sample / Multi pad render @0x0805aa2a / 0x0805aa42,
 *     Clip / Slicer @0x08068bb0 / 0x08068c04, r4 = the engine pad, r3 = the send's gain, s0 = its value): the gain
 *     10^(2(x/1000 - 1)) times 10^(a x lfo / 500), at most 1; at or below x + a x lfo = 0 the send is not mixed.
 *     (2.7) A fader at 0 opens too: stock never calls its mix for a gain of 0, so fx34.c's pad output mix calls
 *     fxs_open12 for an LFO / SEQ send at 0 that a slot can open (fxs_open_mask; base 10^-2, the fader-0 end of
 *     stock's law); a send with a LIVE REC slot opens at 0 while its take plays (its gain, lr_send). LFO 2 / 3 are lfo.c's per-pad values
 *     (marked in use here, so lfo.c works them out); LFO 1 is stock's: per note on Sample / Multi pads (the pad's
 *     newest note's), the pad's own on Clip / Slicer pads (lfo1_of). The slots add up.
 *   CC (channel, number, by stock's Learn): the CC MOVES THE FADER, through stock's set path (FUN_0809fa50, app
 *     message 0x6e {pad, 0xd9 / 0xda, round(cc x 1000 / 127)}): the bar, the Mixer and the pages follow, a send at 0
 *     opens, the value is the pad's setting, saved as a fader move is. GUI side: the frame hook compares stock's CC table (*0x240445d0 + 0x2b4: per channel
 *     CC 0..119, value cc x 128 / 16383) with the value it last saw, for the CC-driven sends only. No audio-side code.
 *   SEQ (V2.3, seqsrc.c), Amount a: as an LFO, with the sequence's value (0..1, its glide at least 10 ms here) in
 *     the same law; a state per slot, which read_pad asks seqsrc.c for.
 *   SCRIPT (2.13, scr.h), Amount a: the same with the script's value, below 0 too.
 *   Other sources on a send do nothing (as in stock).
 * FX 3 / FX 4 (fx34.c's page 2 of the grid): the same "..." open the MOD page on the picked pad's FX 3 / FX 4 send,
 *   targets 0x14e fx3send / 0x14f fx4send (registered by fx34.c: "FX3 Send:" / "FX4 Send:"; stock saves and loads
 *   their slots by those names). The send itself is pad q's id in FX cell row 3 / 4 (fx34.c), so: LFO slots in
 *   fx34.c's own send mix (fxs_mod34, the same law, for a send that has one, its fader at 0 too); a CC moves the fader
 *   through stock's set path on that row (fx34_send_set), the grid's marker and bar with it.
 * The slots are read GUI side into the J3 block (struct fxs): one pad a frame, and the MOD page's pad every frame
 * while it is open, so an edit there takes effect at once; a pad whose slots hash as last time costs only the hash. The audio side reads only that summary. An LFO 2 / 3 a
 * send no longer uses stops being worked out (lfo_release), as lfo.c does for any other target.
 */
#include <stdint.h>
#include "core/j3.h"
#include "modulation/lfo.h"
#include "stepmod/stepmod.h"
#include "liverec/liverec.h"
#include "macro/macro.h"
#include "scripts/scr.h"

void pdfx_lfo_use(const uint8_t *j3);   /* padfx.c */

#define FN(addr) ((addr) | 1u)
struct msg {
    uint16_t id, _r0;
    uint32_t tag;
    uint16_t pad, _r1;
    int32_t a, b, c;
};
struct ref {
    uint32_t tag;
    uint16_t id, _r;
};
typedef void (*set_screen_fn)(uint8_t *app, int screen, int a, int b);
typedef int (*msg_fn)(uint8_t *view, const struct msg *m);
typedef int (*set_param_fn)(uint8_t *app, const struct ref *ref, int id, int value, int extra);
typedef void (*mix_fn)(void *bus, void *src, float gain);
typedef void (*w_fn)(uint8_t *w);
typedef void (*w_int_fn)(uint8_t *w, int v);
typedef void (*w_text_fn)(uint8_t *w, const char *text);
typedef void (*w_ptr_fn)(uint8_t *w, const void *p);
typedef void (*vfn)(void);
#define fw_set_screen ((set_screen_fn)FN(0x0809eaec))
#define fw_set_param  ((set_param_fn)FN(0x0809fa50))   /* the app's set handler (message 0x6e) */
#define fw_mix        ((mix_fn)FN(0x0804db4c))         /* a pad's mix into an FX bus at a gain */
#define fw_grid_notify ((msg_fn)FN(0x080abe78))        /* the FX grid's notify (vtable word 0x080f0838) */
#define fw_post       ((msg_fn)FN(0x080aed14))         /* a widget's post up to its parent */
#define fw_btn_label  ((w_text_fn)FN(0x080a3dec))
#define fw_btn_font   ((w_int_fn)FN(0x080a3ea6))
#define fw_child_add  ((w_ptr_fn)FN(0x080aec44))
#define fw_mod_ref    ((w_ptr_fn)FN(0x080b76a4))       /* the MOD view's pad (+ 0x9e4c, + 0x500, its rows) */
#define fw_mod_msg    ((msg_fn)FN(0x080b7878))         /* the MOD view's message handler */

#define APP ((uint8_t *)0x24020088u)
#define APP_SCREEN 0x8ca4
#define APP_PADS 0x1840u           /* the app's pad cells: + row x 0xf0 + col x 0x30 */
#define CELL_MODS 0x10             /* ... its modulation slots (12 bytes each), their count + 0x14 */
#define GUI_PTR (*(uint8_t *volatile *)0x24002e6cu)
#define GUI_VIEW 0x2b4             /* the view on screen */
#define GUI_REDRAW 0x2b8           /* the GUI holder (+ 0x280): + 0x38 / + 0x39 = redraw / full redraw */
#define REF_TAG 0x080eaf38u
#define MSG_TAG 0x080cfba4u
#define SCR_GRID 0x30
#define SCR_XY 0x37
#define SCR_EQ 0x36
#define SCR_MOD 0x13
#define MSG_MOD 0x56               /* app: open the MOD page {pad, target} (FUN_0809f2d0) */
#define P_FX1 0xd9
#define P_FX2 0xda
#define P_FX3 0x14e                /* fx34.c's FX 3 / FX 4 sends as modulation targets */
#define P_FX4 0x14f
int fx34_page2(void);              /* fx34.c: the grid shows FX 3 / FX 4 */
void seqsrc_pad(const uint8_t *fxs, unsigned p, uint8_t *at);              /* seqsrc.c */
int seqsrc_send(const uint8_t *fxs, unsigned b, const uint16_t *code, uint8_t *at);
float seqsrc_send_y(const uint8_t *fxs, unsigned b, const int16_t *amt);
void fx34_send_set(unsigned q, unsigned fx4, int v);
float lr_send(const uint8_t *j3, unsigned ln, unsigned sb, float g);   /* liverec_eng.c: LIVE REC on a send */
void sqp_src_count(uint8_t *v);    /* seqpage.c: the MOD page's Source list count (LIVE REC's 18th row on a pad's page) */

#define GRID 0x6bd40u              /* the FX grid view in the GUI */
#define GRID_VT 0x080f0808u
#define G_FX1 0x1a34u              /* FX 1 / FX 2 cells */
#define G_FX2 0x1bd4u
#define G_DOTS1 0x26f0u            /* stock's spare plain buttons (0xa0 bytes each, built by the ctor, never shown) */
#define G_DOTS2 0x2790u
#define G_PICK 0x28d4u             /* the picked pad, u16 */
#define G_PICKED 0x28e0u           /* a pad is picked (the send bars show) */
#define W_RECT 0x04
#define W_ID 0x14
#define W_PARENT 0x2c
#define VT_RECT 0x20
#define ID_DOTS 0x7e6              /* "..." FX 1, FX 2 = + 1 */
#define MODV 0x83f58u              /* the MOD view in the GUI */
#define M_TARGET 0x9e50u

/* ---- the summary the GUI side keeps and the audio side reads (J3 block + J3_FXS) ---- */
struct fxs_send {
    int16_t amt[3];                /* the slots' Amounts, -1000..1000 */
    uint8_t lfo;                   /* slot i's LFO 1..3 in bits 2i..2i+1, 0 = none; SND_SEQ, SND_MAC: its other sources */
    uint8_t ch, cc;                /* the CC slot: channel 0..15 and number 0..119; ch 0xff = none */
    uint8_t last;                  /* the CC value last seen | 0x80, 0 = not seen yet */
};
#define SND_LFO 0x3fu
#define SND_SEQ 0x40u              /* a SEQ slot (its state: seqsrc.c) */
#define SND_MAC 0x80u              /* 2.12: a slot with a macro (which: struct mac snd[]) */
/* struct mac snd[]: what slot i has, in bits 4 i .. */
#define MARK_MACRO 7u              /* a macro's number + 1 */
#define MARK_SCRIPT 8u             /* 2.13: a script */
#define MARKS_MACRO 0x777u         /* the macros of the three slots */
struct fxs {
    uint32_t lfo;                  /* bit pad x 2 + send: an LFO slot on it */
    uint32_t cc;                   /* bit pad x 2 + send: a CC slot on it */
    uint8_t scan, pend;            /* the next pad to read; frames left for a MOD page request */
    uint16_t pend_pad, pend_dest;
    uint16_t lr_gate;              /* liverec_eng.c's (2.6): its tick runs while the low byte is not 0; the high one is
                                      padfx.h's PF_GATE (2.10): both in one load from the J3 block */
    uint32_t lfo34, cc34;          /* the same for FX 3 / FX 4: bit pad x 2 + send, its summary s[32 + bit] */
    uint32_t sig[16];              /* each pad's slots as last read (a hash; 0 = not read yet) */
    uint32_t seq, seq34;           /* bit pad x 2 + send: a SEQ, a macro's or an LREC slot on it (the SEQ states: seqsrc.c, by s[]
                                      index; the send mixes' one mask test, fx34.c's too) */
    struct fxs_send s[64];
};
/* LIVE REC on the sends (2.6, liverec_eng.c lr_send): struct fxs is full, so this goes in J3_LREC's bytes after
   struct lr_state (liverec.h; nothing else uses them) */
struct fxs_lr {
    uint32_t lrm, lrm34;           /* bit pad x 2 + send: an LREC slot on it, its lane in lr[] */
    uint32_t sqr, sqr34;           /* bit pad x 2 + send: a SEQ or a macro's slot on it (seq / seq34 without the LREC sends) */
    uint8_t lr[32];                /* s[] index i: the LREC slot's lane in nibble i & 1 of lr[i / 2] */
};
_Static_assert(sizeof(struct lr_state) % 4u == 0 && sizeof(struct lr_state) + sizeof(struct fxs_lr) <= J3_LREC_BYTES,
               "the sends' LIVE REC lanes fit J3_LREC after struct lr_state");
static inline struct fxs_lr *fxs_lr_of(const struct fxs *f)
{
    return (struct fxs_lr *)((uint8_t *)f - J3_FXS + J3_LREC + sizeof(struct lr_state));
}
static inline __attribute__((always_inline)) unsigned lr_lane_at(const struct fxs_lr *r, unsigned sb)
{
    return (unsigned)(r->lr[sb >> 1] >> ((sb & 1u) * 4u)) & 0xfu;
}
_Static_assert(sizeof(struct fxs) <= J3_FXS_BYTES, "j3.h gives the FX sends J3_FXS_BYTES");
_Static_assert(__builtin_offsetof(struct fxs, lr_gate) == 14, "liverec_eng.c LR_GATE reads it there");
_Static_assert(__builtin_offsetof(struct fxs, lfo34) == J3_FXS_LFO34 && __builtin_offsetof(struct fxs, seq34) == J3_FXS_SEQ34
               && __builtin_offsetof(struct fxs, lfo) == J3_FXS_LFO && __builtin_offsetof(struct fxs, seq) == J3_FXS_SEQ,
               "fx34.c reads the four masks there");

#define RCC_AHB4ENR (*(volatile uint32_t *)0x580244e0u)
#define BKPRAMEN (1u << 28)
#define PRISM_MEM (*(volatile uint32_t *)0x38800f70u)   /* master.c's block, as padshape.c j3_block_b2 finds it */
#define PRISM_CHECK (*(volatile uint32_t *)0x38800f74u)
#define PRISM_KEY 0x5052534du
#define MASTER_BYTES (0x56800u + 0x3e110u)

/* a message as stock's views post them (field by field: an initializer here would be a call to the cave's memset) */
static void msg_set(struct msg *m, uint16_t id, uint16_t pad, int32_t a)
{
    m->id = id;
    m->_r0 = 0;
    m->tag = MSG_TAG;
    m->pad = pad;
    m->_r1 = 0;
    m->a = a;
    m->b = 0;
    m->c = 0;
}

static uint8_t *master_b2(void)
{
    if (!(RCC_AHB4ENR & BKPRAMEN))
        return 0;
    uint32_t m = PRISM_MEM;
    return m >= 0xc0000000u && m < 0xc4000000u - MASTER_BYTES && (m ^ PRISM_KEY) == PRISM_CHECK ? (uint8_t *)m : 0;
}

static struct fxs *fxs_of(const uint8_t *m)
{
    uint32_t a = m ? *(const volatile uint32_t *)(m + J3_PTR_OFFSET) : 0;
    return a >= 0xc0000000u && a <= 0xc4000000u - J3_BYTES ? (struct fxs *)(a + J3_FXS) : 0;
}

/* ---- page order (bl @0x080a32b2 / 0x080a32be / 0x080a32ca: stock's 0x37 / 0x30 / 0x36) ---- */
int fx34_next(int now); /* fx34.c: Grid (FX 1 / FX 2) -> the grid's FX 3 / FX 4 page -> XY -> EQ -> Grid */

void fx_order_b2(uint8_t *app, int screen, int a, int b)
{
    (void)screen;
    fw_set_screen(app, fx34_next(app[APP_SCREEN]), a, b);
}

/* ---- the send mix (bl FUN_0804db4c at the four sites): r4 = the engine pad, passed on in r2 ---- */
static inline float exp2_f(float x)
{
    int i = (int)x - (x < 0.0f);
    float f = x - (float)i, p = 1.0f + f * (0.6565f + f * 0.3435f);
    union { float f; uint32_t u; } v;
    v.u = (uint32_t)(i + 127) << 23;
    return v.f * p;
}

/* LFO 1 is stock's per-note LFO: a Sample / Multi pad's newest voice's (the pad's + 0x2c, while it sounds and is still
   this pad's: voice + 4 = the pad's id (pad + 0x18), its envelope's stage + 0x2c not 0; its LFO source object at + 0x520, read at + 4); a
   Clip / Slicer pad's own (FUN_08067018 attaches pad + 0x388 for source 4, read at + 4) */
static inline __attribute__((always_inline)) float lfo1_of(const uint8_t *pad, uint32_t id, int class_b)
{
    if (class_b)
        return *(const float *)(pad + 0x38c);
    const uint8_t *v = *(const uint8_t *const *)(pad + 0x2c), *pool = *(const uint8_t *const *)(pad + 0x24);
    return v >= pool && v < pool + 32 * 0x540 && v[0x2c] && *(const uint32_t *)(v + 4) == id ? *(const float *)(v + 0x524)
                                                                                              : 0.0f;
}

/* an LFO 2 / 3 (its bit in 'active') that did not run for a send: padfx.c may run it alone; lfo.c works it out from the next block on */
static __attribute__((noinline, cold)) void lfo_use(const struct fxs *f, struct lfo_state *ls, unsigned b)
{
    pdfx_lfo_use((const uint8_t *)f - J3_FXS);
    ls->active |= 1u << b;
}

/* send sb's slots with a macro, the sum of Amount x value (values: macro.c mac_tick's of this block) */
static __attribute__((noinline)) float mac_y(const struct fxs *f, unsigned sb, const int16_t *amt)
{
    const uint32_t engine = ENGINE_NOW;
    float y = 0.0f;
    for (unsigned m = *(const volatile uint16_t *)&MAC((const uint8_t *)f - J3_FXS)->snd[sb]; m; m >>= 4, amt++)
        if (m & 7u)
            y += (float)*amt * mac_value(engine, (m & 7u) - 1u);
    return y;
}

/* send e's LFO / SEQ / macro slots on pad p (id): the gain x 10^(sum of Amount x value / 500), at most 1; 0 at or below the
   fader-0 gain 10^-2 (x + sum <= 0: the send closed) */
static float lfo_gain(uint8_t *m, const struct fxs *f, unsigned sb, const uint8_t *pad, uint32_t id, unsigned p,
                      int class_b, float gain)
{
    struct lfo_state *ls = (struct lfo_state *)(m + LFO_OFFSET);
    const struct fxs_send *e = &f->s[sb];
    unsigned l = e->lfo;
    float y = l & SND_SEQ ? seqsrc_send_y((const uint8_t *)f, sb, e->amt) : 0.0f;
    if (__builtin_expect(l & SND_MAC, 0))
        y += mac_y(f, sb, e->amt);
    l &= SND_LFO;
    for (unsigned i = 0; l; i++, l >>= 2) {
        const unsigned k = l & 3u;
        float v;
        if (!k)
            continue;
        if (k == 1)
            v = lfo1_of(pad, id, class_b);
        else if (ls->magic == LFO_MAGIC) {
            if (__builtin_expect(!(ls->active >> (p * 2u + k - 2u) & 1u), 0))
                lfo_use(f, ls, p * 2u + k - 2u);
            v = ls->l[p][k - 2].value;
        } else
            continue;
        y += (float)e->amt[i] * v;
    }
    gain *= exp2_f(y * (3.3219281f / 500.0f));        /* 10^(a x lfo / 500) */
    return gain > 1.0f ? 1.0f : gain <= 0.01f ? 0.0f : gain;
}

void fxs_mix(void *bus, void *src, const uint8_t *pad, const float *gp, float gain)
{
    uint8_t *m = master_b2();
    const struct fxs *f = fxs_of(m);
    uint32_t id = *(const uint32_t *)(pad + 0x18), off = (uint32_t)gp - (uint32_t)pad;
    unsigned p = ((id >> 8) & 3u) * 4u + (id & 3u), b = p * 2u + (off == 0x55cu || off == 0xb88u);
    if (f && ((f->lfo | f->seq) >> b & 1u)) {
        const struct fxs_lr *r;
        if ((f->seq >> b & 1u) && ((r = fxs_lr_of(f))->lrm >> b & 1u)) {   /* LIVE REC: the recorded gain (0: not mixed) */
            gain = lr_send((const uint8_t *)f - J3_FXS, lr_lane_at(r, b), b, gain);
            if (!(gain > 0.0f))
                return;
            if (!((f->lfo | r->sqr) >> b & 1u))
                goto mix;                                /* no LFO / SEQ on it: that gain as it is */
        }
        gain = lfo_gain(m, f, b, pad, id, p, off >= 0xb84u, gain);
        if (!(gain > 0.0f))
            return;                                      /* x <= 0: the send closed */
    }
mix:
    fw_mix(bus, src, gain);
}

/* fx34.c's send mix (audio task): pad q's FX 3 (b = q x 2) / FX 4 (+ 1) send at its fader's gain g, its LFO slots
   applied; class_b: a Clip / Slicer pad (its own LFO 1) */
float fxs_mod34(const uint8_t *pad, unsigned b, float g, int class_b)
{
    uint8_t *m = master_b2();
    const struct fxs *f = fxs_of(m);
    if (!f || !((f->lfo34 | f->seq34) >> b & 1u))
        return g;
    const struct fxs_lr *r = fxs_lr_of(f);
    if (r->lrm34 >> b & 1u) {                            /* LIVE REC: the recorded gain (0: not mixed); a fader at 0
                                                            too (fx34.c asks then only while a take can play) */
        g = lr_send((const uint8_t *)f - J3_FXS, lr_lane_at(r, 32u + b), 32u + b, g);
        if (!(g > 0.0f) || !((f->lfo34 | r->sqr34) >> b & 1u))
            return g;
    }
    return lfo_gain(m, f, 32u + b, pad, *(const uint32_t *)(pad + 0x18), b >> 1, class_b, g > 0.0f ? g : 0.01f);
}

/* 2.7: pad's FX 1 / FX 2 sends z (bit 0 / 1) whose fader is at 0 and that their LFO / SEQ slots can open (fx34.c's
   fx34_mix_b2 picks them: fxs_open_mask's bits, the faders read there in the same block). Stock never calls its send
   mix for a gain of 0 (the tests @0x08059ac0 / 0x08059ad2, Clip / Slicer @0x080688c2 / 0x080688d4), so fx34.c's pad
   output mix (the same pad buffer `src`, right after stock's two send sites) calls this: stock's mix into the FX 1 /
   FX 2 bus (bus 0xa / 0xb of the engine's bus table, as stock's sites take it) at the bar position Sum(Amount x
   value), the fader-0 end of stock's law (10^-2) times 10^(Sum / 500). A send whose fader is up is stock's call
   (fxs_mix), never this one. */
#define ENGINE_PTR (*(const volatile uint32_t *)(0x2400a9c0u + 0x9a74u))
#define ENG_BUSES 0x128e0u         /* the engine's bus table: r5 / r7 at stock's send sites, fxret_mix's bufs */
typedef void *(*busget_fn)(void *bufs, int k);
#define fw_bus ((busget_fn)FN(0x0805f37c))
void fxs_open12(void *src, const uint8_t *pad, int class_b, unsigned z)
{
    uint8_t *m = master_b2();
    const struct fxs *f = fxs_of(m);
    uint32_t eng = ENGINE_PTR;
    if (!f || (eng & 3u) || eng < 0x24000000u || eng >= 0x24080000u - ENG_BUSES - 0x16000u)
        return;
    uint32_t id = *(const uint32_t *)(pad + 0x18);
    unsigned p = ((id >> 8) & 3u) * 4u + (id & 3u);
    const struct fxs_lr *r = fxs_lr_of(f);
    z &= (unsigned)((f->lfo | f->seq) >> (p * 2u));     /* the live summary: a slot removed meanwhile */
    for (unsigned e = 0; e < 2; e++)
        if (z >> e & 1u) {
            unsigned b = p * 2u + e;
            float g = 0.01f;
            if ((f->seq & r->lrm) >> b & 1u) {           /* LIVE REC, as fxs_mix: its take's gain (0: not mixed) */
                g = lr_send((const uint8_t *)f - J3_FXS, lr_lane_at(r, b), b, 0.0f);
                if (!(g > 0.0f))
                    continue;
                if (!((f->lfo | r->sqr) >> b & 1u))
                    goto mix;
            }
            g = lfo_gain(m, f, b, pad, id, p, class_b, g);
            if (!(g > 0.0f))
                continue;
mix:
            fw_mix(fw_bus((void *)(eng + ENG_BUSES), 0xa + (int)e), src, g);
        }
}

__attribute__((naked)) void fx_send_b2(void)
{
    __asm__ volatile("mov r2, r4\n\tb fxs_mix");
}

/* ---- the FX grid ---- */
static void set_rect(uint8_t *w, int32_t x, int32_t y, int32_t width, int32_t h)
{
    const int32_t r[4] = {x, y, width, h};
    ((w_ptr_fn)(*(uint32_t *const *)w)[VT_RECT / 4])(w, r);
}

/* view v asks for the MOD page on (cell, dest), which fxs_frame puts there once it is up; via: the cell the app is told: a pad's,
   whose BACK is the screen v is on (FUN_0809f2d0: a cell of an FX or a sequence has another screen number, BACK another way) */
void fxs_mod_open(uint8_t *v, uint16_t cell, uint16_t dest, uint16_t via)
{
    struct fxs *f = fxs_of(master_b2());
    if (!f)
        return;
    f->pend_pad = cell;
    f->pend_dest = dest;
    f->pend = 8;
    struct msg m;
    msg_set(&m, MSG_MOD, via, dest);
    fw_post(v, &m);
}

int fxs_grid_notify(uint8_t *v, const struct msg *n)
{
    if (n->id == 2 && (uint32_t)(n->a - ID_DOTS) < 2u) {
        const uint16_t pad = *(const uint16_t *)(v + G_PICK);
        if (v[G_PICKED])
            fxs_mod_open(v, pad, (uint16_t)((fx34_page2() ? P_FX3 : P_FX1) + (n->a - ID_DOTS)), pad);
        return 0;
    }
    return fw_grid_notify(v, n);
}

/* stock's fourteen entries and the two words after them, the notify ours */
static const vfn grid_vt[16] = {
    (vfn)0x080ac3b5, (vfn)0x080aeaf9, (vfn)0x080aeb1d, (vfn)0x080aebab, (vfn)0x080a370d, (vfn)0x080a3315,
    (vfn)0x080a370f, (vfn)0x080abb41, (vfn)0x080a3715, (vfn)0x080a3317, (vfn)0x080aeb5f, (vfn)0x080a331b,
    (vfn)fxs_grid_notify, (vfn)0x080abc45, 0, 0};

static void grid_install(uint8_t *gui, uint8_t *v)
{
    set_rect(v + G_FX1, 1, 56, 30, 53);
    set_rect(v + G_FX2, 288, 56, 30, 53);
    for (unsigned k = 0; k < 2; k++) {
        uint8_t *b = v + (k ? G_DOTS2 : G_DOTS1);
        if (*(const uint32_t *)(b + W_PARENT))
            continue;
        fw_btn_label(b, "...");
        *(uint32_t *)(b + W_ID) = ID_DOTS + k;
        fw_btn_font(b, 5);
        set_rect(b, k ? 288 : 1, 1, 30, 54);
        fw_child_add(v, b);
    }
    *(const vfn **)v = grid_vt;
    if (*(uint8_t **)(gui + GUI_VIEW) == v)
        gui[GUI_REDRAW] = gui[GUI_REDRAW + 1] = 1;
}

/* ---- the slots ---- */
struct mslot {
    int32_t amount;
    uint16_t src, dest;
    int16_t slot;
    uint16_t _r;
};

/* LFO 2 / 3 (bits 0 / 1) a send's slots use */
static unsigned lfo23(unsigned lfo)
{
    unsigned u = 0;
    for (unsigned i = 0; i < 3; i++, lfo >>= 2)
        if ((lfo & 3u) >= 2u)
            u |= 1u << ((lfo & 3u) - 2u);
    return u;
}

/* The pad's sends no longer use LFO 2 / 3 (`gone`): unless one of lfo.c's recorded routes still does (or the pad has
   more routes than records), it stops being worked out, as lfo_route does for any other target. lfo_route may already
   have cleared it while the summary still had the slot, and fxs_mix set it again: the clear is ours then (the summary
   is off by now, so the audio side no longer sets it). The audio side changes 'active' and the routes too: the flags
   are cleared first (ldrex / strex), then given back to an LFO the routes still use, so a route recorded meanwhile
   keeps its LFO. */
static void lfo_release(struct lfo_state *ls, unsigned p, unsigned gone)
{
    if (ls->magic != LFO_MAGIC)
        return;
    __atomic_fetch_and(&ls->active, ~(gone << (p * 2u)), __ATOMIC_SEQ_CST);
    unsigned keep = ls->full >> p & 1u ? gone : 0u;
    for (unsigned i = 0; i < 8; i++) {
        unsigned src = ls->routes[p][i].src;
        if (src == 5 || src == 6)
            keep |= gone & 1u << (src - 5u);
    }
    if (keep)
        __atomic_fetch_or(&ls->active, keep << (p * 2u), __ATOMIC_SEQ_CST);
}

/* padfx.c (audio task, before lfo_tick): the slots on pad p's filter and delay no longer use LFO 2 / 3 (`gone`): the same,
   unless one of its sends does */
void fxs_lfo_gone(const uint8_t *j3, struct lfo_state *ls, unsigned p, unsigned gone)
{
    const struct fxs *f = (const struct fxs *)(j3 + J3_FXS);
    for (unsigned s = 0; s < 4; s++)
        gone &= ~lfo23(f->s[(s >> 1) * 32u + p * 2u + (s & 1u)].lfo);
    if (gone)
        lfo_release(ls, p, gone);
}

/* an LREC code on send d (slot `slot`) of pad p, the slot's t[].lr so far (0xff none, 0xfe a LIVE REC slot with no lane):
   its lane (0..15) - 2.7: a slot picked LIVE REC (LR_CODE_PEND*) the lane reserved for it, so the REC press reads the
   send in its block; with none, 0xfe: a LIVE REC send all the same (a fader at 0 stays closed), its lane nibble 0xe
   naming no lane of this send (lr_send checks owner and target: stock's gain) unless a slot with a lane comes later */
static __attribute__((noinline)) uint8_t lr_slot_lane(unsigned src, unsigned p, unsigned d, unsigned slot, unsigned was)
{
    if (LR_LANE(src) < LR_LANES)
        return (uint8_t)LR_LANE(src);
    if (!LR_IS_PEND(src))
        return (uint8_t)was;
    int k = lr_soft_lane(0x100u + p, d, slot);
    return (uint8_t)(k >= 0 ? (unsigned)k : 0xfeu);
}

/* What fxs_open_mask (below) keeps from frame to frame. In master.c's block after lfo.c's state, in the 0x1000 bytes it
   gives the LFOs (lfo.h); GUI task only */
#define WC_OFFSET (LFO_OFFSET + 0xc00u)
#define WC_MAGIC 0x34435746u       /* "FWC4" */
struct fxs_wc {
    uint32_t magic;
    uint16_t psq[16];              /* per pad: the sequences whose value pushes one of its sends up (bit n - 1) */
    uint8_t one[12];               /* the pad read_pad read last with a SEQ slot: per send x 3 + slot that sequence n */
    uint8_t onep, _r[3];           /* ... the pad */
    uint32_t lfo[2], seq[2];       /* the answer's two parts, FX 1 / FX 2 and FX 3 / FX 4: opened by an LFO, by a SEQ */
    uint32_t pool;                 /* FXS_WAT's lists: their events */
    uint32_t ver, ids, used, hole; /* zb's: stepmod.h ver, the app's event id counter, its event pool's two words */
    uint32_t shown;                /* ... the sequence the MOD editor's view shows (ed_shown) */
    uint32_t o12, o34;             /* the answer */
    uint16_t needp;                /* the pads whose range it used, */
    uint8_t valid, sdirty;         /* 0: all of it is worked out again; the pads with a SEQ slot (now or before)
                                      read_pad read since the answer: 0, 1 (onep), 2 more */
    uint8_t need[16], cls[16];     /* ... which (pad_class's bits) and what they were */
    uint16_t seqp, seqc;           /* the sequences it looked at (bit n - 1), which of them could be above 0 (seq_up) */
    struct wcp {
        uint32_t ents, key, sig;   /* the store's entries, type | count << 16, the pad's slot hash when looked at */
        uint16_t at[4];            /* the byte offset of lfowave's, lfoamount's, LFO 2's and LFO 3's Wave entry in
                                      `ents` (0xffff: none, read as 0) */
        int32_t dlo, dhi;          /* the slots on lfoamount: their lowest and highest part (per mille) */
    } p[16];
    uint16_t dirty;                /* the pads read_pad wrote since the answer */
    uint16_t modm;                 /* seqp's sequences that were MOD */
    uint16_t zs, zb;               /* the MOD ones whose steps are looked at every frame / only when something says so */
    uint8_t nu, ne, zn, turn;
};
/* the MOD sequences looked at (GUI task only, as struct fxs_wc): from the front (nu) the event list whose first step keeps
   one above 0, from the back (ne) the first list of one with no step at all. In the bytes after lfo.c's state */
#define WAT_OFFSET (LFO_OFFSET + 0x5c0u)
_Static_assert(sizeof(struct lfo_state) <= 0x5c0u, "lfo.c's state ends before the sequences looked at (seqsrc.c's envelopes "
               "start at + 0x600)");
#define FXS_WAT(wc) ((const uint32_t **)((uint8_t *)(wc) - WC_OFFSET + WAT_OFFSET))
_Static_assert(sizeof(struct lfo_state) <= 0xc00u && WC_OFFSET + sizeof(struct fxs_wc) <= LFO_GREY_OFFSET,
               "what is kept fits the LFOs' 0x1000 bytes after lfo.c's state, before ccvis.c's (lfo.h)");
_Static_assert(__builtin_offsetof(struct fxs_wc, o34) == 96 && __builtin_offsetof(struct fxs_wc, needp) == 100
               && __builtin_offsetof(struct fxs_wc, valid) == 102 && __builtin_offsetof(struct fxs_wc, seqp) == 136
               && __builtin_offsetof(struct fxs_wc, p) == 140 && sizeof(struct wcp) == 28,
               "test_sendabs.py and test_guiframe.py read it there");
/* (the one writer of the masks, the slot hashes, the Amounts and the SEQ states fxs_open_mask's kept answer was worked
   out from: it marks the pad, whose sends alone are worked out again) */
__attribute__((optimize("O2"))) static void read_pad(struct fxs *f, unsigned p, struct lfo_state *ls)
{
    const uint8_t *cell = APP + APP_PADS + (p >> 2) * 0xf0u + (p & 3u) * 0x30u;
    const struct mslot *e = *(const struct mslot *const *)(cell + CELL_MODS);
    unsigned n = e ? *(const uint16_t *)(cell + CELL_MODS + 4) : 0u;
    struct { int16_t amt[3]; uint8_t lfo, ch, cc, lr; uint16_t seq[3], mac; } t[4];  /* FX 1, FX 2, FX 3, FX 4 */
    if (n > 32)
        n = 0;
    uint32_t sig = n + 1u;                                 /* unchanged slots: nothing to do (the usual frame) */
    for (const struct mslot *x = e, *z = e + n; x != z; x++) {
        uint32_t w = *(const uint32_t *)((const uint8_t *)x + 4);   /* src, dest: two loads as one */
        sig = (sig ^ (uint32_t)x->amount ^ (w >> 16 | w << 16) ^ (uint32_t)x->slot << 8) * 0x01000193u;
    }
    if (sig == f->sig[p])
        return;
    struct fxs_wc *wc = (struct fxs_wc *)((uint8_t *)ls + (WC_OFFSET - LFO_OFFSET));
    if (!f->sig[p])
        wc->valid = 0;                               /* the pad's first read since the start: nothing is kept over a reset */
    wc->dirty |= (uint16_t)(1u << p);
    f->sig[p] = sig;
    for (unsigned s = 0; s < 4; s++) {               /* field by field: no memset in bank 2 */
        t[s].amt[0] = t[s].amt[1] = t[s].amt[2] = 0;
        t[s].lfo = t[s].cc = 0;
        t[s].ch = 0xff;
        t[s].seq[0] = t[s].seq[1] = t[s].seq[2] = t[s].mac = 0;
        t[s].lr = 0xff;
    }
    for (unsigned i = 0; i < n; i++) {
        unsigned d = e[i].dest, s = d - P_FX1, src = e[i].src, slot = (unsigned)e[i].slot;
        if (s > 1)
            s = d - P_FX3 < 2u ? d - P_FX3 + 2u : 4u;
        if (s > 3)
            continue;
        if (((src >= 4 && src <= 6) || STEPMOD_IS_SRC(src) || MAC_IS_SRC(src) || SCR_IS_SRC(src)) && slot < 3) {
            int32_t a = e[i].amount;
            if (src <= 6)
                t[s].lfo |= (uint8_t)((src - 3u) << (2 * slot));
            else if (MAC_IS_SRC(src))
                t[s].mac |= (uint16_t)((MAC_OF(src) + 1u) << (4 * slot));
            else {
                t[s].seq[slot] = (uint16_t)src;
                if (SCR_IS_SRC(src))
                    t[s].mac |= (uint16_t)(MARK_SCRIPT << (4 * slot));
            }
            t[s].amt[slot] = (int16_t)(a < -1000 ? -1000 : a > 1000 ? 1000 : a);
        } else if (LR_IS_SRC(src) && slot < 3) {
            if (t[s].lr >= 0xfeu)                          /* the first LREC slot on a send with a lane plays */
                t[s].lr = lr_slot_lane(src, p, d, slot, t[s].lr);
        } else if ((src & 0x8000u) && t[s].ch == 0xff && (src & 0x7fu) < 120) {
            t[s].ch = (uint8_t)((src >> 7) & 0xfu);
            t[s].cc = (uint8_t)(src & 0x7fu);
        }
    }
    struct fxs_lr *r = fxs_lr_of(f);
    unsigned was = 0, now = 0;                             /* LFO 2 / 3 the pad's sends no longer use */
    unsigned sqs = (r->sqr >> (p * 2u) & 3u) | (r->sqr34 >> (p * 2u) & 3u) << 2;   /* the sends with a SEQ state so far
                                                              (each has its bit in sqr, below), or a SEQ slot
                                                              now: seqsrc.c has nothing to do for the others (one
                                                              with a macro alone: nothing either, it finds none) */
    for (unsigned s = 0; s < 4; s++) {
        was |= lfo23(f->s[(s >> 1) * 32u + p * 2u + (s & 1u)].lfo);
        now |= lfo23(t[s].lfo);
        if (t[s].seq[0] | t[s].seq[1] | t[s].seq[2])
            sqs |= 1u << s;
    }
    uint8_t at[12];
    if (sqs) {
        wc->sdirty = wc->sdirty ? 2 : 1;
        wc->onep = (uint8_t)p;
        for (unsigned i = 0; i < 12u; i++)
            wc->one[i] = 0;
        seqsrc_pad((const uint8_t *)f, p, at);
    }
    for (unsigned s = 0; s < 4; s++) {
        unsigned b = p * 2u + (s & 1u);
        struct fxs_send *d = &f->s[(s >> 1) * 32u + b];
        uint32_t bit = 1u << b, *lm = s > 1 ? &f->lfo34 : &f->lfo, *cm = s > 1 ? &f->cc34 : &f->cc;
        uint32_t *sm = s > 1 ? &r->sqr34 : &r->sqr, *rm = s > 1 ? &r->lrm34 : &r->lrm, *vm = s > 1 ? &f->seq34 : &f->seq;
        unsigned sb = (s >> 1) * 32u + b, sh = (sb & 1u) * 4u;
        if (!t[s].lfo)
            *lm &= ~bit;                                   /* off for the audio side first */
        const unsigned sq = t[s].seq[0] | t[s].seq[1] | t[s].seq[2], marks = t[s].mac, mac = marks & MARKS_MACRO;
        if (!(sq | mac))
            *sm &= ~bit;
        if (t[s].lr == 0xff || (t[s].lr & 0xfu) != lr_lane_at(r, sb))
            *rm &= ~bit;
        *vm = *sm | *rm;
        d->amt[0] = t[s].amt[0];
        d->amt[1] = t[s].amt[1];
        d->amt[2] = t[s].amt[2];
        if (marks)
            MAC((uint8_t *)f - J3_FXS)->snd[sb] = (uint16_t)marks;   /* (before the audio task is told) */
        __asm__ volatile("" ::: "memory");
        *(volatile uint8_t *)&d->lfo = (uint8_t)(t[s].lfo | (sq ? SND_SEQ : 0u) | (mac ? SND_MAC : 0u));
        if (!marks)
            MAC((uint8_t *)f - J3_FXS)->snd[sb] = 0;
        if (sqs >> s & 1u) {                               /* SEQ: a state per slot (seqsrc.c), before the flag */
            if (seqsrc_send((const uint8_t *)f, sb, t[s].seq, at + 3u * s))
                *sm |= bit;
            if (t[s].lr == 0xff)                           /* (as seqs_open picks them) */
                for (unsigned i = 0; i < 3; i++)
                    if (at[3u * s + i] && t[s].amt[i] > 0 && !(t[s].lfo >> (2u * i) & 3u) && STEPMOD_IS_SRC(t[s].seq[i]))
                        wc->one[3u * s + i] = (uint8_t)STEPMOD_SRC_SEQ(t[s].seq[i]);
        }
        if (mac)
            *sm |= bit;
        if (t[s].lr != 0xff) {
            r->lr[sb >> 1] = (uint8_t)((r->lr[sb >> 1] & ~(0xfu << sh)) | (t[s].lr & 0xfu) << sh);   /* the lane first */
            *rm |= bit;
        }
        *vm = *sm | *rm;
        if (t[s].lfo)
            *lm |= bit;
        if (d->ch != t[s].ch || d->cc != t[s].cc)
            d->last = 0;                                   /* a new CC: its value now is not a move */
        d->ch = t[s].ch;
        d->cc = t[s].cc;
        *cm = t[s].ch == 0xff ? *cm & ~bit : *cm | bit;
    }
    if (was & ~now)
        lfo_release(ls, p, was & ~now);
}

/* ---- 2.7: the sends a fader at 0 can open ---- */
/* A send at fader 0 opens only where the Sum of its slots' Amount x value goes above 0 (lfo_gain: a Sum <= 0 gives at
   most the fader-0 gain 10^-2, not mixed). fxs_open_mask says which can (bit pad x 2 + send): no LIVE REC slot on it,
   and a slot that can push it up: a SEQ with Amount > 0 whose sequence can be above 0; an LFO 2 / 3 with Amount > 0;
   an LFO 2 / 3 with Amount < 0 on a bipolar wave; LFO 1 as its range allows. Any other send at 0 stays closed whatever
   its sources do, so its pad keeps 2.6's path bit for bit: no mix buffer of its own for it, its LFOs not marked in use
   by it.
   The ranges, from the pad's store (as lfo.c and the engine read it, GUI side):
   - SEQ (seqsrc.c): its state follows sequence n (seqsrc_send_list; no state: always 0): the step's value / 127, 0 for
     an empty step and while the sequence is not MOD or not playing (stepmod_value). It counts only while sequence n is
     MOD (struct stepmod mask) with a step above 0 in one of its four patterns (seq_up: an event whose value is not 0).
   - LFO 2 / 3 (lfo.c shape(), its Wave at 0x1a9 / 0x1ad; out of its list lfo.c plays Sine): Tri+, Sine+, Sqr+, ExpDn,
     ExpUp 0..1, the others -1..1 (Random / Drift too).
   - LFO 1, stock's (its value, voice + 0x524 / Clip-Slicer pad + 0x38c, is FUN_0806f108's wave x depth): the wave
     FUN_080705e8 plays for lfowave w (param 8; the byte (w + 1) & 0xff through FUN_0806eea8, stock's list Saw, Rev Saw,
     Triangle, Pos Tri, Sine, Pos Sine, Square, Pos Square, Random): Pos Tri |phase| x 2^-31, Pos Sine (table + 1) / 2
     (its table 0x080e55fc: -0.9999999 .. 0.9999999), Pos Square (phase & 2^31) x 2^-31 are >= 0, the others -1..1;
     the depth (FUN_0806fb30) is lfoamount / 1000 (param 0xb) plus Amount / 1000 x value for each slot that targets it,
     clamped to -1..1 (its +0x28 / +0x2c). Its lowest is lfoamount plus each slot's lowest part, its highest lfoamount
     plus each slot's highest part (per mille): a slot with Amount 0 or source None adds nothing, ENV (source 1) and
     VEL (0xd), 0..1, add Amount on their own side, any other source counts as -1..1 (-|Amount| .. +|Amount|). LFO 1
     can be above 0 where the highest depth is (a bipolar wave: or the lowest is below 0), below 0 where the lowest
     depth is below 0 (a bipolar wave: or the highest is above 0).
   Those settings are read through the entry each was found at in the pad's store (fw_setting's own look is a walk of
   the store, ~700 instructions for an id at its end); a store whose entries, type or count moved, or whose entry no
   longer holds its id, is looked up again the way fw_setting does (its first entry with the id, else 0). The slots on
   lfoamount are read from the pad's slots when their hash (struct fxs sig[]) moved.
   The answer is kept (struct fxs_wc) in two parts, the sends an LFO opens and the sends a SEQ opens; what each came from
   is looked at every frame, and only the pad or the sequences that moved are worked out again (open_redo):
   - the slots, their masks, Amounts and SEQ states: read_pad is their one writer (this task too); it marks the pad;
   - the settings a pad's ranges were read from: compared where they are (struct fxs_wl);
   - the MOD sequences: seqs_same. */
#define P_LFO1W 0x8u               /* stock's lfowave, lfoamount */
#define P_LFO1A 0xbu
#define P_LFO23 0x1a9u             /* lfo.c: LFO 2's Wave, LFO 3's at + 4 */
#define SRC_ENV 0x1u               /* the slot sources LFO 1's depth can only be raised by with Amount >= 0 (0..1) */
#define SRC_VEL 0xdu
#define DEPTH_ALL 0x1000000        /* a range no store value or slot sum reaches here (|Amount| < 2^15, 32 slots) */
#define LFO_WAVES 12u              /* lfo.c's list; out of it lfo.c plays Sine (4) */
#define LFO_UNIPOLAR 0x6a8u        /* lfo.c's Tri+, Sine+, Sqr+, ExpDn, ExpUp (0..1); the others -1..1, Drift too */
#define LFO1_POS 0xa8u             /* stock's Pos Tri, Pos Sine, Pos Square (FUN_080705e8: >= 0) */
#define WC_NONE 0xffffu
static const uint16_t wc_id[4] = {P_LFO1W, P_LFO1A, P_LFO23, P_LFO23 + 4u};

/* the cached entry j still holds its id (the store's entries, type and count as when it was looked up) */
static inline int wc_ok(const struct wcp *c, const uint8_t *ents, unsigned j)
{
    return c->at[j] == WC_NONE || *(const uint16_t *)(ents + c->at[j]) == wc_id[j];
}
static inline int32_t wc_val(const struct wcp *c, const uint8_t *ents, unsigned j)
{
    return c->at[j] == WC_NONE ? 0 : *(const int32_t *)(ents + c->at[j] + 4u);
}

/* pad p's ranges, the ones asked for (need: bit 0 LFO 1, bit 2 / 3 LFO 2 / 3): bit 0 / 1 LFO 1 can be above / below 0,
   bit 2 / 3 LFO 2 / 3 bipolar */
static __attribute__((noinline)) unsigned pad_class(struct wcp *c, const uint8_t *st, uint32_t sig, unsigned need)
{
    const uint8_t *ents = *(const uint8_t *const *)(st + 4);
    uint32_t key = *(const uint32_t *)(st + 8);          /* the store's type (u16) and count (u16) */
    if ((uint32_t)ents != c->ents || key != c->key || ((need & 1u) && (!wc_ok(c, ents, 0) || !wc_ok(c, ents, 1)))
        || ((need & 4u) && !wc_ok(c, ents, 2)) || ((need & 8u) && !wc_ok(c, ents, 3))) {
        c->at[0] = c->at[1] = c->at[2] = c->at[3] = WC_NONE;   /* fw_setting's look (its first entry with the id) */
        for (unsigned i = key >> 16; i-- > 0;) {         /* backwards: the first entry with the id is kept */
            unsigned id = *(const uint16_t *)(ents + 8u * i);
            for (unsigned j = 0; j < 4; j++)
                if (id == wc_id[j])
                    c->at[j] = (uint16_t)(8u * i);
        }
        c->ents = (uint32_t)ents;
        c->key = key;
    }
    unsigned r = 0;
    if (need & 1u) {
        if (c->sig != sig) {                             /* the slots moved: those on lfoamount (as read_pad reads them;
                                                            the engine gets an Amount as 16 bits) */
            const struct mslot *e = *(const struct mslot *const *)(st + CELL_MODS);
            unsigned k = e ? *(const uint16_t *)(st + CELL_MODS + 4) : 0u;
            int32_t lo = 0, hi = 0;
            if (k > 32)
                k = 0;
            for (unsigned i = 0; i < k; i++) {
                int32_t a = (int16_t)e[i].amount;
                unsigned src = e[i].src;
                if (e[i].dest != P_LFO1A || !a || !src)
                    continue;
                if (src == SRC_ENV || src == SRC_VEL)
                    *(a < 0 ? &lo : &hi) += a;
                else {
                    lo -= a < 0 ? -a : a;
                    hi += a < 0 ? -a : a;
                }
            }
            c->dlo = lo;
            c->dhi = hi;
            c->sig = sig;
        }
        int32_t amt = wc_val(c, ents, 1);
        amt = amt < -DEPTH_ALL ? -DEPTH_ALL : amt > DEPTH_ALL ? DEPTH_ALL : amt;
        unsigned up = amt + c->dhi > 0, down = amt + c->dlo < 0;
        unsigned w = ((unsigned)wc_val(c, ents, 0) + 1u) & 0xffu;   /* FUN_0806eea8's byte: 1 .. 9 stock's list */
        r = w - 1u < 9u && (LFO1_POS >> (w - 1u) & 1u) ? up | down << 1 : (up | down) * 3u;
    }
    for (unsigned k = 2; k < 4; k++)
        if (need >> k & 1u) {
            unsigned w = (unsigned)wc_val(c, ents, k);
            r |= (~LFO_UNIPOLAR >> (w < LFO_WAVES ? w : 4u) & 1u) << k;
        }
    return r;
}

/* What the kept answer's ranges were read from, as places with what they held: per pad in needp its store's two words
   (pad store + 4: the entries; + 8: type, count), and per setting a range took from it the entry (its id, its value).
   A frame where every place still reads the same has the same ranges. A pad's places have their own spot in each list,
   so one pad's change writes that pad's alone; a spot not in use names a constant that never moves (wl_none), and a row
   of four pads with none in use is passed over. In the LFOs' bytes between seqsrc.c's pad envelopes and struct fxs_wc.
   GUI task only; read while fxs_wc valid (written with it) */
#define WL_OFFSET (LFO_OFFSET + LFO_WL)
struct fxs_wl {
    uint8_t row[5], _r;            /* the rows (bit pad / 4) with a place in use: e[0..3]; the stores */
    uint16_t in[5];                /* ... the pads */
    uint32_t st[16][3];            /* the store's place, its two words */
    uint32_t e[4][16][2];          /* per wc_id[]: the entry, its value */
};
_Static_assert(WL_OFFSET + sizeof(struct fxs_wl) <= WC_OFFSET, "the list ends before struct fxs_wc (seqsrc.c checks "
               "that its envelopes end before it)");
static const uint32_t wl_none[5][2] = {{P_LFO1W, 0}, {P_LFO1A, 0}, {P_LFO23, 0}, {P_LFO23 + 4u, 0}, {0, 0}};
static const uint8_t *pad_store(unsigned p)
{
    return APP + APP_PADS + (p >> 2) * 0xf0u + (p & 3u) * 0x30u;
}
/* pad p's places, for the ranges `need` (0: none) */
static __attribute__((noinline, optimize("O2"))) void wl_pad(struct fxs_wl *w, const struct wcp *c, unsigned p, unsigned need)
{
    for (unsigned j = 0; j < 5; j++) {                   /* need: bit 0 LFO 1's two, bit 2 / 3 LFO 2 / 3 */
        unsigned use = j == 4 ? need != 0 : (need >> (j < 2 ? 0 : j) & 1u) && c->at[j] != WC_NONE;
        const uint32_t *a = use ? j == 4 ? (const uint32_t *)(pad_store(p) + 4u) : (const uint32_t *)(c->ents + c->at[j])
                                : wl_none[j];
        uint32_t *o = j == 4 ? w->st[p] : w->e[j][p];
        *o++ = (uint32_t)a;
        if (j == 4)
            *o++ = a[0];
        *o = a[1];
        uint32_t in = (w->in[j] & ~(1u << p)) | use << p;
        if (in == w->in[j])
            continue;
        w->in[j] = (uint16_t)in;
        in |= in >> 1;
        in = (in | in >> 2) & 0x1111u;
        w->row[j] = (uint8_t)((in | in >> 3 | in >> 6 | in >> 9) & 0xfu);
    }
}
/* the lists with a place that moved: bit j e[j], bit 4 the stores; 0: every place as it was. d adds up a list's byte
   differences (usada8), 0 only if every word is the same (no wrap: 32 words of at most 1020). An entry is read before its
   store's words are judged: its address was one, RAM either way */
static inline __attribute__((always_inline)) uint32_t wl_list(const struct fxs_wl *w, unsigned j, uint32_t d)
{
    uint32_t r = w->row[j];
    const uint32_t *i = &w->e[j][0][0];
    if (r)
        __asm__("1:\tlsrs %[r], %[r], #1\n\tbcc 2f\n\t"
            "ldmia %[i]!, {r1, r2, r3, r4}\n\t"
            "ldrd r1, ip, [r1]\n\tusada8 %[d], r2, ip, %[d]\n\t"
            "ldrd r3, ip, [r3]\n\tusada8 %[d], r4, ip, %[d]\n\t"
            "pkhbt r1, r1, r3, lsl #16\n\tusada8 %[d], r1, %[id], %[d]\n\t"
            "ldmia %[i]!, {r1, r2, r3, r4}\n\t"
            "ldrd r1, ip, [r1]\n\tusada8 %[d], r2, ip, %[d]\n\t"
            "ldrd r3, ip, [r3]\n\tusada8 %[d], r4, ip, %[d]\n\t"
            "pkhbt r1, r1, r3, lsl #16\n\tusada8 %[d], r1, %[id], %[d]\n\t"
            "bne 1b\n\tb 3f\n2:\tadd.w %[i], %[i], #32\n\tbne 1b\n3:"
            : [i] "+r"(i), [d] "+r"(d), [r] "+r"(r) : [id] "r"(wc_id[j] * 0x10001u) : "r1", "r2", "r3", "r4", "ip", "cc", "memory");
    return d;
}
static inline __attribute__((always_inline)) unsigned wl_moved(const struct fxs_wl *w)
{
    uint32_t d = 0, r = w->row[4];
    unsigned bad = 0;
    if (!r)
        return 0;
    const uint32_t *i = &w->st[0][0];
    __asm__("1:\tlsrs %[r], %[r], #1\n\tbcc 2f\n\t"
            "ldmia %[i]!, {r1, r2, r3, r4, r5, r6}\n\t"
            "ldrd r1, ip, [r1]\n\tusada8 %[d], r2, r1, %[d]\n\tusada8 %[d], r3, ip, %[d]\n\t"
            "ldrd r4, ip, [r4]\n\tusada8 %[d], r5, r4, %[d]\n\tusada8 %[d], r6, ip, %[d]\n\t"
            "ldmia %[i]!, {r1, r2, r3, r4, r5, r6}\n\t"
            "ldrd r1, ip, [r1]\n\tusada8 %[d], r2, r1, %[d]\n\tusada8 %[d], r3, ip, %[d]\n\t"
            "ldrd r4, ip, [r4]\n\tusada8 %[d], r5, r4, %[d]\n\tusada8 %[d], r6, ip, %[d]\n\t"
            "bne 1b\n\tb 3f\n2:\tadd.w %[i], %[i], #48\n\tbne 1b\n3:"
            : [i] "+r"(i), [d] "+r"(d), [r] "+r"(r) : : "r1", "r2", "r3", "r4", "r5", "r6", "ip", "cc", "memory");
#define WL_BAD(j) if (__builtin_expect(d != 0, 0)) { bad |= 1u << (j); d = 0; __asm__ volatile(""); }   /* (a branch) */
    WL_BAD(4)
    d = wl_list(w, 0, d);
    WL_BAD(0)
    d = wl_list(w, 1, d);
    WL_BAD(1)
    d = wl_list(w, 2, d);
    WL_BAD(2)
    d = wl_list(w, 3, d);
    WL_BAD(3)
#undef WL_BAD
    return bad;
}
/* ... whose */
static inline __attribute__((always_inline)) uint32_t wl_pads(const struct fxs_wl *w, unsigned bad)
{
    uint32_t d = 0;
    for (unsigned j = 0; j < 5; j++)
        for (uint32_t m = bad >> j & 1u ? w->in[j] : 0u; m; m &= m - 1u) {
            unsigned p = (unsigned)__builtin_ctz(m);
            const uint32_t *o = j == 4 ? w->st[p] : w->e[j][p], *a = (const uint32_t *)o[0];
            if (j == 4 ? a[0] != o[1] || a[1] != o[2] : *(const uint16_t *)a != wc_id[j] || a[1] != o[1])
                d |= 1u << p;
        }
    return d;
}

/* a slot with this mark (MARK_*, others above it) and this Amount can open a send whose fader is at 0 */
static inline __attribute__((always_inline)) int mark_opens(const struct mac *mc, unsigned mark, int amount)
{
    const unsigned macro = mark & MARK_MACRO;
    if (mark & MARK_SCRIPT)
        return amount != 0;
    return macro && amount > 0 && (mc->up >> (macro - 1u) & 1u);
}

/* pad p's four sends: which its LFO slots can open. An LFO 2 / 3 with Amount > 0 opens one whatever its wave, a macro with
   Amount > 0 while it is above 0 or has a MOD SEQ (struct mac up), a script always (it goes above 0 and below); the others ask
   the pad's ranges (pad_class) */
static __attribute__((noinline, optimize("O2"))) void pad_open(const struct fxs *f, struct fxs_wc *wc, struct fxs_wl *wl, unsigned p)
{
    const struct fxs_lr *r = fxs_lr_of(f);
    unsigned need = 0, q[4], open = 0, c = 0;
    for (unsigned s = 0; s < 4; s++) {
        unsigned g = s >> 1, b = p * 2u + (s & 1u), x = 0;
        const struct fxs_send *e = &f->s[g * 32u + b];
        if (((g ? f->lfo34 & ~r->lrm34 : f->lfo & ~r->lrm) >> b) & 1u)
            for (unsigned i = 0, l = e->lfo & SND_LFO; l; i++, l >>= 2) {
                int a = e->amt[i];
                unsigned k = l & 3u;
                if (k && a)                              /* its slot asks pad_class's bit ... (16: opens anyway) */
                    x |= k == 1u ? (a < 0 ? 2u : 1u) : a < 0 ? 1u << k : 16u;
            }
        const struct mac *mc = MAC((const uint8_t *)f - J3_FXS);
        const unsigned marks = mc->snd[g * 32u + b];
        if (marks && !((g ? r->lrm34 : r->lrm) >> b & 1u))     /* a macro: while it is above 0; a script */
            for (unsigned i = 0, l = marks; l; i++, l >>= 4)
                if (mark_opens(mc, l, e->amt[i]))
                    x |= 16u;
        if (x & 16u) {
            open |= 1u << s;
            x = 0;
        }
        q[s] = x;
        need |= x;
    }
    if (need) {
        if (need & 3u)
            need = (need & 0xcu) | 1u;
        c = pad_class(&wc->p[p], pad_store(p), f->sig[p], need);
        for (unsigned s = 0; s < 4; s++)
            if (q[s] & c)
                open |= 1u << s;
    }
    wc->needp = (uint16_t)((wc->needp & ~(1u << p)) | (need != 0) << p);
    wc->need[p] = (uint8_t)need;
    wc->cls[p] = (uint8_t)c;
    wl_pad(wl, &wc->p[p], p, need);
    wc->lfo[0] = (wc->lfo[0] & ~(3u << (p * 2u))) | (open & 3u) << (p * 2u);
    wc->lfo[1] = (wc->lfo[1] & ~(3u << (p * 2u))) | (open >> 2) << (p * 2u);
}

/* ---- the MOD sequences ----
   Sequence n (1..16) can be above 0: MOD (stepmod.h's mask), with a step whose value is not 0 in one of its four
   patterns (the app's sequence cell: its four pattern stores' event lists, as stepmod.c's editor reads them).
   Looked at every frame (seqs_same), by what each was when it was last worked out (seq_look):
   - not MOD: the mask. MOD:
   - the first step of one of its lists is above 0 (every sequence made on the unit: an empty step has no event): that
     event, through the list, wherever it is now;
   - no step at all: the four lists' counts;
   - neither (steps at 0, which only a hand-made project file holds): up to SEQ_NEAR such steps in all, every one of
     them (seq_up: whoever writes them). More: only when something says that steps moved (zb, seqs_far). */
#define APP_SEQS 0x1c00u           /* the app's sequence cells: row x 0x370 + col x 0xb0, pattern x 0x2c */
#define APP_IDS 0xe808u            /* the app's event id counter */
#define SEQ_NEAR 64u
#define ED_VIEW 0x45e40u           /* GUI + this: the piano view (stepmod.c PIANO, V_REF: the sequence it shows) */
#define ED_REF 0xb490u
struct evlist {                    /* a pattern store + 0x18 (stepmod.c struct list) */
    const uint16_t *h;             /* handles (never moved after the start: FUN_08063afc, as pool and its events) */
    uint32_t n, index, _r;
    const uint32_t *pool;          /* the events (0x18 bytes each, the value a u16 at + 0x10), how many are used, the
                                      first free one */
};
#define EV_VALUE(pool, h) (*(const uint16_t *)((pool) + 0x10u + ((h) & 0x3fffu) * 0x18u))
static inline const struct evlist *seq_list(unsigned k, unsigned l)   /* k: n - 1 */
{
    return (const struct evlist *)(APP + APP_SEQS + (k >> 2) * 0x370u + (k & 3u) * 0xb0u + l * 0x2cu + 0x18u);
}
/* the list's first step above 0: its place + 1; 0 none */
static inline __attribute__((always_inline)) unsigned list_up(const struct evlist *l)
{
    const uint16_t *h = l->h;
    unsigned n = l->n < 0x4000u ? l->n : 0x4000u, i = 0;
    if (!n || !h || !l->pool)
        return 0;
    uint32_t ev = l->pool[0];
    for (; n - i >= 4u; i += 4u)
        if (EV_VALUE(ev, h[i]) | EV_VALUE(ev, h[i + 1u]) | EV_VALUE(ev, h[i + 2u]) | EV_VALUE(ev, h[i + 3u]))
            break;
    for (; i < n; i++)
        if (EV_VALUE(ev, h[i]))
            return i + 1u;
    return 0;
}
static __attribute__((noinline, optimize("O2"))) unsigned seq_up(const uint8_t *j3, unsigned n)
{
    if (n - 1u >= STEPMOD_SEQS || !(((const struct stepmod *)(j3 + J3_STEPMOD))->mask >> (n - 1u) & 1u))
        return 0;
    for (unsigned l = 0; l < 4; l++)
        if (list_up(seq_list(n - 1u, l)))
            return 1;
    return 0;
}

/* the sequence the MOD editor writes in, the one its view shows (stepmod.c lane_of): its cell, row << 4 | col */
static inline uint32_t ed_shown(void)
{
    const uint8_t *gui = GUI_PTR;
    return gui ? *(const uint16_t *)(gui + ED_VIEW + ED_REF + 4u) & 0xffu : 0xffu;
}

/* sequence n worked out: its seqc bit, and how it is looked at from now on */
static __attribute__((noinline)) void seq_look(const uint8_t *j3, struct fxs_wc *wc, unsigned n)
{
    const struct evlist *l = seq_list(n - 1u, 0);
    uint32_t bit = 1u << (n - 1u), steps = 0;
    if (!(((const struct stepmod *)(j3 + J3_STEPMOD))->mask & bit))
        return;
    for (unsigned i = 0; i < 4; i++) {
        const struct evlist *x = seq_list(n - 1u, i);
        steps += x->n;
        if (!x->n || !x->h || !x->pool || (wc->nu && wc->pool != x->pool[0]) || !EV_VALUE(x->pool[0], x->h[0]))
            continue;
        wc->pool = x->pool[0];
        FXS_WAT(wc)[wc->nu++] = (const uint32_t *)x;
        wc->seqc |= (uint16_t)bit;
        return;
    }
    if (!steps) {
        FXS_WAT(wc)[15u - wc->ne++] = (const uint32_t *)l;
        return;
    }
    if (seq_up(j3, n))
        wc->seqc |= (uint16_t)bit;
    steps += wc->zn + 8u;                                /* (8: the look at its four lists) */
    if (steps <= SEQ_NEAR) {
        wc->zn = (uint8_t)steps;
        wc->zs |= (uint16_t)bit;
    } else {
        const uint32_t *pool = l->pool;
        const struct stepmod *m = (const struct stepmod *)(j3 + J3_STEPMOD);
        wc->zb |= (uint16_t)bit;
        wc->ver = m->ver;
        wc->ids = *(const uint32_t *)(APP + APP_IDS);
        wc->used = pool[1];
        wc->hole = pool[2];
        wc->shown = ed_shown();
    }
}

/* the sequences of zb as they were. What writes the steps of a MOD sequence:
   - the MOD editor (stepmod.c set_value, on the sequence its view shows): ver moves, and with a step added or taken out
     what is below. A value written in place moves ver alone (as picking another step does) and is above 0 (the editor's 0
     is no event). sync_id does not say whose it is: stepmod_frame runs before this in the frame (theme.c theme_compose:
     padcol_clut, then wt_poll), it has sent the edit to the engine and cleared it. So the pattern it wrote in last
     (sync_layer, which stays) of the sequence shown is looked at; all of them if another one was shown a frame ago;
   - everything else adds, removes or replaces events through stock's list functions (FUN_08063b38 / 08063c08 / 08063cc0
     and the copies made of them): a new event gets its id from the app's counter (FUN_08063c58: load, paste, copy, the
     backup UNDO keeps), one taken out or put in moves the pool's used count or its first free place.
   One of their lists a frame is looked at as well, in turn, whatever they say. */
static __attribute__((noinline, optimize("O2"))) int seqs_far(const uint8_t *j3, struct fxs_wc *wc)
{
    const struct stepmod *m = (const struct stepmod *)(j3 + J3_STEPMOD);
    const uint32_t *pool = seq_list((unsigned)__builtin_ctz(wc->zb), 0)->pool;
    if (wc->ids != *(const uint32_t *)(APP + APP_IDS) || wc->used != pool[1] || wc->hole != pool[2])
        return 0;
    uint32_t low = wc->zb & ~(uint32_t)wc->seqc, was = wc->shown, now = ed_shown();
    unsigned t = wc->turn++ & 63u, k = (now >> 4 & 3u) * 4u + (now & 3u);
    wc->shown = now;
    if (wc->ver != m->ver) {
        wc->ver = m->ver;
        if (now != was || ((low >> k & 1u) && list_up(seq_list(k, m->sync_layer & 3u))))
            return 0;
    }
    return !(low >> (t >> 2) & 1u) || !list_up(seq_list(t >> 2, t & 3u));
}

static inline __attribute__((always_inline)) int seqs_same(const uint8_t *j3, struct fxs_wc *wc)
{
    if (!wc->seqp)
        return 1;
    if ((((const struct stepmod *)(j3 + J3_STEPMOD))->mask ^ wc->modm) & wc->seqp)
        return 0;
    unsigned n = wc->nu;
    if (n) {
        const uint32_t *const *w = FXS_WAT(wc), *const *e = w + n;
        uint32_t ev = wc->pool;
        do {
            const struct evlist *l = (const struct evlist *)*w++;
            if ((uint32_t)EV_VALUE(ev, l->h[0]) * l->n == 0u)         /* (n <= 0x200: FUN_08063b38) */
                return 0;
        } while (w != e);
    }
    n = wc->ne;
    if (n) {
        const uint32_t *const *w = FXS_WAT(wc) + 16, *const *e = w - n;
        do {
            const uint32_t *l = *--w;
            if (l[1] | l[1 + 0x2c / 4] | l[1 + 0x58 / 4] | l[1 + 0x84 / 4])
                return 0;
        } while (w != e);
    }
    n = 0;
    for (uint32_t s = wc->zs; s; s &= s - 1u) {
        unsigned k = (unsigned)__builtin_ctz(s);
        const uint32_t *l = (const uint32_t *)seq_list(k, 0);
        n += l[1] + l[1 + 0x2c / 4] + l[1 + 0x58 / 4] + l[1 + 0x84 / 4];
        if (n > SEQ_NEAR || seq_up(j3, k + 1u) != (wc->seqc >> k & 1u))
            return 0;                                    /* (steps added meanwhile: too many to read each frame) */
    }
    return !wc->zb || seqs_far(j3, wc);
}

unsigned seqsrc_send_list(const uint8_t *fxs, uint16_t *l);   /* seqsrc.c: up to 32 */
/* the sends a SEQ opens. same: the sequences looked at so far are as they were (only new ones are looked at); pad: only
   that one's slots moved (onep, one[]) */
static __attribute__((noinline, optimize("O2"))) void seqs_open(const uint8_t *j3, const struct fxs *f, struct fxs_wc *wc, int same, int pad)
{
    const struct fxs_lr *r = fxs_lr_of(f);
    uint16_t l[32];
    unsigned k = 0;
    uint32_t seqp = 0;
    if (pad) {
        unsigned p = wc->onep, m = 0;
        for (unsigned i = 0; i < 12u; i++)
            if (wc->one[i]) {
                unsigned s = i / 3u;
                l[k++] = (uint16_t)(((s >> 1) * 32u + p * 2u + (s & 1u)) | (unsigned)wc->one[i] << 8);
                m |= 1u << (wc->one[i] - 1u);
            }
        wc->psq[p] = (uint16_t)m;
        for (unsigned i = 0; i < 16; i++)
            seqp |= wc->psq[i];
    } else {
        unsigned n = seqsrc_send_list((const uint8_t *)f, l);
        for (unsigned i = 0; i < 16; i++)
            *(volatile uint16_t *)&wc->psq[i] = 0;       /* (volatile: a plain loop would become a call of memset) */
        for (unsigned i = 0; i < n; i++) {               /* those that push up, on a send with no LIVE REC slot (a slot
                                                            with an LFO too is the LFO's, as lfo_gain's Amount) */
            unsigned b = l[i] & 63u, s = l[i] >> 6 & 3u, m = 1u << ((l[i] >> 8) - 1u);
            const struct fxs_send *e = &f->s[b];
            if (e->amt[s] <= 0 || (e->lfo >> (2u * s) & 3u) || ((b > 31u ? r->lrm34 : r->lrm) >> (b & 31u) & 1u))
                continue;
            l[k++] = l[i];
            wc->psq[(b & 31u) >> 1] |= (uint16_t)m;
            seqp |= m;
        }
    }
    uint32_t old = same ? wc->seqp : 0u;
    if (!same || (old & ~seqp)) {                        /* one moved, or is no longer asked: all of them again
                                                            (the others' bits stay: they are as they were) */
        wc->nu = wc->ne = wc->zn = 0;
        wc->zs = wc->zb = wc->seqc = 0;
        old = 0;
    }
    for (uint32_t s = seqp & ~old; s; s &= s - 1u)
        seq_look(j3, wc, (unsigned)__builtin_ctz(s) + 1u);
    wc->seqp = (uint16_t)seqp;
    wc->modm = (uint16_t)(((const struct stepmod *)(j3 + J3_STEPMOD))->mask & seqp);
    if (pad) {
        wc->seq[0] &= ~(3u << (wc->onep * 2u));
        wc->seq[1] &= ~(3u << (wc->onep * 2u));
    } else
        wc->seq[0] = wc->seq[1] = 0;
    for (unsigned i = 0; i < k; i++)
        if (wc->seqc >> ((l[i] >> 8) - 1u) & 1u)
            wc->seq[l[i] >> 5 & 1u] |= 1u << (l[i] & 31u);
}

/* the LIVE REC sends (mask m of lrm / lrm34; g34: FX 3 / FX 4's) whose take can play: their lane is this send's and
   holds a take, or a take is armed or recording (a send recorded at fader 0 then plays from its commit block on) */
static __attribute__((noinline)) uint32_t lr_open(const struct fxs *f, uint32_t m, unsigned g34)
{
    const struct lr_state *st = (const struct lr_state *)((const uint8_t *)f - J3_FXS + J3_LREC);
    const struct lr_pool *lp = st->pool;
    uint32_t o = 0;
    if (!lp || lp->magic != LR_POOL_MAGIC || st->load != LR_L_IDLE)
        return 0;
    for (; m; m &= m - 1u) {
        unsigned b = (unsigned)__builtin_ctz(m), ln = lr_lane_at(fxs_lr_of(f), g34 * 32u + b);
        const struct lr_lane *l = &lp->lane[ln & (LR_LANES - 1u)];
        if (ln < LR_LANES && l->bound == LR_BOUND && l->owner == LR_OWN_PAD(b >> 1) &&
            l->target == (g34 ? P_FX3 : P_FX1) + (b & 1u) && (l->take == LR_TAKE || st->phase != LR_P_IDLE))
            o |= 1u << b;
    }
    return o;
}

/* macro.c: macro k's `up` changed: the pads whose sends follow it are worked out again at the next frame; 1 = there is one */
int mac_opens(const uint8_t *j3, unsigned k)
{
    const struct mac *mc = MAC(j3);
    uint8_t *m = master_b2();
    unsigned pads = 0;
    for (unsigned b = 0; b < 64u; b++)
        for (unsigned l = mc->snd[b]; l; l >>= 4)
            if ((l & 7u) == k + 1u)
                pads |= 1u << (b >> 1 & 15u);
    if (m && pads)
        ((struct fxs_wc *)(m + WC_OFFSET))->dirty |= (uint16_t)pads;
    return pads != 0;
}

static inline __attribute__((always_inline)) uint64_t open_lfo(const uint8_t *j3);

/* FX 1 / FX 2's in the low word, FX 3 / FX 4's in the high word (r0 / r1). fx34.c's sends() (GUI, once a frame). 2.7:
   with them the LIVE REC sends whose take can play (lr_open: a fader at 0 plays the take's gain) */
__attribute__((optimize("O2"))) uint64_t fxs_open_mask(const uint8_t *j3)
{
    const struct fxs *f = (const struct fxs *)(j3 + J3_FXS);
    const struct fxs_lr *r = fxs_lr_of(f);
    uint64_t o = open_lfo(j3);
    if (r->lrm | r->lrm34)
        o |= (uint64_t)lr_open(f, r->lrm34, 1) << 32 | lr_open(f, r->lrm, 0);
    return o;
}

/* what moved since the kept answer, worked out again: the pads read_pad wrote and those with a place in the lists `bad`
   that moved, the sequences (!seq) or the sends that follow one */
static __attribute__((noinline, optimize("O2"))) void open_redo(const uint8_t *j3, struct fxs_wc *wc, struct fxs_wl *wl, unsigned bad, int seq)
{
    const struct fxs *f = (const struct fxs *)(j3 + J3_FXS);
    uint32_t d = wc->dirty;
    if (!wc->valid) {
        d = 0xffffu;
        seq = 0;
        for (unsigned j = 0; j < 5; j++)
            wl->in[j] = wl->row[j] = 0;
    } else
        d |= wl_pads(wl, bad);
    for (uint32_t s = d; s; s &= s - 1u)
        pad_open(f, wc, wl, (unsigned)__builtin_ctz(s));
    if (!seq || wc->sdirty)
        seqs_open(j3, f, wc, seq, seq && wc->sdirty == 1u);
    wc->o12 = wc->lfo[0] | wc->seq[0];
    wc->o34 = wc->lfo[1] | wc->seq[1];
    wc->dirty = 0;
    wc->sdirty = 0;
    wc->valid = 1;
}

/* the sends an LFO / SEQ slot can open (no LIVE REC slot on them) */
static inline __attribute__((always_inline)) uint64_t open_lfo(const uint8_t *j3)
{
    uint8_t *m = master_b2();
    if (!m)
        return 0;                                        /* (never: j3 is found through it) */
    struct fxs_wc *wc = (struct fxs_wc *)(m + WC_OFFSET);
    struct fxs_wl *wl = (struct fxs_wl *)(m + WL_OFFSET);
    if (wc->magic != WC_MAGIC) {                         /* first use (the block's bytes are what reset left) */
        for (unsigned p = 0; p < 16; p++) {
            wc->p[p].ents = wc->p[p].key = 0xffffffffu;  /* looked up at first use */
            wc->p[p].sig = 0;
            wc->p[p].dlo = -DEPTH_ALL;                   /* (a pad whose slots were never read: -1..1) */
            wc->p[p].dhi = DEPTH_ALL;
        }
        wc->valid = 0;
        wc->magic = WC_MAGIC;
    }
    unsigned bad = 0;
    int seq = 0;
    if (wc->valid) {
        bad = wl_moved(wl);
        seq = seqs_same(j3, wc);
    }
    if (bad || !seq || wc->dirty)
        open_redo(j3, wc, wl, bad, seq);
    return (uint64_t)wc->o34 << 32 | wc->o12;
}

/* ---- 2.7: where a send plays on its bar (ccvis.c's grey marker on the FX grid's send bars; GUI task, reads only) ----
   Send sb (s[] index: pad p's FX 1 / FX 2 at p x 2 + send, its FX 3 / FX 4 at 32 + p x 2 + send) of engine pad `pad`
   (its id at + 0x18; cls: a Clip / Slicer pad) at fader x: the position its mix plays it at now, in fader units,
   clamp(P + y, 0, 1000). P: the fader, or the LIVE REC take's gain as it plays (lr_send's, the lane's value) taken back
   to the fader that gives it (the highest x whose gain is not above it: stock's curve FUN_08060930 for FX 1 / FX 2, as
   the pad's send gain is set @0x0805affa; fx34.c's for FX 3 / FX 4). y: lfo_gain's sum, the same sources, operations
   and order (seqsrc_send_yg is seqsrc_send_y's code; LFO 2 / 3 read, not marked in use). 0 where the mix leaves the
   send out: a fader at 0 with a LIVE REC slot whose take does not play, or one fxs_open_mask's answer of this frame cannot open; a
   take's gain of 0. -> 1, out[0] the position, out[1] y (0 where none is summed); 0: no LFO / SEQ / LIVE REC slot on
   it (its bar is what it plays), or no state. lr[2]: the caller's memory of the last take gain taken back (its bits,
   its fader). */
float seqsrc_send_yg(const uint8_t *fxs, unsigned b, const int16_t *amt);   /* seqsrc.c */
float fx34_send_gain(int x);                                                /* fx34.c */
typedef float (*fader_fn)(float x);
#define fw_fader_gain ((fader_fn)FN(0x08060930))   /* a send fader's gain from x / 1000 (the pad's, @0x0805affa) */

static int fader_of(unsigned g34, float h)
{
    int lo = 0, hi = 1000;
    while (lo < hi) {
        int mid = (lo + hi + 1) >> 1;
        float gm = g34 ? fx34_send_gain(mid) : fw_fader_gain((float)mid / 1000.0f);
        if (gm <= h)
            lo = mid;
        else
            hi = mid - 1;
    }
    return lo;
}

int fxs_heard(unsigned sb, int x, const uint8_t *pad, int cls, int32_t *lr, float *out)
{
    uint8_t *m = master_b2();
    const struct fxs *f = fxs_of(m);
    if (!f || sb > 63u || !pad)
        return 0;
    const struct fxs_lr *r = fxs_lr_of(f);
    unsigned b = sb & 31u, g = sb >> 5, p = b >> 1;
    uint32_t lm = g ? f->lfo34 : f->lfo, sq = g ? r->sqr34 : r->sqr, rm = g ? r->lrm34 : r->lrm;
    if (!((lm | sq | rm) >> b & 1u))
        return 0;
    float at = (float)x;
    out[0] = out[1] = 0.0f;
    if (rm >> b & 1u) {                                  /* LIVE REC (fxs_mix / fxs_mod34; at fader 0 fxs_open12 /
                                                            fxs_mod34 while its take plays) */
        int plays = 0;
        const struct lr_state *st = (const struct lr_state *)((const uint8_t *)f - J3_FXS + J3_LREC);
        const struct lr_pool *lp = st->pool;
        unsigned ln = lr_lane_at(r, sb);
        if (lp && lp->magic == LR_POOL_MAGIC && st->load == LR_L_IDLE && ln < LR_LANES) {
            const struct lr_lane *l = &lp->lane[ln];
            if (l->bound == LR_BOUND && l->owner == LR_OWN_PAD(p) && l->target == (g ? P_FX3 : P_FX1) + (b & 1u) &&
                l->take == LR_TAKE && (l->ui & (LR_U_PLAYING | LR_U_TOUCHED)) == LR_U_PLAYING) {
                float h = l->value;
                union { float f; int32_t i; } u = {h};
                if (!(h > 0.0f))
                    return 1;                            /* not mixed */
                if (lr[0] != u.i || (uint32_t)lr[1] > 1000u) {
                    lr[0] = u.i;
                    lr[1] = fader_of(g, h);
                }
                at = (float)lr[1];
                plays = 1;
            }
        }
        if (x <= 0 && !plays)
            return 1;                                    /* closed at 0 with no take playing */
        if (!((lm | sq) >> b & 1u)) {
            out[0] = at;
            return 1;
        }
    } else if (x <= 0) {                                 /* fader 0: fxs_open12 / fxs_mod34 when the slots can open it */
        const struct fxs_wc *wc = (const struct fxs_wc *)(m + WC_OFFSET);
        unsigned same = wc->magic == WC_MAGIC && wc->valid && !wc->dirty;
        uint32_t o = same ? (g ? wc->o34 : wc->o12) : (uint32_t)(fxs_open_mask((const uint8_t *)f - J3_FXS) >> (32u * g));
        if (!(o >> b & 1u))
            return 1;
    }
    /* lfo_gain's y */
    const struct lfo_state *ls = (const struct lfo_state *)(m + LFO_OFFSET);
    const struct fxs_send *e = &f->s[sb];
    uint32_t id = *(const uint32_t *)(pad + 0x18);
    float y = e->lfo & SND_SEQ ? seqsrc_send_yg((const uint8_t *)f, sb, e->amt) : 0.0f;
    if (e->lfo & SND_MAC)
        y += mac_y(f, sb, e->amt);
    for (unsigned i = 0; i < 3; i++) {
        unsigned k = (unsigned)(e->lfo >> (2 * i)) & 3u;
        float v;
        if (!k)
            continue;
        if (k == 1)
            v = lfo1_of(pad, id, cls);
        else if (ls->magic == LFO_MAGIC)
            v = ls->l[p][k - 2].value;
        else
            continue;
        y += (float)e->amt[i] * v;
    }
    out[1] = y;
    at += y;
    out[0] = at < 0.0f ? 0.0f : at > 1000.0f ? 1000.0f : at;
    return 1;
}

static void cc_moves(struct fxs *f)
{
    uint32_t obj = *(const volatile uint32_t *)0x240445d0u;   /* the engine's MIDI state: CC tables per channel */
    if (obj < 0x20000000u)
        return;
    for (unsigned g = 0; g < 2; g++)
        for (uint32_t m = g ? f->cc34 : f->cc; m; m &= m - 1) {
            unsigned b = (unsigned)__builtin_ctz(m);
            struct fxs_send *d = &f->s[g * 32u + b];
            uint32_t tab = *(const uint32_t *)(obj + 0x2b4u + 4u * d->ch);
            if (tab < 0x20000000u)
                continue;
            float v = *(const float *)(tab + 8u * d->cc + 4u);  /* cc x 128 / 16383 */
            int cc = (int)(v * 127.99219f + 0.5f);
            cc = cc < 0 ? 0 : cc > 127 ? 127 : cc;
            unsigned was = d->last;
            d->last = (uint8_t)(0x80 | cc);
            if (!was || (was & 0x7fu) == (unsigned)cc)
                continue;
            unsigned p = b >> 1;
            int x = (cc * 1000 + 63) / 127;
            if (g)
                fx34_send_set(p, b & 1u, x);                   /* FX 3 / FX 4: row 3 / 4's send of pad p */
            else {
                struct ref r = {REF_TAG, (uint16_t)((p >> 2) << 4 | (p & 3u)), 0};
                fw_set_param(APP, &r, P_FX1 + (b & 1u), x, 0);
            }
        }
}

/* theme.c's frame hook (wavetable_b2.c wt_poll_b2), before every frame is composed */
void fxs_frame(void)
{
    uint8_t *gui = GUI_PTR;
    if (!gui)
        return;
    uint8_t *v = gui + GRID;
    if (*(const uint32_t *)v == GRID_VT)
        grid_install(gui, v);
    uint8_t *m = master_b2();
    struct fxs *f = fxs_of(m);
    if (!f)
        return;
    uint8_t *mv = gui + MODV;
    int mod = APP[APP_SCREEN] == SCR_MOD && *(uint8_t **)(gui + GUI_VIEW) == mv;
    if (f->pend) {
        if (mod) {
            struct ref r = {REF_TAG, f->pend_pad, 0};
            fw_mod_ref(mv, &r);
            *(uint16_t *)(mv + M_TARGET) = f->pend_dest;
            struct msg m;
            msg_set(&m, 0x66, f->pend_pad, 0);
            sqp_src_count(mv);                         /* seqpage.c: list 0x53's count before stock builds the rows */
            fw_mod_msg(mv, &m);
            f->pend = 0;
        } else
            f->pend--;
    }
    unsigned p = f->scan++ & 15u;
    if (mod) {
        unsigned c = *(const uint16_t *)(mv + 0x9e4c);
        if (c < 0x40)
            p = (c >> 4) * 4u + (c & 3u);                   /* the MOD page's pad: an edit there counts at once */
    }
    read_pad(f, p, (struct lfo_state *)(m + LFO_OFFSET));
    if (f->cc | f->cc34)
        cc_moves(f);
}
