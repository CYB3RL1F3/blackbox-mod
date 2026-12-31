/*
 * Master EQ: up to 60 points (flash bank 2). Original 1010music Blackbox, firmware 3.1.9. Spec 2026-12-22, feature 4.
 *
 * Stock's EQ screen (screen 0x36; view GUI + 0x8de50, vtable 0x080f06bc; its graph at view + 0x34, vtable 0x080f065c)
 * edits four points, the EQ record's parameters 0x118..0x12b (5 a point: gain, frequency, Q, on, type), 0x12d (bypass)
 * and 0x12e (the selected point). Its audio stage is one object (engine bus + 0x28d8c, vtable 0x080cfc40) whose
 * process (FUN_08047600) runs four stereo biquads on Out 1 right after the mix, before the compressor. This adds
 * points 5..60 (eqx.h: the block in DTCM), all of them only with bank 2 live:
 *
 *  - AUDIO: the stage's object gets a copy of its vtable with process = eqx_stage: stock's process with the chain held
 *    back (as comp.c does), then the extra points as a chain of stereo biquads (stock's form, transposed direct form
 *    II) on the same buffer, then the rest of the chain. Same skips as stock: bypass (+0x2a), a silent bus. Each point
 *    glides to new coefficients over a few blocks the way stock's four do (one pole a block, snapped at 1e-4), and one
 *    whose filter is flat (None, or a Param / shelf at 0 dB) costs nothing once it has glided there; one that has
 *    arrived runs its filter only (no glide maths) until the next publish. No allocation, no lock, no division: the
 *    audio task reads the published set and its own state only.
 *  - COEFFICIENTS: computed in the GUI task (edits) or the disk task (load), never in the audio task, by stock's own
 *    designer (FUN_08060be4, the one stock's EQ graph draws with), into the set the audio task is not reading; then
 *    the index flips (eqx.h struct eqx_set). The two writers are kept apart with the scheduler suspended (no lock in
 *    the audio task; the audio task waits at most the time of one publish, ~60 us for all 56 points).
 *  - SCREEN: the view and its graph get vtable copies (installed from rta_frame, the EQ graph's overlay pass):
 *    "-", the count of points in use ("12/60") and "+" in the top strip ("+" greyed at 60, "-" at 2: never fewer;
 *    "-" on one of stock's four sets it to None and it stops counting, "+" brings such a point back before an
 *    extra one); tapping within 12 px of a point selects the nearest; tapping elsewhere or dragging moves the
 *    selected point (stock's mapping); INFO steps through all points in frequency order; the four knobs edit the
 *    selected extra point (they keep stock's own parameters' labels and ranges, and their messages stop here).
 *    Unselected extra points are drawn small, the selected one last in the highlight colour. The curve is stock's
 *    sum of its four points plus the extra points' sum, kept up to date by recomputing only the edited point (the
 *    exact response of the coefficients that play, in double; the whole sum again once a touch ends, after a load
 *    and when the screen is opened).
 *  - FILE: <eqpoint freq gain q type/> elements (and <eqgone mask/>: stock's points "-" removed) inside the EQ record's
 *    <cell> (savexml.c, FX row 2); read back by the loader's hook on that cell (eqx_thunk.S eqx_cell). Stock's
 *    reader skips elements it does not ask for.
 */
#include <stdint.h>
#include "eqx/eqx.h"
#include "chop/slicedir.h"
#include "clips/clipspd.h"
#include "padfx/padfx.h"
#include "midi/pgm.h"
#include "macro/macro.h"

#pragma GCC optimize("Os", "no-tree-loop-distribute-patterns")

#define FN(addr) ((addr) | 1u)
#define E ((struct eqx *)EQX_BASE)

typedef int (*proc_fn)(int *obj, void *bufs);
typedef void *(*buf_of_fn)(void *bufs, unsigned idx);
typedef int (*buf_int_fn)(void *buf);
typedef int (*buf_chans_fn)(void *buf, float **l, float **r);
typedef unsigned (*index_fn)(int *obj);
typedef float (*map_fn)(float v);
typedef void (*design_fn)(float fs, float f, float q, float db, int type, float *out);
typedef void (*vfn)(void);
typedef void (*draw_fn)(uint8_t *w, const uint8_t *dc);
typedef int (*msg_fn)(uint8_t *w, const void *msg);
typedef void (*touch_fn)(uint8_t *w, const int32_t *pt);
typedef void (*rect_fn)(const int32_t *rect, int colour, uint32_t canvas);
typedef void (*text_fn)(const char *text, const int32_t *rect, int colour, uint32_t canvas);
typedef int (*fmt_fn)(char *buf, unsigned size, const char *fmt, ...);
typedef void (*curve_fn)(void *curve);
typedef void (*curve_add_fn)(void *sum, void *curve);
typedef void (*knob_bind_fn)(int param, int value, uint8_t *knob);
typedef void (*sel_fn)(uint8_t *graph, int sel);
typedef void (*refresh_fn)(uint8_t *view, uint16_t *rec);
typedef int (*get_fn)(void *app, const void *key, int param, int32_t *out);
typedef void (*void_fn)(void);
typedef void (*open_el_fn)(void *prn, const char *name, int compact);
typedef void (*close_el_fn)(void *prn, int compact);
typedef void (*print_fn)(void *prn, const char *fmt, ...);
typedef void *(*child_fn)(void *node, const char *name);
typedef void *(*attr_fn)(void *el, const char *name);
typedef int (*qint_fn)(void *attr, int32_t *out);
typedef void (*stamp_fn)(void *wdg);

