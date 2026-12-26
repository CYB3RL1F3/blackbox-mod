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
 *     10^(2(x/1000 - 1)) times 10^(a x lfo / 500), at most 1; at or below x = 0 the send is not mixed. Stock calls it
 *     only for a send that is not 0, so a fader at 0 stays closed. LFO 2 / 3 are lfo.c's per-pad values (marked in use
 *     here, so lfo.c works them out); LFO 1 is stock's: per note on Sample / Multi pads (the pad's newest note's),
 *     the pad's own on Clip / Slicer pads (lfo1_of). The slots add up.
 *   CC (channel, number, by stock's Learn): the CC MOVES THE FADER, through stock's set path (FUN_0809fa50, app
 *     message 0x6e {pad, 0xd9 / 0xda, round(cc x 1000 / 127)}): the bar, the Mixer and the pages follow, a send at 0
 *     opens, the value is the pad's setting, saved as a fader move is. GUI side: the frame hook compares stock's CC table (*0x240445d0 + 0x2b4: per channel
 *     CC 0..119, value cc x 128 / 16383) with the value it last saw, for the CC-driven sends only. No audio-side code.
 *   SEQ (V2.3, seqsrc.c), Amount a: as an LFO, with the sequence's value (0..1, its glide at least 10 ms here) in
 *     the same law; a state per slot, which read_pad asks seqsrc.c for.
 *   Other sources on a send do nothing (as in stock).
 * FX 3 / FX 4 (fx34.c's page 2 of the grid): the same "..." open the MOD page on the picked pad's FX 3 / FX 4 send,
 *   targets 0x14e fx3send / 0x14f fx4send (registered by fx34.c: "FX3 Send:" / "FX4 Send:"; stock saves and loads
 *   their slots by those names). The send itself is pad q's id in FX cell row 3 / 4 (fx34.c), so: LFO slots in
 *   fx34.c's own send mix (fxs_mod34, the same law, only for a send that is up and has one); a CC moves the fader
 *   through stock's set path on that row (fx34_send_set), the grid's marker and bar with it.
 * The slots are read GUI side into the J3 block (struct fxs): one pad a frame, and the MOD page's pad every frame
 * while it is open, so an edit there takes effect at once; a pad whose slots hash as last time costs only the hash. The audio side reads only that summary. An LFO 2 / 3 a
 * send no longer uses stops being worked out (lfo_release), as lfo.c does for any other target.
 */
#include <stdint.h>
#include "j3.h"
#include "lfo.h"
#include "stepmod.h"
#include "liverec.h"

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
int seqsrc_send(unsigned b, unsigned i, unsigned code);                   /* seqsrc.c */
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
    uint8_t lfo;                   /* slot i's LFO 1..3 in bits 2i..2i+1, 0 = none */
    uint8_t ch, cc;                /* the CC slot: channel 0..15 and number 0..119; ch 0xff = none */
    uint8_t last;                  /* the CC value last seen | 0x80, 0 = not seen yet */
};
struct fxs {
    uint32_t lfo;                  /* bit pad x 2 + send: an LFO slot on it */
    uint32_t cc;                   /* bit pad x 2 + send: a CC slot on it */
    uint8_t scan, pend;            /* the next pad to read; frames left for a MOD page request */
    uint16_t pend_pad, pend_dest;
    uint16_t lr_gate;              /* liverec_eng.c's (2.6): its tick runs while not 0 (one load from the J3 block) */
    uint32_t lfo34, cc34;          /* the same for FX 3 / FX 4: bit pad x 2 + send, its summary s[32 + bit] */
    uint32_t sig[16];              /* each pad's slots as last read (a hash; 0 = not read yet) */
    uint32_t seq, seq34;           /* bit pad x 2 + send: a SEQ or an LREC slot on it (the SEQ states: seqsrc.c, by s[]
                                      index; the send mixes' one mask test, fx34.c's too) */
    struct fxs_send s[64];
};
/* LIVE REC on the sends (2.6, liverec_eng.c lr_send): struct fxs is full, so this goes in J3_LREC's bytes after
   struct lr_state (liverec.h; nothing else uses them) */
struct fxs_lr {
    uint32_t lrm, lrm34;           /* bit pad x 2 + send: an LREC slot on it, its lane in lr[] */
    uint32_t sqr, sqr34;           /* bit pad x 2 + send: a SEQ slot on it (seq / seq34 without the LREC sends) */
    uint8_t lr[32];                /* s[] index i: the LREC slot's lane in nibble i & 1 of lr[i / 2] */
};
_Static_assert(sizeof(struct lr_state) % 4u == 0 && sizeof(struct lr_state) + sizeof(struct fxs_lr) <= J3_LREC_BYTES,
               "the sends' LIVE REC lanes fit J3_LREC after struct lr_state");
static inline struct fxs_lr *fxs_lr_of(const struct fxs *f)
{
    return (struct fxs_lr *)((uint8_t *)f - J3_FXS + J3_LREC + sizeof(struct lr_state));
}
static inline unsigned lr_lane_at(const struct fxs_lr *r, unsigned sb)
{
    return (unsigned)(r->lr[sb >> 1] >> ((sb & 1u) * 4u)) & 0xfu;
}
_Static_assert(sizeof(struct fxs) <= J3_FXS_BYTES, "j3.h gives the FX sends J3_FXS_BYTES");
_Static_assert(__builtin_offsetof(struct fxs, lr_gate) == 14, "liverec_eng.c LR_GATE reads it there");
_Static_assert(__builtin_offsetof(struct fxs, lfo34) == J3_FXS_LFO34 && __builtin_offsetof(struct fxs, seq34) == J3_FXS_SEQ34,
               "fx34.c reads the two masks there");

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
static float lfo1_of(const uint8_t *pad, uint32_t id, int class_b)
{
    if (class_b)
        return *(const float *)(pad + 0x38c);
    const uint8_t *v = *(const uint8_t *const *)(pad + 0x2c), *pool = *(const uint8_t *const *)(pad + 0x24);
    return v >= pool && v < pool + 32 * 0x540 && v[0x2c] && *(const uint32_t *)(v + 4) == id ? *(const float *)(v + 0x524)
                                                                                              : 0.0f;
}

/* send e's LFO slots on pad p (id): the gain x 10^(sum of Amount x LFO / 500), at most 1; 0 at or below x = 0 (the
   send closed) */
static float lfo_gain(uint8_t *m, const struct fxs *f, unsigned sb, const uint8_t *pad, uint32_t id, unsigned p,
                      int class_b, float gain)
{
    struct lfo_state *ls = (struct lfo_state *)(m + LFO_OFFSET);
    const struct fxs_send *e = &f->s[sb];
    unsigned b = sb & 31u;
    float y = ((sb > 31u ? f->seq34 : f->seq) >> b & 1u)   /* an LREC send there too: no SEQ state, 0 */ ? seqsrc_send_y((const uint8_t *)f, sb, e->amt) : 0.0f;
    for (unsigned i = 0; i < 3; i++) {
        unsigned k = (unsigned)(e->lfo >> (2 * i)) & 3u;
        float v;
        if (!k)
            continue;
        if (k == 1)
            v = lfo1_of(pad, id, class_b);
        else if (ls->magic == LFO_MAGIC) {
            ls->active |= 1u << (p * 2u + k - 2u);   /* lfo.c works it out from the next block on */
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
    if (r->lrm34 >> b & 1u) {                            /* LIVE REC: the recorded gain (0: not mixed) */
        g = lr_send((const uint8_t *)f - J3_FXS, lr_lane_at(r, 32u + b), 32u + b, g);
        if (!(g > 0.0f) || !((f->lfo34 | r->sqr34) >> b & 1u))
            return g;
    }
    return lfo_gain(m, f, 32u + b, pad, *(const uint32_t *)(pad + 0x18), b >> 1, class_b, g);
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

int fxs_grid_notify(uint8_t *v, const struct msg *n)
{
    if (n->id == 2 && (uint32_t)(n->a - ID_DOTS) < 2u) {
        struct fxs *f = fxs_of(master_b2());
        if (!v[G_PICKED] || !f)
            return 0;
        uint16_t pad = *(const uint16_t *)(v + G_PICK);
        uint16_t dest = (uint16_t)((fx34_page2() ? P_FX3 : P_FX1) + (n->a - ID_DOTS));
        f->pend_pad = pad;
        f->pend_dest = dest;
        f->pend = 8;
        struct msg m;
        msg_set(&m, MSG_MOD, pad, dest);
        fw_post(v, &m);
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

static void read_pad(struct fxs *f, unsigned p, struct lfo_state *ls)
{
    const uint8_t *cell = APP + APP_PADS + (p >> 2) * 0xf0u + (p & 3u) * 0x30u;
    const struct mslot *e = *(const struct mslot *const *)(cell + CELL_MODS);
    unsigned n = e ? *(const uint16_t *)(cell + CELL_MODS + 4) : 0u;
    struct { int16_t amt[3]; uint8_t lfo, ch, cc, lr; uint16_t seq[3]; } t[4];  /* FX 1, FX 2, FX 3, FX 4 */
    if (n > 32)
        n = 0;
    uint32_t sig = n + 1u;                                 /* unchanged slots: nothing to do (the usual frame) */
    for (unsigned i = 0; i < n; i++)
        sig = (sig ^ (uint32_t)e[i].amount ^ ((uint32_t)e[i].src << 16 | e[i].dest) ^ (uint32_t)e[i].slot << 8) * 0x01000193u;
    if (sig == f->sig[p])
        return;
    f->sig[p] = sig;
    for (unsigned s = 0; s < 4; s++) {               /* field by field: no memset in bank 2 */
        t[s].amt[0] = t[s].amt[1] = t[s].amt[2] = 0;
        t[s].lfo = t[s].cc = 0;
        t[s].ch = 0xff;
        t[s].seq[0] = t[s].seq[1] = t[s].seq[2] = 0;
        t[s].lr = 0xff;
    }
    for (unsigned i = 0; i < n; i++) {
        unsigned d = e[i].dest, s = d - P_FX1, src = e[i].src, slot = (unsigned)e[i].slot;
        if (s > 1)
            s = d - P_FX3 < 2u ? d - P_FX3 + 2u : 4u;
        if (s > 3)
            continue;
        if (((src >= 4 && src <= 6) || STEPMOD_IS_SRC(src)) && slot < 3) {
            int32_t a = e[i].amount;
            if (src <= 6)
                t[s].lfo |= (uint8_t)((src - 3u) << (2 * slot));
            else
                t[s].seq[slot] = (uint16_t)src;
            t[s].amt[slot] = (int16_t)(a < -1000 ? -1000 : a > 1000 ? 1000 : a);
        } else if (LR_IS_SRC(src) && slot < 3) {
            if (t[s].lr == 0xff && LR_LANE(src) < LR_LANES)
                t[s].lr = (uint8_t)LR_LANE(src);           /* the first LREC slot on a send plays */
        } else if ((src & 0x8000u) && t[s].ch == 0xff && (src & 0x7fu) < 120) {
            t[s].ch = (uint8_t)((src >> 7) & 0xfu);
            t[s].cc = (uint8_t)(src & 0x7fu);
        }
    }
    struct fxs_lr *r = fxs_lr_of(f);
    unsigned was = 0, now = 0;                             /* LFO 2 / 3 the pad's sends no longer use */
    for (unsigned s = 0; s < 4; s++) {
        was |= lfo23(f->s[(s >> 1) * 32u + p * 2u + (s & 1u)].lfo);
        now |= lfo23(t[s].lfo);
    }
    for (unsigned s = 0; s < 4; s++) {
        unsigned b = p * 2u + (s & 1u);
        struct fxs_send *d = &f->s[(s >> 1) * 32u + b];
        uint32_t bit = 1u << b, *lm = s > 1 ? &f->lfo34 : &f->lfo, *cm = s > 1 ? &f->cc34 : &f->cc;
        uint32_t *sm = s > 1 ? &r->sqr34 : &r->sqr, *rm = s > 1 ? &r->lrm34 : &r->lrm, *vm = s > 1 ? &f->seq34 : &f->seq;
        unsigned sb = (s >> 1) * 32u + b, sh = (sb & 1u) * 4u;
        if (!t[s].lfo)
            *lm &= ~bit;                                   /* off for the audio side first */
        if (!(t[s].seq[0] | t[s].seq[1] | t[s].seq[2]))
            *sm &= ~bit;
        if (t[s].lr == 0xff || t[s].lr != lr_lane_at(r, sb))
            *rm &= ~bit;
        *vm = *sm | *rm;
        d->amt[0] = t[s].amt[0];
        d->amt[1] = t[s].amt[1];
        d->amt[2] = t[s].amt[2];
        d->lfo = t[s].lfo;
        unsigned sq = 0;
        for (unsigned i = 0; i < 3; i++)                   /* SEQ: a state per slot (seqsrc.c), before the flag */
            sq |= (unsigned)seqsrc_send((s >> 1) * 32u + b, i, t[s].seq[i]);
        if (sq)
            *sm |= bit;
        if (t[s].lr != 0xff) {
            r->lr[sb >> 1] = (uint8_t)((r->lr[sb >> 1] & ~(0xfu << sh)) | (unsigned)t[s].lr << sh);   /* the lane first */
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