/* audio */
#define fw_eq_process  ((proc_fn)FN(0x08047600))       /* stock's four points (vtable 0x080cfc40 [3]) */
#define fw_buf_of      ((buf_of_fn)FN(0x0805f37c))
#define fw_buf_silent  ((buf_int_fn)FN(0x0804d8f4))
#define fw_buf_frames  ((buf_int_fn)FN(0x0804d8e8))
#define fw_buf_chans   ((buf_chans_fn)FN(0x0804d944))
#define DEFAULT_INDEX_FN 0x08046a15u                    /* stock "output index" method: reads obj +0x1e */
#define EQ_VT          0x080cfc40u                      /* the EQ stage's class (only FUN_08046a74's EQ uses it) */
#define BUS_PTR        (*(uint8_t *volatile *)(0x2400a9c0u + 0x9a74u))   /* the engine's bus object */
#define BUS_EQ         0x28d8c                          /* bus + this: the EQ stage (FUN_08052xxx engine init) */
#define EQ_BYPASS      0x2a                             /* stage + this: parameter 0x12d (FUN_08047600 @0x080476f4) */
#define GLIDE          0.0533333f                       /* stock's per-block glide (0x3d5a740d @stage + 0x168) */
#define SNAP           1e-4f                            /* stock snaps a coefficient within this (0x08047858) */
#define RUN_SETTLED    2                                /* run[k]: on, its coefficients exactly the set's (eqx_run) */
/* coefficients */
#define fw_freq        ((map_fn)FN(0x08060640))         /* 0..1 -> 20 Hz .. 20.48 kHz (stock's table) */
#define fw_q           ((map_fn)FN(0x080606c0))         /* 0..1 -> Q 0.1 .. 18.1 */
#define fw_design      ((design_fn)FN(0x08060be4))      /* (fs, Hz, Q, dB, type 1..7, out[5]) */
#define fw_suspend     ((void_fn)FN(0x08088d10))        /* vTaskSuspendAll */
#define fw_resume      ((void_fn)FN(0x08088e7c))        /* xTaskResumeAll */
/* screen */
#define VIEW_VT        0x080f06bcu
#define GRAPH_VT       0x080f065cu
#define GRAPH_DRAW_WORD (*(draw_fn const *)0x080f0660u) /* the graph's draw as patched (rta.c rta_graph_draw) */
#define fw_children    ((draw_fn)FN(0x080aeaf8))
#define fw_refresh     ((refresh_fn)FN(0x080aa6a4))     /* the view from the EQ record: points, knobs, selection */
#define fw_view_msg    ((msg_fn)FN(0x080aa9b0))         /* view vtable [13] */
#define fw_view_child  ((msg_fn)FN(0x080aa24c))         /* view vtable [12]: a knob's value -> app msg 0x6e */
#define fw_move        ((touch_fn)FN(0x080a9b9c))       /* graph vtable [5] */
#define fw_send        ((msg_fn)FN(0x080aed14))         /* a widget's message up its parents */
#define fw_knob_bind   ((knob_bind_fn)FN(0x080b1084))   /* (param, value, knob) */
#define fw_graph_sel   ((sel_fn)FN(0x080aa03c))         /* the graph's selected point (its node rings) */
#define fw_get         ((get_fn)FN(0x08099504))         /* (app, record key, param, &value) */
#define fw_curve_zero  ((curve_fn)FN(0x080ab050))
#define fw_curve_add   ((curve_add_fn)FN(0x080ab0f8))   /* sum += curve, if same columns and not None */
#define fw_circle      ((rect_fn)FN(0x0808ec56))        /* stock's point (a ring in the rect) */
#define fw_fill        ((rect_fn)FN(0x0808ea22))
#define fw_text        ((text_fn)FN(0x0808f23c))
#define fw_fmt         ((fmt_fn)FN(0x080c89f4))
#define APP            ((void *)0x24020088u)
#define MSG_KEY        0x080cfba4u                      /* the EQ record's key in app msg 0x6e (FUN_080a9b9c) */
#define P_GAIN 0x118
#define P_FREQ 0x119
#define P_Q    0x11a
#define P_TYPE 0x11c
#define P_SEL  0x12e
#define P_STRIDE 5
/* view / graph layout (constructors FUN_080aa290 / FUN_080a9dc8) */
#define V_GRAPH   0x34
#define V_SEL     0x1bc0     /* int: 0x12e as last read */
#define V_DIRTY   0x1bc4     /* u8: re-read the record at the next draw */
#define V_KEY     0x1bc8     /* the record key {0x080eaf38, u16 record} */
#define V_REC     0x1bcc
#define V_KNOB_GAIN 0x1bd0   /* top left */
#define V_KNOB_Q    0x1eb0   /* bottom left */
#define V_KNOB_FREQ 0x2190   /* top right */
#define V_KNOB_TYPE 0x2470   /* bottom right */
#define G_RECT    4          /* x, y, w, h (y up) */
#define G_CURVE0  0x3c       /* stock's four curve objects, EQX_CURVE apart */
#define G_SUM     0x14ac     /* their sum (a curve object: values at + 0x14, columns at + 0x514) */
#define G_DIRTY   0x19cc
#define G_NODE0   0x19d0     /* stock's four point widgets, 0x34 apart: rect at + 4 */
#define G_TOUCHES 0x1b40
#define CURVE_VALS 0x14
#define CURVE_COLS 0x514
#define COL_POINT  0x0f      /* stock's point rings: 0x0f, the selected one 0x18 */
#define COL_SEL    0x18
#define COL_TEXT   15
#define COL_BUTTON 9
#define COL_OFF    2
#define PICK       12        /* px: a tap this close to a point selects it */
#define TOUCH_NONE   0
#define TOUCH_BUTTON 1
#define TOUCH_PICKED 2
#define TOUCH_MOVE   3
/* file */
#define fw_open_el     ((open_el_fn)FN(0x0804b810))
#define fw_close_el    ((close_el_fn)FN(0x0804b30c))
#define fw_print       ((print_fn)FN(0x0804b1c4))
#define fw_child       ((child_fn)FN(0x08049ea4))       /* FirstChildElement(name) */
#define fw_next        ((child_fn)FN(0x08049f10))       /* NextSiblingElement(name) */
#define fw_attr        ((attr_fn)FN(0x0804a4c4))        /* FindAttribute(name) */
#define fw_qint        ((qint_fn)FN(0x0804a03c))        /* QueryIntValue */
#define fw_modsources  ((proc_fn)FN(0x08095afc))        /* the cell's <modsource> reader (bl @0x08096f76) */
#define fw_wdg_stamp   ((stamp_fn)FN(0x080469c4))
#define WDG_STAMPS     ((void *)0x2400a584u)
#define FMT_ATTR       ((const char *)0x080cb0bcu)      /* " %s=\"" */
#define FMT_QUOTE      ((const char *)0x080cb0c0u)      /* "\"" */
#define FMT_D          ((const char *)0x080cf828u)      /* "%d" */
#define STORE_TYPE     8
#define TYPE_EQ        0x36

static const char S_GONE[] = "eqgone", S_MASK[] = "mask";
static const char S_POINT[] = "eqpoint", S_FREQ[] = "freq", S_GAIN[] = "gain", S_Q[] = "q", S_TYPE[] = "type";

static inline void barrier(void) { __asm__ volatile("dmb" ::: "memory"); }

/* ---------------------------------------------------------------- the block */

/* the block, started clean if bank 1 cleared its magic. No lock: zeroing is idempotent, the magic goes last, and the
   audio task skips the block until it reads the magic (and then finds no point on) */
static struct eqx *eqx_get(void)
{
    struct eqx *e = E;
    if (e->magic != EQX_MAGIC) {
        volatile uint32_t *w = (volatile uint32_t *)e;
        for (unsigned i = 0; i < sizeof(struct eqx) / 4; i++)
            w[i] = 0;
        e->sel = -1;
        e->gui_all = 1;
        barrier();
        e->magic = EQX_MAGIC;
    }
    return e;
}

static int flat(const struct eqx_pt *p)
{
    return !p->used || p->type == 0 || p->type > 5 || (p->gain == 0 && p->type >= 2 && p->type <= 4);
}

/* stock's designer with the arguments its EQ graph passes it (FUN_080ab080: value / 1000.0f): 5 floats into c */
static void design(const struct eqx_pt *p, float *c)
{
    fw_design(48000.0f, fw_freq((float)p->freq / 1000.0f), fw_q((float)p->q / 1000.0f), (float)p->gain / 1000.0f,
              p->type, c);
}

/* the set the audio task is not reading gets every slot (slot < 0) or one slot new, the rest copied; then it is the
   one read. Called with the scheduler running (GUI / disk task). */
static void install_stage(void);
void eqx_publish(int slot);
static void publish(struct eqx *e, int slot)
{
    fw_suspend();
    unsigned live = e->pub & 1u;
    struct eqx_set *src = &e->set[live], *dst = &e->set[live ^ 1u];
    for (int k = 0; k < EQX_SLOTS; k++) {
        if (slot >= 0 && k != slot) {
            for (int i = 0; i < 5; i++)
                dst->c[k][i] = src->c[k][i];
            dst->on[k] = src->on[k];
            dst->gen[k] = src->gen[k];
            continue;
        }
        const struct eqx_pt *p = &e->pt[k];
        dst->gen[k] = p->gen;
        dst->on[k] = !flat(p);
        if (dst->on[k]) {
            float c[8];
            design(p, c);
            for (int i = 0; i < 5; i++)
                dst->c[k][i] = c[i];
        }
    }
    int n_on = 0;
    for (int k = 0; k < EQX_SLOTS; k++)
        n_on += dst->on[k];
    dst->n_on = (uint8_t)n_on;
    dst->stamp = src->stamp + 1;
    barrier();
    e->pub = live ^ 1u;
    fw_resume();
    install_stage();
}

/* the whole table again (also what test_eqx.py calls to set a table up) */
void eqx_publish(int slot)
{
    publish(eqx_get(), slot);
}

/* ---------------------------------------------------------------- audio */

static int eqx_stage(int *obj, void *bufs);

/* stock's 24 entries, process ours */
static const vfn stage_vt[26] = {
    (vfn)0x08046c51, (vfn)0x08046a21, (vfn)0x08046a45, (vfn)eqx_stage,  (vfn)0x080469e1, (vfn)0x080469e5,
    (vfn)0x0805f22d, (vfn)0x0805f235, (vfn)0x0805f285, (vfn)0x080469e9, (vfn)0x080469f5, (vfn)0x0805f245,
    (vfn)0x080469f9, (vfn)0x0805f271, (vfn)0x0805f25d, (vfn)0x080469fd, (vfn)0x08046a01, (vfn)0x08046a05,
    (vfn)0x08046a09, (vfn)0x08046a0d, (vfn)0x08046a11, (vfn)0x08046a15, (vfn)0x08046a19, (vfn)0x08046a1d, 0, 0};

/* the EQ stage's object: its vtable becomes stage_vt (a word store; the audio task reads it once a call) */
static void install_stage(void)
{
    uint8_t *bus = BUS_PTR;
    uint32_t a = (uint32_t)bus;
    if (a < 0x24000000u || a >= 0x24080000u - BUS_EQ - 4)
        return;
    uint32_t *eq = *(uint32_t **)(bus + BUS_EQ);
    if ((uint32_t)eq >= 0xc0000000u && (uint32_t)eq < 0xc4000000u && *eq == EQ_VT)
        *eq = (uint32_t)stage_vt;
}

/* three stereo samples a turn, both channels interleaved: the state registers rotate (s1 -> y, s2 -> s1, free -> s2)
   and are back where they started after three, so there is no move: 14 instructions a stereo sample + the loop's 2
   every three (gcc's loop: 23, with six register moves). Fused multiply-adds, as stock's loop. s0-s12 only (no save). */
#define BQ_STEP(P, Q, R, P2, Q2, R2)                                                                                   \
    "vldr s11, [%[l]]\n\t"                                                                                          \
    "vldr s12, [%[r]]\n\t"                                                                                          \
    "vfma.f32 " #P ", s0, s11\n\t"                                                                                  \
    "vfma.f32 " #P2 ", s0, s12\n\t"                                                                                 \
    "vfma.f32 " #Q ", s1, s11\n\t"                                                                                  \
    "vfma.f32 " #Q2 ", s1, s12\n\t"                                                                                 \
    "vfms.f32 " #Q ", s3, " #P "\n\t"                                                                               \
    "vfms.f32 " #Q2 ", s3, " #P2 "\n\t"                                                                             \
    "vmul.f32 " #R ", s2, s11\n\t"                                                                                  \
    "vmul.f32 " #R2 ", s2, s12\n\t"                                                                                 \
    "vfms.f32 " #R ", s4, " #P "\n\t"                                                                               \
    "vfms.f32 " #R2 ", s4, " #P2 "\n\t"                                                                             \
    "vstmia %[l]!, {" #P "}\n\t"                                                                                    \
    "vstmia %[r]!, {" #P2 "}\n\t"

static void biquad3(const float *c, float *s, float *l, float *r, int turns)
{
    __asm__ volatile("vldm %[c], {s0-s4}\n\t"
                     "vldr s5, [%[s]]\n\t"
                     "vldr s6, [%[s], #4]\n\t"
                     "vldr s8, [%[s], #8]\n\t"
                     "vldr s9, [%[s], #12]\n"
                     "1:\n\t" BQ_STEP(s5, s6, s7, s8, s9, s10) BQ_STEP(s6, s7, s5, s9, s10, s8)
                         BQ_STEP(s7, s5, s6, s10, s8, s9) "subs %[n], %[n], #1\n\t"
                     "bne 1b\n\t"
                     "vstr s5, [%[s]]\n\t"
                     "vstr s6, [%[s], #4]\n\t"
                     "vstr s8, [%[s], #8]\n\t"
                     "vstr s9, [%[s], #12]\n\t"
                     : [l] "+r"(l), [r] "+r"(r), [n] "+r"(turns)
                     : [c] "r"(c), [s] "r"(s)
                     : "s0", "s1", "s2", "s3", "s4", "s5", "s6", "s7", "s8", "s9", "s10", "s11", "s12", "memory", "cc");
}

/* one stereo biquad over a block (mono: left only): three samples a turn, the last one or two as stock's loop */
static void biquad(const float *c, float *s, float *l, float *r, int n)
{
    if (r && n >= 3) {
        int turns = n / 3;
        biquad3(c, s, l, r, turns);
        l += 3 * turns;
        r += 3 * turns;
        n -= 3 * turns;
    }
    float b0 = c[0], b1 = c[1], b2 = c[2], a1 = c[3], a2 = c[4];
    float l1 = s[0], l2 = s[1], r1 = s[2], r2 = s[3];
    for (int i = 0; i < n; i++) {
        float xl = l[i];
        float yl = b0 * xl + l1;
        l1 = b1 * xl - a1 * yl + l2;
        l2 = b2 * xl - a2 * yl;
        l[i] = yl;
        if (r) {
            float xr = r[i];
            float yr = b0 * xr + r1;
            r1 = b1 * xr - a1 * yr + r2;
            r2 = b2 * xr - a2 * yr;
            r[i] = yr;
        }
    }
    s[0] = l1;
    s[1] = l2;
    s[2] = r1;
    s[3] = r2;
}

static void eqx_run(struct eqx *e, int *obj, void *bufs)
{
    const struct eqx_set *idle = &e->set[e->pub & 1u];
    if (!idle->n_on && !e->nrun && idle->stamp == e->astamp)
        return;
    index_fn index = *(index_fn *)(*obj + 0x54);
    unsigned out = (uint32_t)index == DEFAULT_INDEX_FN ? *(uint16_t *)((uint8_t *)obj + 0x1e) : index(obj);
    void *buf = fw_buf_of(bufs, out);
    if (!buf || fw_buf_silent(buf))
        return;                                    /* stock's four skip a silent bus too (0x08047806) */
    int n = fw_buf_frames(buf);
    if (n <= 0 || n > 4096)
        return;
    float *l = 0, *r = 0;
    fw_buf_chans(buf, &l, &r);
    if (!l)
        return;
    const struct eqx_set *set = &e->set[e->pub & 1u];
    if (!set->n_on && !e->nrun && set->stamp == e->astamp)
        return;                                    /* nothing on, nothing gliding out, nothing new: ~20 instructions */
    /* A block after a publish (the stamp moved) walks every slot as before. Between publishes the set cannot change,
       so a slot that is neither on nor gliding (run 0) stays so and is not looked at: the walk stops after the last
       slot still running (apad[0]), and a slot whose coefficients have snapped to the set's (RUN_SETTLED: cur holds
       them exactly, so the glide would leave it as it is) goes straight to its filter. Any publish clears that. */
    int fresh = set->stamp != e->astamp;
    e->astamp = set->stamp;
    int top = fresh ? EQX_SLOTS : e->apad[0];
    int running = 0, hi = 0;
    for (int k = 0; k < top; k++) {
        float *cur = e->cur[k], *st = e->st[k];
        int on = set->on[k];
        if (!fresh) {
            if (!e->run[k])
                continue;
            if (e->run[k] & RUN_SETTLED)
                goto play;
        } else if (set->gen[k] != e->seen[k]) {    /* a new point: its own filter, from rest, at its value */
            e->seen[k] = set->gen[k];
            if (!e->run[k]) {                      /* (a slot a deleted point is still gliding out of glides on from
                                                      where it is: zeroing a sounding filter would click) */
                st[0] = st[1] = st[2] = st[3] = 0.0f;
                for (int i = 0; i < 5; i++)
                    cur[i] = on ? set->c[k][i] : (i == 0 ? 1.0f : 0.0f);
                e->run[k] = (uint8_t)on;
            }
        } else if (!on && !e->run[k]) {
            continue;
        }
        /* glide (stock: one pole a block while any coefficient is more than 1e-4 away, then exact) */
        float far = 0.0f;
        for (int i = 0; i < 5; i++) {
            float t = on ? set->c[k][i] : (i == 0 ? 1.0f : 0.0f), d = t - cur[i];
            d = d < 0.0f ? -d : d;
            far = d > far ? d : far;
        }
        for (int i = 0; i < 5; i++) {
            float t = on ? set->c[k][i] : (i == 0 ? 1.0f : 0.0f);
            cur[i] = far > SNAP ? cur[i] + GLIDE * (t - cur[i]) : t;
        }
        if (!on && far <= SNAP) {                  /* flat and there: off, from rest next time */
            e->run[k] = 0;
            st[0] = st[1] = st[2] = st[3] = 0.0f;
            continue;
        }
        e->run[k] = far <= SNAP ? 1 | RUN_SETTLED : 1;
    play:
        running++;
        hi = k + 1;
        biquad(cur, st, l, r, n);
    }
    e->nrun = (uint8_t)running;
    e->apad[0] = (uint8_t)hi;
}

static int eqx_stage(int *obj, void *bufs)
{
    int *next = (int *)obj[2];
    obj[2] = 0;                                    /* stock passes the buffers on down a chain: after ours */
    int ok = fw_eq_process(obj, bufs);
    obj[2] = (int)next;
    struct eqx *e = E;
    if (e->magic == EQX_MAGIC && !((uint8_t *)obj)[EQ_BYPASS])
        eqx_run(e, obj, bufs);
    next = (int *)obj[2];                          /* (read again: not held in a register across the run) */
    return next ? (*(proc_fn *)(*next + 0xc))(next, bufs) : ok;
}

/* ---------------------------------------------------------------- file */

static void attr(void *prn, const char *name, int32_t v)
{
    fw_print(prn, FMT_ATTR, name);
    fw_print(prn, FMT_D, v);
    fw_print(prn, FMT_QUOTE);
}

/* savexml.c, inside the EQ record's <cell> (FX row 2), after its <params> and <modsource>s */
void eqx_save_b2(void *prn)
{
    struct eqx *e = eqx_get();
    for (int k = 0; k < EQX_SLOTS; k++) {
        const struct eqx_pt *p = &e->pt[k];
        if (!p->used)
            continue;
        fw_wdg_stamp(WDG_STAMPS);
        fw_open_el(prn, S_POINT, 0);
        attr(prn, S_FREQ, p->freq);
        attr(prn, S_GAIN, p->gain);
        attr(prn, S_Q, p->q);
        attr(prn, S_TYPE, p->type);
        fw_close_el(prn, 0);
    }
    if (e->gone & 15u) {                           /* stock's points that "-" removed (still None in the record) */
        fw_open_el(prn, S_GONE, 0);
        attr(prn, S_MASK, e->gone & 15u);
        fw_close_el(prn, 0);
    }
}

static int32_t clamp(int32_t v, int32_t lo, int32_t hi)
{
    return v < lo ? lo : v > hi ? hi : v;
}

static int32_t read_int(void *el, const char *name, int32_t def)
{
    int32_t v = def;
    void *a = fw_attr(el, name);
    if (a)
        fw_qint(a, &v);
    return v;
}

/* the loader's FX cells (bl @0x08096f76, eqx_thunk.S): stock's <modsource> reader, then the EQ record's points. The
   record was reset just before (eqx_thunk.S eqx_defaults cleared the block): a file without points leaves none. */
/* the pad cells' (bl @0x08096e7c, the same hook): a Slicer's slice Directions (slicedir.h). Stock's reader only fills
   the ids the store already holds and the loader has just reset it: so each word the file has, not 0, is added. */
typedef int (*sd_get_fn)(const void *store, int param);
typedef void (*sd_set_fn)(void *store, int param, int value);
#define sd_setting ((sd_get_fn)FN(0x08093e9c))         /* (store, id): 0 when absent */
#define sd_set     ((sd_set_fn)FN(0x08093ecc))         /* writes only an id that is there */
#define sd_add     ((sd_set_fn)FN(0x08093ef6))         /* store_add */
#define TYPE_PAD   3
#define TYPE_EMPTY 0x4c                              /* a pad without a sample: empty, an Oscillator, a Wavetable */
#define S_PARAMS   ((const char *)0x080ceb68u)       /* stock's "params" */

static void chop_dir_load(void *cell, uint8_t *store)
{
    void *el = fw_child(cell, S_PARAMS);
    for (int k = 0; el && k < 8; k++) {
        int32_t v = read_int(el, slicedir_xml[k], 0);
        int id = slicedir_word[k];
        if (!v)
            continue;
        sd_set(store, id, v);
        if (sd_setting(store, id) != v)
            sd_add(store, id, v);
    }
}

/* The pad filter's and pad delay's settings (padfx.c), in the same <params> under their registered names: those that are
   not the default go into the pad's store, as when a knob is turned (the file says no other one). A value out of the
   knob's range - a file changed by hand - stops at its end. The slots on them are in the store by now: they too tell
   padfx.c that this pad has something of it. After a project load, and a .clip's (clipfile.c). Disk task.
   A file of 2.9 has the delay's Ping-Pong switch and its Sync of ten times under names of their own (padfx.h): the Mode and
   the time they are now, unless the file has the new name too. And one that says something of the delay (used: a slot on it)
   but no Mode is an older one, whose delay is on: Sync, as it was there */
static int says(void *el, const char *name) { return fw_attr(el, name) != 0; }
static int old_value(void *el, unsigned k, unsigned used)
{
    static const uint8_t sync[10] = {0, 1, 2, 5, 8, 11, 13, 14, 15, 16};     /* 1/64 1/32 1/16 1/8 1/4 1/2, 1 2 4 8 bar */
    if (k == PF_DMODE) {
        if (says(el, PF_OLD_MODE))
            return read_int(el, PF_OLD_MODE, DM_SYNCED - 1) + 1;
        for (unsigned i = PF_SYNC; i < PF_N; i++)
            used |= (unsigned)says(el, pf_xml[i]);               /* (the Mode's new name is not there) */
        return read_int(el, PF_OLD_PING, 0) > 0 ? DM_PPSYNC
             : used || says(el, PF_OLD_PING) || says(el, PF_OLD_SYNC) ? DM_SYNCED : DM_OFF;
    }
    if (k == PF_SYNC) {
        int32_t v = read_int(el, PF_OLD_SYNC, 4);
        return sync[v < 0 ? 0 : v > 9 ? 9 : v];
    }
    return pf_def[k];
}
static void pf_load(void *cell, uint8_t *store)
{
    void *el = fw_child(cell, S_PARAMS);
    const uint8_t *m = *(const uint8_t *const *)(store + 0x10);        /* its slots, 12 bytes each, the target at + 6 */
    unsigned slots = 0;
    for (unsigned i = 0, n = m ? *(const uint16_t *)(store + 0x14) : 0u; i < n && i < 12u; i++) {
        unsigned id = *(const uint16_t *)(m + 12u * i + 6u);
        int k = pf_index(id);
        slots |= k >= 0 ? 1u << k : id == P_REVERSE || gr_index(id) >= 0 ? 1u << PF_N : 0u;     /* (revmod.c's) */
    }
    if (slots)
        pf_touch(store);
    if (el && read_int(el, "cliprev", 0) > 0) {                         /* a Clip's Reverse */
        pf_ensure(store, P_CREV);
        sd_set(store, P_CREV, 1);
    }
    static const char *const spd_xml[3] = {"clipspeed", "clipsize", "clipscat"};
    static const uint16_t spd_ids[3] = {P_CSPEED, P_TXSIZE, P_TXSCAT};
    for (unsigned k = 0; el && k < 3u; k++) {                           /* Clip Speed, Texture's two */
        const int32_t v = read_int(el, spd_xml[k], spd_def(spd_ids[k]));
        if (v == spd_def(spd_ids[k]))
            continue;
        pf_ensure(store, spd_ids[k]);
        sd_set(store, spd_ids[k], v);
    }
    if (el && read_int(el, "stretch", 0) == 4)                          /* Texture alone: padfx.c has to see the pad */
        pf_touch(store);
    for (unsigned k = 0; el && k < PF_N; k++) {
        int32_t v = read_int(el, pf_xml[k], old_value(el, k, slots & PF_DELAY)), hi = pf_top[k];
        v = v < 0 ? 0 : v > hi ? hi : v;
        if (v == pf_def[k])
            continue;
        pf_ensure(store, pf_ids[k]);
        sd_set(store, pf_ids[k], v);
    }
    for (unsigned k = GR_OWN; el && k < GR_N; k++) {                    /* 2.12: a Granular pad's */
        const int32_t v = read_int(el, gr_xml[k], 0), hi = k == GR_MODE ? GR_MODES - 1 : 1000;
        if (v <= 0)
            continue;
        pf_ensure(store, gr_ids[k]);
        sd_set(store, gr_ids[k], v > hi ? hi : v);
    }
}

int eqx_cell_b2(void *cell, uint8_t *store)
{
    int r = fw_modsources(cell, store);
    if (store[STORE_TYPE] == TYPE_PAD)
        chop_dir_load(cell, store);
    if (store[STORE_TYPE] == TYPE_PAD || store[STORE_TYPE] == TYPE_EMPTY)
        pf_load(cell, store);
    if (store[STORE_TYPE] != TYPE_EQ)
        return r;
    pgm_load(fw_child(cell, S_PARAMS), store);     /* the project's Program Change (pgm.h) */
    mac_load(fw_child(cell, S_PARAMS), store);     /* ... and its macros (macro.h) */
    struct eqx *e = eqx_get();
    int k = 0;
    for (void *el = fw_child(cell, S_POINT); el && k < EQX_SLOTS; el = fw_next(el, S_POINT), k++) {
        struct eqx_pt *p = &e->pt[k];
        p->freq = clamp(read_int(el, S_FREQ, 500), 0, 1000);
        p->gain = clamp(read_int(el, S_GAIN, 0), -24000, 24000);
        p->q = clamp(read_int(el, S_Q, 400), 0, 1000);
        p->type = (uint8_t)clamp(read_int(el, S_TYPE, 3), 0, 5);
        p->used = 1;
        p->gen++;
    }
    e->used = (uint8_t)k;                          /* points past 60 are dropped */
    void *g = fw_child(cell, S_GONE);
    e->gone = g ? (uint8_t)(read_int(g, S_MASK, 0) & 15) : 0;
    e->sel = -1;
    e->gui_all = 1;
    if (k)
        publish(e, -1);
    return r;
}

/* ---------------------------------------------------------------- screen */

static uint8_t *graph_of(uint8_t *view) { return view + V_GRAPH; }
static uint8_t *view_of(uint8_t *graph) { return graph - V_GRAPH; }
static const int32_t *rect_of(const uint8_t *graph) { return (const int32_t *)(graph + G_RECT); }

static int32_t stock_get(uint8_t *view, int param)
{
    int32_t v = 0;
    fw_get(APP, view + V_KEY, param, &v);
    return v;
}

/* stock's point i is in use unless "-" removed it (its type None then; a type set on it later brings it back) */
static int stock_on(const struct eqx *e, int i)
{
    return !(e->gone >> i & 1u);
}

/* points in use: stock's four (less the removed) and the extra ones */
static int in_use(const struct eqx *e)
{
    int n = e->used;
    for (int i = 0; i < 4; i++)
        n += stock_on(e, i);
    return n;
}

/* a point's centre on the graph: stock's own placement (FUN_080a9efc) */
static void place(const uint8_t *graph, int32_t freq, int32_t gain, int32_t q, int type, int32_t *x, int32_t *y)
{
    const int32_t *g = rect_of(graph);
    int32_t w = g[2], h = g[3], dy = h / 2;
    if (type == 1 || type == 5)
        dy = h * q / 1000;
    else if (type)
        dy = (int32_t)((float)gain * 0.001f / 24.0f * (float)(h / 2) + (float)(h / 2));
    int32_t dx = w * freq / 1000;
    dx = dx < 5 ? 5 : dx > w - 5 ? w - 5 : dx;
    dy = dy < 5 ? 5 : dy > h - 5 ? h - 5 : dy;
    *x = g[0] + dx;
    *y = g[1] + dy;
}

/* sin^2(w / 2) at column i of cols: w = 2 pi f / 48000, f = stock's frequency for the column (FUN_080ab428) */
static double phi_of(int i, int cols)
{
    double x = (double)fw_freq((float)i / (float)cols) * (3.14159265358979 / 48000.0);   /* w / 2, 0 .. 1.34 */
    double x2 = x * x;
    double sn = x * (1.0 - x2 / 6.0 * (1.0 - x2 / 20.0 * (1.0 - x2 / 42.0 * (1.0 - x2 / 72.0 * (1.0 - x2 / 110.0 *
                                                                                                         (1.0 - x2 / 156.0))))));
    return sn * sn;
}

/* log2 (v > 0): the exponent, and 2 atanh((m - 1) / (m + 1)) for the mantissa (to z^13: 1e-8) */
static double log2_d(double v)
{
    union { double d; uint64_t u; } b = {v};
    int ex = (int)((b.u >> 52) & 0x7ffu) - 1023;
    b.u = (b.u & 0x000fffffffffffffull) | 0x3ff0000000000000ull;
    double z = (b.d - 1.0) / (b.d + 1.0), z2 = z * z;
    double ln = z * (2.0 + z2 * (2.0 / 3 + z2 * (2.0 / 5 + z2 * (2.0 / 7 + z2 * (2.0 / 9 + z2 * (2.0 / 11 + z2 * 2.0 / 13))))));
    return (double)ex + ln * 1.4426950408889634;
}

/* the selected extra point's response into e->resp, dB a column: the exact response of the very coefficients the
   audio task runs (|H|^2 in sin^2(w / 2), in double: a cut's numerator near DC is ~1e-11 of its terms). Stock's own
   magnitude code (FUN_080ab130: polynomial cos / sin, float) is off by dB near Nyquist for some points. Flat: 0. */
static void respond(struct eqx *e, const uint8_t *graph, const struct eqx_pt *p)
{
    float *v = e->resp;
    int32_t cols = *(const int32_t *)(graph + G_SUM + CURVE_COLS);
    cols = cols < 0 ? 0 : cols > EQX_COLS ? EQX_COLS : cols;
    for (int i = 0; i < EQX_COLS; i++)
        v[i] = 0.0f;
    if (flat(p))
        return;
    float c[8];
    design(p, c);
    double b0 = c[0], b1 = c[1], b2 = c[2], a1 = c[3], a2 = c[4];
    double nb = b0 + b1 + b2, na = 1.0 + a1 + a2;
    double kb = -4.0 * (b0 * b1 + b1 * b2 + 4.0 * b0 * b2), ka = -4.0 * (a1 + a1 * a2 + 4.0 * a2);
    double qb = 16.0 * b0 * b2, qa = 16.0 * a2;
    for (int i = 0; i < cols; i++) {
        double ph = phi_of(i, cols);
        double num = nb * nb + ph * (kb + ph * qb), den = na * na + ph * (ka + ph * qa);
        num = num < 1e-30 ? 1e-30 : num;
        den = den < 1e-30 ? 1e-30 : den;
        v[i] = (float)(3.0102999566398120 * log2_d(num / den));   /* 10 log10 */
    }
}

static void sum_add(struct eqx *e, float sign)
{
    const float *v = e->resp;
    for (int i = 0; i < EQX_COLS; i++)
        e->sum[i] += sign * v[i];
    e->gui_merge = 1;
}

/* the whole extra curve again (after a load, a clear, a release): every point's response, the selected one last so
   e->resp holds it */
static void recompute(struct eqx *e, const uint8_t *graph)
{
    for (int i = 0; i < EQX_COLS; i++)
        e->sum[i] = 0.0f;
    for (int k = 0; k <= EQX_SLOTS; k++) {
        int j = k < EQX_SLOTS ? k : e->sel;
        if (j < 0 || (k < EQX_SLOTS && k == e->sel) || !e->pt[j].used)
            continue;
        respond(e, graph, &e->pt[j]);
        sum_add(e, 1.0f);
    }
    e->gui_all = 0;
    e->gui_merge = 1;                              /* the drawn sum again, even with no point left */
}

/* the selected extra point changed (knob or finger): the audio first, then the curve, only that point */
static void edited(struct eqx *e, uint8_t *graph)
{
    int k = e->sel;
    publish(e, k);
    sum_add(e, -1.0f);
    respond(e, graph, &e->pt[k]);
    sum_add(e, 1.0f);
    e->edited = 1;
}

/* the knobs show the selected extra point (stock's ids for their labels and ranges; eqx_view_child keeps the
   messages) and stock's rings are all off */
static void bind(uint8_t *view)
{
    struct eqx *e = E;
    if (e->magic != EQX_MAGIC || e->sel < 0)
        return;
    const struct eqx_pt *p = &e->pt[e->sel];
    fw_knob_bind(P_GAIN, p->gain, view + V_KNOB_GAIN);
    fw_knob_bind(P_FREQ, p->freq, view + V_KNOB_FREQ);
    fw_knob_bind(P_Q, p->q, view + V_KNOB_Q);
    fw_knob_bind(P_TYPE, p->type, view + V_KNOB_TYPE);
    fw_graph_sel(graph_of(view), 4);
}

static void send_param(uint8_t *view, int param, int32_t value)
{
    uint32_t m[6] = {0x6e, MSG_KEY, *(uint16_t *)(view + V_REC), (uint32_t)param, (uint32_t)value, 0};
    fw_send(view, m);
}

/* one of stock's four: the record's 0x12e as INFO sets it (stock's own handler, from the point before) */
static void select_stock(struct eqx *e, uint8_t *view, int i)
{
    e->sel = -1;
    *(int32_t *)(view + V_SEL) = (i + 3) & 3;
    uint32_t m[6] = {0x164, 0, 0, 0, 0, 0};
    fw_view_msg(view, m);
    view[V_DIRTY] = 1;                             /* the knobs back on stock's point, even if 0x12e did not move */
}

static void select_extra(struct eqx *e, uint8_t *view, int k)
{
    e->sel = k;
    respond(e, graph_of(view), &e->pt[k]);
    bind(view);
}

/* every point, for picking and for INFO: id 0..3 stock's, 4 + k extra slot k */
struct pts { int n; int16_t id[EQX_MAX]; int16_t freq[EQX_MAX]; int16_t x[EQX_MAX], y[EQX_MAX]; };

static void gather(struct eqx *e, uint8_t *view, struct pts *a)
{
    uint8_t *graph = graph_of(view);
    a->n = 0;
    for (int i = 0; i < 4; i++) {
        const int32_t *r = (const int32_t *)(graph + G_NODE0 + i * 0x34 + 4);
        if (!stock_on(e, i))
            continue;                              /* removed: not picked, not stepped to, not a gap's edge */
        a->id[a->n] = (int16_t)i;
        a->freq[a->n] = (int16_t)stock_get(view, P_FREQ + i * P_STRIDE);
        a->x[a->n] = (int16_t)(r[0] + r[2] / 2);
        a->y[a->n] = (int16_t)(r[1] + r[3] / 2);
        a->n++;
    }
    for (int k = 0; k < EQX_SLOTS; k++) {
        const struct eqx_pt *p = &e->pt[k];
        if (!p->used)
            continue;
        int32_t x, y;
        place(graph, p->freq, p->gain, p->q, p->type, &x, &y);
        a->id[a->n] = (int16_t)(4 + k);
        a->freq[a->n] = (int16_t)p->freq;
        a->x[a->n] = (int16_t)x;
        a->y[a->n] = (int16_t)y;
        a->n++;
    }
}

static int current(struct eqx *e, uint8_t *view)
{
    return e->sel >= 0 ? 4 + e->sel : *(int32_t *)(view + V_SEL) & 3;
}

static void select_id(struct eqx *e, uint8_t *view, int id)
{
    if (id < 4)
        select_stock(e, view, id);
    else
        select_extra(e, view, id - 4);
}

/* "+": a Param point at 0 dB, Q 1.0 (q 443: 0.1 * 2^3.3225), in the widest free stretch of the frequency axis */
static void add_point(struct eqx *e, uint8_t *view)
{
    if (in_use(e) >= EQX_MAX)
        return;
    int k = 0;
    while (k < 4 && stock_on(e, k))
        k++;
    if (k == 4) {                                  /* no stock point removed: an extra slot */
        k = 0;
        while (k < EQX_SLOTS && e->pt[k].used)
            k++;
        if (k == EQX_SLOTS)
            return;
        k += 4;
    }
    struct pts a;
    gather(e, view, &a);
    int best = 0, at = 500;
    for (int i = -1; i < a.n; i++) {              /* each point (and 0), up to the next one above it (or 1000) */
        int lo = i < 0 ? 0 : a.freq[i], hi = 1000;
        for (int j = 0; j < a.n; j++)
            if (a.freq[j] >= lo && a.freq[j] < hi && j != i && !(a.freq[j] == lo && j < i))
                hi = a.freq[j];
        if (hi - lo > best) {
            best = hi - lo;
            at = (lo + hi) / 2;
        }
    }
    if (k < 4) {                                   /* a removed stock point back, through stock's own path */
        e->gone &= (uint8_t)~(1u << k);
        send_param(view, P_FREQ + k * P_STRIDE, at);
        send_param(view, P_GAIN + k * P_STRIDE, 0);
        send_param(view, P_Q + k * P_STRIDE, 443);
        send_param(view, P_TYPE + k * P_STRIDE, 3);
        select_stock(e, view, k);
        return;
    }
    k -= 4;
    struct eqx_pt *p = &e->pt[k];
    p->freq = at;
    p->gain = 0;
    p->q = 443;
    p->type = 3;
    p->used = 1;
    p->gen++;
    e->used++;
    publish(e, k);
    e->sel = k;
    respond(e, graph_of(view), p);
    sum_add(e, 1.0f);
    bind(view);
}

/* "-": the selected point goes (one of stock's four: its type to None) and its nearest neighbour is selected */
static void delete_point(struct eqx *e, uint8_t *view)
{
    if (in_use(e) <= EQX_MIN)
        return;                                    /* never below 2 points: "-" is greyed */
    int32_t freq;
    if (e->sel < 0) {
        int i = *(int32_t *)(view + V_SEL) & 3;
        if (!stock_on(e, i))
            return;                                /* already removed */
        freq = stock_get(view, P_FREQ + i * P_STRIDE);
        send_param(view, P_TYPE + i * P_STRIDE, 0);
        e->gone |= (uint8_t)(1u << i);
    } else {
        int k = e->sel;
        struct eqx_pt *p = &e->pt[k];
        sum_add(e, -1.0f);
        p->used = 0;
        e->used--;
        publish(e, k);
        freq = p->freq;
    }
    struct pts a;
    gather(e, view, &a);
    int best = -1, bd = 0x7fffffff;
    for (int i = 0; i < a.n; i++) {
        int d = a.freq[i] - freq;
        d = d < 0 ? -d : d;
        if (d < bd) {
            bd = d;
            best = a.id[i];
        }
    }
    e->sel = -1;
    if (best >= 0)
        select_id(e, view, best);
}

/* INFO: the next point up the frequency axis (after the highest, the lowest) */
static void info_next(struct eqx *e, uint8_t *view)
{
    struct pts a;
    gather(e, view, &a);
    int cur = current(e, view), cf = 0;
    for (int i = 0; i < a.n; i++)
        if (a.id[i] == cur)
            cf = a.freq[i];
    int best = -1, lowest = -1;
    for (int i = 0; i < a.n; i++) {
        int f = a.freq[i], id = a.id[i];
        if ((f > cf || (f == cf && id > cur)) &&
            (best < 0 || f < a.freq[best] || (f == a.freq[best] && id < a.id[best])))
            best = i;
        if (lowest < 0 || f < a.freq[lowest] || (f == a.freq[lowest] && id < a.id[lowest]))
            lowest = i;
    }
    if (best < 0)
        best = lowest;
    if (best >= 0)
        select_id(e, view, a.id[best]);
}

/* the top strip: "-" | count | "+" */
static void buttons(const uint8_t *graph, int32_t *minus, int32_t *count, int32_t *plus)
{
    const int32_t *g = rect_of(graph);
    int32_t cx = g[0] + g[2] / 2, y = g[1] + g[3] - 24;
    minus[0] = cx - 62; minus[1] = y; minus[2] = 26; minus[3] = 20;
    count[0] = cx - 18; count[1] = y + 6; count[2] = 40; count[3] = 12;
    plus[0] = cx + 36; plus[1] = y; plus[2] = 26; plus[3] = 20;
}

static int inside(const int32_t *r, const int32_t *pt)
{
    return pt[0] >= r[0] - 4 && pt[0] < r[0] + r[2] + 4 && pt[1] >= r[1] - 4 && pt[1] < r[1] + r[3] + 4;
}

static void label(const char *t, const int32_t *box, int colour, uint32_t canvas, int chars)
{
    int32_t r[4] = {box[0] + (box[2] - 6 * chars) / 2, box[1] + (box[3] - 8) / 2, 6 * chars, 8};
    fw_text(t, r, colour, canvas);
}

static void overlay(struct eqx *e, uint8_t *graph, uint32_t canvas)
{
    for (int pass = 0; pass < 2; pass++)
        for (int k = 0; k < EQX_SLOTS; k++) {
            const struct eqx_pt *p = &e->pt[k];
            if (!p->used || (k == e->sel) != pass)
                continue;
            int32_t x, y;
            place(graph, p->freq, p->gain, p->q, p->type, &x, &y);
            int32_t r = pass ? 5 : 3;
            int32_t box[4] = {x - r, y - r, 2 * r, 2 * r};
            fw_circle(box, pass ? COL_SEL : COL_POINT, canvas);
        }
    int32_t minus[4], count[4], plus[4];
    buttons(graph, minus, count, plus);
    int n = in_use(e), full = n >= EQX_MAX, low = n <= EQX_MIN;
    fw_fill(minus, low ? COL_OFF : COL_BUTTON, canvas);
    fw_fill(plus, full ? COL_OFF : COL_BUTTON, canvas);
    label("-", minus, low ? COL_BUTTON : COL_TEXT, canvas, 1);
    label("+", plus, full ? COL_BUTTON : COL_TEXT, canvas, 1);
    char t[8];
    fw_fmt(t, sizeof t, "%d/60", n);
    label(t, count, COL_TEXT, canvas, n < 10 ? 4 : 5);
}

/* graph vtable [1] */
static void eqx_graph_draw(uint8_t *graph, const uint8_t *dc)
{
    struct eqx *e = eqx_get();
    if (dc[1]) {
        if (e->gui_all)
            recompute(e, graph);
        if (graph[G_DIRTY] || e->gui_merge) {      /* stock's own sum of its four, then ours on top */
            uint8_t *sum = graph + G_SUM;
            fw_curve_zero(sum);
            for (int i = 0; i < 4; i++)
                fw_curve_add(sum, graph + G_CURVE0 + i * EQX_CURVE);
            float *v = (float *)(sum + CURVE_VALS);
            int32_t cols = *(const int32_t *)(sum + CURVE_COLS);
            for (int i = 0; i < cols && i < EQX_COLS; i++)
                v[i] += e->sum[i];
            graph[G_DIRTY] = 0;
            e->gui_merge = 0;
        }
    }
    GRAPH_DRAW_WORD(graph, dc);                    /* the spectrum (rta.c), stock's curve, its four points */
    if (dc[1])
        overlay(e, graph, *(const uint32_t *)(dc + 4));
}

/* graph vtable [5]: the selected extra point follows the finger (stock's mapping, FUN_080a9b9c) */
static void eqx_move(uint8_t *graph, const int32_t *pt)
{
    struct eqx *e = eqx_get();
    if (e->touch == TOUCH_BUTTON)
        return;
    if (e->touch == TOUCH_PICKED) {                /* a tap that picked a point does not nudge it */
        int32_t dx = pt[0] - e->tx, dy = pt[1] - e->ty;
        if (dx * dx + dy * dy <= 16)
            return;
        e->touch = TOUCH_MOVE;
    }
    if (e->sel < 0) {
        fw_move(graph, pt);
        return;
    }
    const int32_t *g = rect_of(graph);
    struct eqx_pt *p = &e->pt[e->sel];
    float fx = g[2] > 0 ? (float)(pt[0] - g[0]) / (float)g[2] : 0.0f;
    fx = fx < 0.0f ? 0.0f : fx > 1.0f ? 1.0f : fx;
    p->freq = (int32_t)(fx * 1000.0f);
    if (p->type == 1 || p->type == 5) {
        float fy = g[3] > 0 ? (float)(pt[1] - g[1]) / (float)g[3] : 0.0f;
        fy = fy < 0.0f ? 0.0f : fy > 1.0f ? 1.0f : fy;
        p->q = (int32_t)(fy * 1000.0f);
    } else {
        int32_t h2 = g[3] / 2;
        float fy = h2 > 0 ? (float)(pt[1] - g[1] - h2) / (float)h2 : 0.0f;
        fy = fy < -1.0f ? -1.0f : fy > 1.0f ? 1.0f : fy;
        p->gain = (int32_t)(fy * 24.0f * 1000.0f);
    }
    edited(e, graph);
    bind(view_of(graph));
}

/* graph vtable [4]: the buttons, a point within 12 px, or stock's (the selected point jumps here) */
static void eqx_down(uint8_t *graph, const int32_t *pt)
{
    struct eqx *e = eqx_get();
    uint8_t *view = view_of(graph);
    (*(int32_t *)(graph + G_TOUCHES))++;
    e->tx = pt[0];
    e->ty = pt[1];
    e->edited = 0;
    int32_t minus[4], count[4], plus[4];
    buttons(graph, minus, count, plus);
    if (inside(plus, pt) || inside(minus, pt)) {
        e->touch = TOUCH_BUTTON;
        if (inside(plus, pt))
            add_point(e, view);
        else
            delete_point(e, view);
        return;
    }
    struct pts a;
    gather(e, view, &a);
    int best = -1, bd = PICK * PICK + 1;
    for (int i = 0; i < a.n; i++) {
        int dx = a.x[i] - pt[0], dy = a.y[i] - pt[1], d = dx * dx + dy * dy;
        if (d < bd) {
            bd = d;
            best = a.id[i];
        }
    }
    if (best >= 0) {
        e->touch = TOUCH_PICKED;
        if (best != current(e, view))
            select_id(e, view, best);
        return;
    }
    e->touch = TOUCH_MOVE;
    eqx_move(graph, pt);
}

/* graph vtable [6] */
static void eqx_up(uint8_t *graph, const int32_t *pt)
{
    (void)pt;
    struct eqx *e = eqx_get();
    (*(int32_t *)(graph + G_TOUCHES))--;
    if (e->edited)
        e->gui_all = 1;                            /* one exact sum again, after a drag's many small ones */
    e->touch = TOUCH_NONE;
    e->edited = 0;
}

/* view vtable [1]: stock's (re-read the record when told, then the children), the knobs back on an extra point */
static void eqx_view_draw(uint8_t *view, const uint8_t *dc)
{
    if (view[V_DIRTY]) {
        uint16_t rec = *(uint16_t *)(view + V_REC);
        fw_refresh(view, &rec);
        view[V_DIRTY] = 0;
        bind(view);
    }
    fw_children(view, dc);
}

/* view vtable [12]: a knob's new value. On an extra point it is that point's, and goes no further. */
static int eqx_view_child(uint8_t *view, const void *msg)
{
    const uint8_t *m = (const uint8_t *)msg;
    uint16_t kind = *(const uint16_t *)m;
    struct eqx *e = E;
    if ((kind == 0x3c || kind == 0x3d) && e->magic == EQX_MAGIC && e->sel >= 0) {
        uint32_t param = *(const uint32_t *)(m + 0x10);
        int32_t v = *(const int32_t *)(m + 0xc);
        struct eqx_pt *p = &e->pt[e->sel];
        if (param == P_GAIN)
            p->gain = clamp(v, -24000, 24000);
        else if (param == P_FREQ)
            p->freq = clamp(v, 0, 1000);
        else if (param == P_Q)
            p->q = clamp(v, 0, 1000);
        else if (param == P_TYPE)
            p->type = (uint8_t)clamp(v, 0, 5);
        else
            return fw_view_child(view, msg);
        edited(e, graph_of(view));
        return 0;
    }
    if ((kind == 0x3c || kind == 0x3d) && e->magic == EQX_MAGIC) {
        uint32_t i = (*(const uint32_t *)(m + 0x10) - P_TYPE) / P_STRIDE;
        if (i < 4 && *(const uint32_t *)(m + 0x10) == P_TYPE + i * P_STRIDE && *(const int32_t *)(m + 0xc))
            e->gone &= (uint8_t)~(1u << i);        /* a removed stock point given a type: in use again */
    }
    return fw_view_child(view, msg);
}

/* view vtable [13]: INFO walks every point in frequency order; the rest is stock's, then the knobs */
static int eqx_view_msg(uint8_t *view, const void *msg)
{
    uint16_t kind = *(const uint16_t *)msg;
    struct eqx *e = eqx_get();
    if (kind == 0x164) {
        info_next(e, view);
        return 0;
    }
    int r = fw_view_msg(view, msg);
    if (kind == 99 || kind == 0x141)
        bind(view);
    return r;
}

static const vfn view_vt[16] = {
    (vfn)0x080aa88d, (vfn)eqx_view_draw, (vfn)0x080aeb1d, (vfn)0x080aebab, (vfn)0x080a370d, (vfn)0x080a3315,
    (vfn)0x080a370f, (vfn)0x080a3711, (vfn)0x080a3715, (vfn)0x080a3317, (vfn)0x080aeb5f, (vfn)0x080a331b,
    (vfn)eqx_view_child, (vfn)eqx_view_msg, 0, 0};

static const vfn graph_vt[16] = {
    (vfn)0x080aeb45, (vfn)eqx_graph_draw, (vfn)0x080aeb1d, (vfn)0x080aebab, (vfn)eqx_down, (vfn)eqx_move,
    (vfn)eqx_up, (vfn)0x080a9b3d, (vfn)0x080aa075, (vfn)0x080a3317, (vfn)0x080aeb5f, (vfn)0x080a331b,
    (vfn)0x080a9d4d, (vfn)0x080a3321, 0, 0};

/* rta_dsp.c rta_frame (the EQ graph's overlay pass, bank 2 live): the view and its graph get the vtables above */
void eqx_frame(uint8_t *graph)
{
    uint8_t *view = view_of(graph);
    if (*(const uint32_t *)graph == GRAPH_VT && *(const uint32_t *)view == VIEW_VT) {
        struct eqx *e = eqx_get();
        e->gui_all = 1;
        *(const vfn **)view = view_vt;
        *(const vfn **)graph = graph_vt;
        view[V_DIRTY] = 1;
    }
}
