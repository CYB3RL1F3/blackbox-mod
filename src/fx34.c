/*
 * FX3 (crusher) and FX4 (flanger): a second FX page, two more send effects. Original 1010music Blackbox, firmware 3.1.9.
 * Flash bank 2: everything here runs only with bank 2 live (rename_thunk.S's dispatcher, the GUI frame hook, the
 * registration chopmode_b2.c makes); without it the app, the engine and every screen are as before.
 *
 * STORAGE. The app keeps five FX cell records (app + 0x2fc0, 0x18 bytes each, each a settings store): row 0 the delay,
 * row 1 the reverb, row 2 the master EQ (type 0x36), rows 3 and 4 type 0 and empty: no stock code reads them, the
 * engine builds nothing for a type-0 cell, stock resets row 3 to type 0 (the loader FUN_08096ad8 @0x08096bee, New
 * @0x08092d72, the app @0x0809e408) and never touches row 4, and the writer saves all five
 * (<cell row="3" layer="3" type="null"><params .../>).
 * Row 3 holds FX3, row 4 FX4: the effect's four knobs first (the knob screen shows them, and only them: munchi_list
 * cuts a type-0 cell's list to four), then the sixteen pads' sends to it (one id per pad, the same ids in both rows,
 * as fxout.c's ids serve both its cells). Stock's loader only reads the attributes of the settings a store already
 * holds (FUN_08095910 walks the store and asks the element for each one's name), so the two stores get their defaults
 * right after the loader's "type and defaults" of their <cell> (fx34_type_b2) and the preset's values land on them; an
 * older preset has none, so everything stays at its default: every send 0, the effects silent. Stock 3.1.9 never asks
 * for these names (an unknown attribute is never read) and drops them. After any other reset (New, a boot without a
 * project) the GUI frame hook puts the defaults back.
 *
 * AUDIO. Each pad's post-fader mix on its way into its output bus (stock FUN_0804da6c @0x0805aa12 / 0x08068c0e, through
 * meter.c's thunk, which hands on the pad in r2) also goes, at each send's gain, into FX3's or FX4's own bus (stock's
 * send mix FUN_0804db4c, as for FX 1 / FX 2: 10^(2 (x / 1000 - 1)), a send at 0 not mixed). Once a block, at the
 * reverb's return into Out 1 (@0x08053516, fxout.c fxret_mix), each effect with input or a tail still sounding runs
 * on its bus in place and the wet is added into Out 1 (stock FUN_0804da6c), before the master EQ, the Master FX, the
 * compressor and the clipper; FX3 and FX4 feed neither each other nor the delay or the reverb. With every send at 0 and
 * the tails ended nothing is mixed and nothing runs: the output is the one without this code, bit for bit.
 * A pad renders into a mix buffer of its own only when stock or the inserts / the Mixer's meters ask for one (else its
 * voices go straight into the output bus, and there is no mix to send): while a send to FX3 / FX4 is up, this keeps
 * meter.c's `alive` count up, which gives every pad its own buffer as an open Mixer does.
 *
 * THE PAGE. The FX button steps FX 1 / FX 2 (the FX grid, screen 0x30) -> FX 3 / FX 4 (the same grid, "page 2") -> XY
 * -> EQ (fx34_next, for the FX button's hook). On page 2 the grid's FX cells read "FX 3" / "FX 4" and carry rows 3 / 4's
 * ids (0x330 / 0x340: the ids stock's constructor gives its two unused FX cell buttons), so touching one selects that
 * cell and INFO opens stock's knob screen on it (four knobs; BACK comes back here). With a pad picked, the top-left
 * knob sets its FX 3 send and the top-right its FX 4 send; the pads' markers and the two send bars show FX 3 / FX 4.
 * "..." under FX 3 / FX 4 (fxsend.c's buttons) open stock's MOD page on the picked pad's FX 3 / FX 4 send (targets
 * 0x14e fx3send / 0x14f fx4send, registered here: LFO 1 / 2 / 3 + Amount move the send around its fader in the send mix
 * below (fxsend.c fxs_mod34), a CC moves the fader (fx34_send_set); BACK comes back to this page.
 * The grid's vtable gets a copy (in this block) whose notify and message slots come here first and then go on to the
 * ones it had: installed by the GUI frame hook once the grid is built.
 */
#pragma GCC optimize("Os", "no-tree-loop-distribute-patterns")
#include <stdint.h>
#include "fx34.h"
#include "insert.h"
#include "j3.h"
#include "padshape.h"

#define FN(addr) ((addr) | 1u)
typedef void (*register_num_fn)(void *table, int param, int type, const char *label, int min, int max, const char *xml);
typedef void (*register_list_fn)(void *table, int param, const char *label, const char *const *names, int count,
                                 const char *xml);
typedef void (*store_add_fn)(void *store, int param, int value);
typedef void (*type_fn)(void *cell, const uint8_t *type);
typedef void (*mix_fn)(void *dst, void *src);
typedef int (*msg_fn)(uint8_t *view, const uint16_t *msg);
typedef void (*w_int_fn)(uint8_t *w, int v);
typedef void (*w_text_fn)(uint8_t *w, const char *text);
typedef void (*bar_fn)(uint8_t *w, int id, int v);
typedef void (*cell_fn)(uint8_t *view, const void *ref);

#define fw_register_num  ((register_num_fn)FN(0x0808c12c))
#define fw_register_list ((register_list_fn)FN(0x0808c0d8))
#define fw_store_add     ((store_add_fn)FN(0x08093ef6))
#define fw_type          ((type_fn)FN(0x08093f20))       /* a cell: its store emptied, its type's defaults */
#define fw_mix           ((mix_fn)FN(0x0804da6c))        /* bus += bus */
#define fw_btn_label     ((w_text_fn)FN(0x080a4bbc))     /* a button's text */
#define fw_mark1         ((w_int_fn)FN(0x080a4f60))      /* a pad cell's FX 1 send marker */
#define fw_mark2         ((w_int_fn)FN(0x080a4f74))      /* ... its FX 2 marker */
#define fw_bar           ((bar_fn)FN(0x080c20d0))        /* a send bar: its id and value */
#define fw_knob          ((w_int_fn)FN(0x080b0790))      /* the grid's knob value object: its value */
#define fw_cell_refresh  ((cell_fn)FN(0x080abb44))       /* the grid: one pad cell from the app's settings */
#define fw_highlight     ((w_int_fn)FN(0x080a4e86))      /* a cell button: selected or not */
#define fw_label         ((w_text_fn)FN(0x080a3dec))     /* a label button's text */
typedef int (*set_param_fn)(uint8_t *app, const void *ref, int id, int value, int extra);
#define fw_set_param     ((set_param_fn)FN(0x0809fa50))  /* the app's set (message 0x6e): a cell's setting */

#define APP        ((uint8_t *)0x24020088u)
#define APP_SCREEN 0x8ca4
#define APP_FX3    (0x24020088u + 0x2fc0u + 3u * 0x18u)  /* the FX cell records, rows 3 and 4 */
#define APP_FX4    (APP_FX3 + 0x18u)
#define REC_BYTES  0x18u
#define FX_ROWS    (0x1780u + 3u * 0x18u)                /* a project's data block: its FX cell row 3 */
#define DISK_OBJ   0x2401f508u                           /* the disk task's file command object: + 0x2bc its copy of */
#define DISK_DATA  0x2bc                                 /* the project (the loader's and the writer's data block) */
#define ST_ENTRIES 0x04                                  /* a store: its entries (8 bytes: u16 id, i32 value at + 4) */
#define ST_COUNT   0x0a
#define ST_CAP     0x0c
#define GUI_PTR    (*(uint8_t *volatile *)0x24002e6cu)
#define GUI_VIEW   0x2b4
#define SCR_GRID   0x30
#define SCR_XY     0x37
#define SCR_EQ     0x36
#define REF_TAG    0x080eaf38u

/* the FX grid (view GUI + 0x6bd40, constructor FUN_080abf48, vtable 0x080f0808: 14 slots) */
#define GRID       0x6bd40u
#define VT_SLOTS   14
#define VT_NOTIFY  12                                    /* + 0x30: what its children send up (FUN_080abe78) */
#define VT_MSG     13                                    /* + 0x34: the app's messages (FUN_080abc44) */
#define G_CELLS    0x34u                                 /* pad (row, col): + row x 0x680 + col x 0x1a0 */
#define G_FXBTN1   0x1a34u                               /* the FX 1 / FX 2 cell buttons; their id at + 0x38 */
#define G_FXBTN2   0x1bd4u
#define B_ID       0x38
#define G_BAR1     0x2254u                               /* the two send bars */
#define G_BAR2     0x2300u
#define G_PICK     0x28d4u                               /* the picked pad (u16 row << 4 | col) */
#define G_SEL      0x28dcu                               /* the selected cell's id (message 0x117) */
#define G_PICKED   0x28e0u                               /* a pad is picked */
#define G_KNOB1    0x28e8u                               /* the knob value objects (top-left / top-right knob) */
#define G_KNOB2    0x2bc8u
#define P_FX1      0xd9
#define P_FX2      0xda

/* ---- settings ---- */
#define P_BITS   0x166
#define P_CRUSH  0x167
#define P_DRIVE  0x168
#define P_GAIN   0x169
#define P_RATE   0x16a
#define P_DEPTH  0x16b
#define P_FB     0x16c
#define P_DELAY  0x16d
#define P_MOD3   0x14e                                   /* a pad's FX 3 / FX 4 send as its mod slots' target */
#define P_MOD4   0x14f
#define TYPE_INT 1
#define TYPE_DB  7
#define TYPE_PCT 8
#define TYPE_BIPOLAR 9

static const uint16_t send_id[16] = {0x150, 0x151, 0x152, 0x153, 0x154, 0x155, 0x156, 0x157,
                                     0x158, 0x159, 0x15a, 0x15b, 0x177, 0x178, 0x179, 0x17a};
static const uint16_t knob_id[2][4] = {{P_BITS, P_CRUSH, P_DRIVE, P_GAIN}, {P_RATE, P_DEPTH, P_FB, P_DELAY}};
static const int16_t knob_def[2][4] = {{12, 250, 0, 0}, {30, 500, 300, 36}};

/* chopmode_b2.c chop_rows_register: the app's registration, with bank 2 there */
void fx34_register(void *table)
{
    static const char sxml[16][9] = {"fx34s1", "fx34s2", "fx34s3", "fx34s4", "fx34s5", "fx34s6", "fx34s7", "fx34s8",
                                     "fx34s9", "fx34s10", "fx34s11", "fx34s12", "fx34s13", "fx34s14", "fx34s15",
                                     "fx34s16"};
    fw_register_num(table, P_BITS, TYPE_INT, "Bits:", 1, 16, "fx3bits");
    fw_register_num(table, P_CRUSH, TYPE_PCT, "Crush:", 0, 1000, "fx3crush");
    fw_register_num(table, P_DRIVE, TYPE_PCT, "Drive:", 0, 1000, "fx3drive");
    fw_register_num(table, P_GAIN, TYPE_DB, "Gain:", -24000, 12000, "fx3gain");
    fw_register_list(table, P_RATE, "Rate:", fl_rate_names, FL_RATES, "fx4rate");
    fw_register_num(table, P_DEPTH, TYPE_PCT, "Depth:", 0, 1000, "fx4depth");
    fw_register_num(table, P_FB, TYPE_BIPOLAR, "Feedback:", -950, 950, "fx4feedback");
    fw_register_list(table, P_DELAY, "Delay:", fl_delay_names, FL_DELAYS, "fx4delay");
    for (int q = 0; q < 16; q++)
        fw_register_num(table, send_id[q], TYPE_PCT, "Send:", 0, 1000, sxml[q]);
    fw_register_num(table, P_MOD3, TYPE_PCT, "FX3 Send:", 0, 1000, "fx3send");   /* modulation targets (fxsend.c) */
    fw_register_num(table, P_MOD4, TYPE_PCT, "FX4 Send:", 0, 1000, "fx4send");
}

/* a store's value for id, or def when it holds none (any task: a reader, and one word per value) */
static int get(const uint8_t *st, unsigned id, int def)
{
    unsigned n = *(const volatile uint16_t *)(st + ST_COUNT), cap = *(const volatile uint16_t *)(st + ST_CAP);
    const uint8_t *e = *(const uint8_t *const volatile *)(st + ST_ENTRIES);
    if (!e || n > cap)
        return def;
    for (unsigned i = 0; i < n; i++, e += 8)
        if (*(const uint16_t *)e == id)
            return *(const volatile int32_t *)(e + 4);
    return def;
}

/* GUI task: set id in row 3 (which 0) or 4 (1) through stock's set path (app message 0x6e's handler FUN_0809fa50): the
   app's store, and the store handed on to the disk task's copy of the project, which is the one saved */
static void put(int which, unsigned id, int v)
{
    uint32_t ref[2] = {REF_TAG, which ? 0x340u : 0x330u};
    fw_set_param(APP, ref, (int)id, v, 0);
}

/* row 3 (which 0) or 4 (1): the four knobs, then the sixteen sends, all at their defaults, into an empty store */
static void defaults(uint8_t *st, int which)
{
    for (int k = 0; k < 4; k++)
        fw_store_add(st, knob_id[which][k], knob_def[which][k]);
    for (int q = 0; q < 16; q++)
        fw_store_add(st, send_id[q], 0);
}

/* Replaces stock's "this cell's type and its defaults" in the loader (bl FUN_08093f20 @0x08095986, for each <cell>
   with a type attribute, before its <params> are read: the writer gives rows 3 and 4 type="null"): the same, then FX3's
   or FX4's settings at their defaults, so the preset's values land on them. Row 3 comes first in a preset and also
   puts row 4 back to its defaults (stock never resets row 4: a preset without it must not keep the last project's).
   The loader fills the disk task's copy of the project (the disk object's + 0x2bc), which the app copies when it is
   done; the app's own rows are recognised too. Disk task. */
void fx34_type_b2(uint8_t *cell, const uint8_t *type)
{
    fw_type(cell, type);
    uint32_t c = (uint32_t)cell, disk = *(const volatile uint32_t *)(DISK_OBJ + DISK_DATA) + FX_ROWS;
    uint32_t app = 0x24020088u + 0x1840u + FX_ROWS;                     /* = APP_FX3 */
    if (c == app || c == disk) {
        defaults(cell, 0);
        *(volatile uint16_t *)(cell + REC_BYTES + ST_COUNT) = 0;
        defaults(cell + REC_BYTES, 1);
    } else if (c == app + REC_BYTES || c == disk + REC_BYTES)
        defaults(cell, 1);
}

/* ---- the block (J3 + J3_FX34) ---- */
struct bus {                                             /* stock's audio buffer, as FUN_0804da6c / FUN_0804db4c see it */
    uint32_t cap, len;
    float *l, *r;
    uint8_t silent, stereo;
    uint16_t _r;
};

struct fx34 {
    uint32_t magic;
    uint32_t mask;                                       /* bit q: pad q sends to FX3; bit 16 + q: to FX4 */
    float g[2][16];                                      /* the sends' gains (GUI writes, audio reads) */
    struct bus wet;                                      /* the two effects' wet, for stock's mix into Out 1 */
    int32_t n[2];                                        /* the frames in each effect's bus this block */
    uint8_t has[2];                                      /* a pad has sent to it this block */
    uint8_t run[2], tail[2];                             /* the effect is running; blocks of tail left to run */
    uint8_t page2, page_shown;                           /* GUI: the grid shows FX 3 / FX 4; as it was last set up */
    uint8_t _r[2];
    msg_fn next[2];                                      /* the grid's notify and message slots before ours */
    uint32_t vt[VT_SLOTS];                               /* the grid's vtable, ours */
    struct crush_state cs;
    float buf[2][2][FX34_MAXN];                          /* each effect's bus, L and R */
    struct flange_state fs;
};
#define FX34_MAGIC 0x34335846u                           /* "FX34" */
_Static_assert(sizeof(struct fx34) <= J3_FX34_BYTES, "j3.h gives FX3 / FX4 J3_FX34_BYTES");

static struct fx34 *state(void)
{
    uint8_t *j = j3_block_b2();
    if (!j)
        return 0;
    struct fx34 *f = (struct fx34 *)(j + J3_FX34);
    if (f->magic != FX34_MAGIC) {                        /* the block is zeroed at boot: the rest starts at 0 */
        for (int e = 0; e < 2; e++)
            f->run[e] = f->tail[e] = f->has[e] = 0;
        f->mask = 0;
        f->magic = FX34_MAGIC;
    }
    return f;
}

static int pad_index(const uint8_t *pad)
{
    uint32_t id = *(const uint32_t *)(pad + 0x18);       /* col | row << 8 | bank << 16 */
    uint32_t col = id & 0xffu, row = (id >> 8) & 0xffu;
    return (id >> 16) || col > 3 || row > 3 ? -1 : (int)(row * 4 + col);
}

/* the sends' gains, stock's law for FX 1 / FX 2: 10^(2 (x / 1000 - 1)), 0 at x <= 0 */
static float send_gain(int x)
{
    if (x <= 0)
        return 0.0f;
    float t = (float)(x > 1000 ? 1000 : x) * 0.006643856f - 6.643856f;   /* log2(10^(2 (x / 1000 - 1))) */
    int i = (int)t - (t < 0.0f);
    float fr = t - (float)i, p = 1.0f + fr * (0.6951786f + fr * (0.2261961f + fr * 0.0786253f));
    union { float f; uint32_t u; } v = {p};
    v.u += (uint32_t)i << 23;
    return v.f;
}

#define RCC_AHB4ENR (*(volatile uint32_t *)0x580244e0u)
#define PRISM_MEM (*(volatile uint32_t *)0x38800f70u)   /* master.c's block, as padshape.c j3_block_b2 finds it */
#define PRISM_CHECK (*(volatile uint32_t *)0x38800f74u)
#define PRISM_KEY 0x5052534du
#define MASTER_BYTES (0x56800u + 0x3e110u)
#define INS_OFFSET (0x56800u + 0xb000u)                  /* insert.c's bank: its magic, set[q].fx34 (insert.h) */
#define INS_MAGIC 0x494e5334u

/* insert.c insert_on: a pad that sends to FX3 / FX4 gets a mix buffer of its own, as one with an insert does (else its
   voices go straight into the output bus, and there is no mix to send). GUI task. */
static void own_buffers(uint32_t pads)
{
    if (!(RCC_AHB4ENR & (1u << 28)))
        return;
    uint32_t m = PRISM_MEM;
    if (m < 0xc0000000u || m >= 0xc4000000u - MASTER_BYTES || (m ^ PRISM_KEY) != PRISM_CHECK)
        return;
    if (*(volatile uint32_t *)(m + INS_OFFSET) == INS_MAGIC)
        for (unsigned q = 0; q < 16; q++)
            *(volatile uint8_t *)(m + INS_OFFSET + INS_FX34_AT(q)) = (uint8_t)(pads >> q & 1u);
}

static void effect(struct fx34 *f, int e, int n)
{
    float *l = f->buf[e][0], *r = f->buf[e][1];
    int quiet = !f->has[e] || f->n[e] != n;
    if (quiet && !f->tail[e]) {
        f->run[e] = 0;
        return;
    }
    if (quiet)
        for (int i = 0; i < n; i++)
            l[i] = r[i] = 0.0f;
    const uint8_t *st = (const uint8_t *)(e ? APP_FX4 : APP_FX3);
    if (!f->run[e]) {
        if (e)
            flanger_reset(&f->fs);
        else
            crusher_reset(&f->cs);
        f->run[e] = 1;
    }
    int32_t k[4];
    for (int i = 0; i < 4; i++)
        k[i] = get(st, knob_id[e][i], knob_def[e][i]);
    if (e)
        flanger_run(&f->fs, (const struct flange_knobs *)k, l, r, n);
    else
        crusher_run(&f->cs, (const struct crush_knobs *)k, l, r, n);
    /* the tail: until the wet has been silent (or nearly) for one block (the crusher) or for a whole delay line (the
       flanger: a short hit's echo can still be on its way behind a silent stretch of the line longer than a block) */
    int hold = e ? (FL_LINE + n - 1) / n + 1 : 1;
    hold = hold > 255 ? 255 : hold;
    if (quiet) {
        float peak = 0.0f;
        for (int i = 0; i < n; i++) {
            float a = l[i] < 0.0f ? -l[i] : l[i], c = r[i] < 0.0f ? -r[i] : r[i];
            peak = a > peak ? a : peak;
            peak = c > peak ? c : peak;
        }
        f->tail[e] = peak > (e ? 1.0e-6f : 0.0f) ? (uint8_t)hold : (uint8_t)(f->tail[e] - 1);
    } else
        f->tail[e] = (uint8_t)hold;
    if (f->wet.silent) {
        f->wet.l = l;
        f->wet.r = r;
        f->wet.silent = 0;
    } else
        for (int i = 0; i < n; i++) {
            f->wet.l[i] += l[i];
            f->wet.r[i] += r[i];
        }
}

/* once a block, after the reverb's return went into Out 1 (out1) */
static void block(struct fx34 *f, struct bus *out1)
{
    int n = out1 ? (int)(out1->len ? out1->len : out1->cap) : 0;
    f->wet.silent = 1;
    if (n > 0 && n <= FX34_MAXN) {
        effect(f, 0, n);
        effect(f, 1, n);
        if (!f->wet.silent) {
            f->wet.cap = FX34_MAXN;
            f->wet.len = (uint32_t)n;
            f->wet.stereo = 1;
            fw_mix(out1, &f->wet);
        }
    }
    f->has[0] = f->has[1] = 0;
}

/* the sends' gains and which pads send, from the two stores: GUI task, once a frame (the audio side only reads them;
   a word each) */
static void sends(struct fx34 *f)
{
    uint32_t mask = 0;
    for (int e = 0; e < 2; e++) {
        const uint8_t *st = (const uint8_t *)(e ? APP_FX4 : APP_FX3);
        for (int q = 0; q < 16; q++) {
            float g = send_gain(get(st, send_id[q], 0));
            f->g[e][q] = g;
            if (g > 0.0f)
                mask |= 1u << (16 * e + q);
        }
    }
    f->mask = mask;
    own_buffers((mask | mask >> 16) & 0xffffu);
}

__attribute__((optimize("O2"))) static void zero(float *l, float *r, int n)
{
    for (int i = 0; i < n; i++)
        l[i] = r[i] = 0.0f;
}

/* a pad's mix into the two effects' buses at their gains (one pass; a gain of 0 skips its bus) */
__attribute__((optimize("O2"))) static void send_mix(struct fx34 *f, const float *sl, const float *sr, int n, float g0,
                                                     float g1)
{
    float *al = f->buf[0][0], *ar = f->buf[0][1], *bl = f->buf[1][0], *br = f->buf[1][1];
    if (g0 > 0.0f && g1 > 0.0f)
        for (int i = 0; i < n; i++) {
            float x = sl[i], y = sr[i];
            al[i] += g0 * x;
            ar[i] += g0 * y;
            bl[i] += g1 * x;
            br[i] += g1 * y;
        }
    else {
        float g = g0 > 0.0f ? g0 : g1;
        float *l = g0 > 0.0f ? al : bl, *r = g0 > 0.0f ? ar : br;
        for (int i = 0; i < n; i++) {
            l[i] += g * sl[i];
            r[i] += g * sr[i];
        }
    }
}

float fxs_mod34(const uint8_t *pad, unsigned b, float g, int class_b);   /* fxsend.c */

/* Stock's "bus += bus" (FUN_0804da6c) at three kinds of site, through the dispatcher (rename_thunk.S fx34_mix):
   a pad's mix into its output bus (meter.c's thunk: tag = the pad), and the delay's / reverb's return into Out 1
   (fxout.c fxret_mix: tag 1 / 2, out1 = Out 1's bus). Audio task. */
void fx34_mix_b2(void *dst, void *src, uint32_t tag, struct bus *out1)
{
    fw_mix(dst, src);
    struct fx34 *f = state();
    if (!f)
        return;
    if (tag >= 0x20000000u) {
        int q = pad_index((const uint8_t *)tag);
        if (q < 0 || !(f->mask & (0x10001u << q)))
            return;
        const struct bus *b = (const struct bus *)src;
        int n = (int)(b->len ? b->len : b->cap);
        if (b->silent || n <= 0 || n > FX34_MAXN)
            return;
        const float *sl = b->l, *sr = b->stereo ? b->r : b->l;
        float g0 = f->g[0][q], g1 = f->g[1][q];
        /* their LFO slots (fxsend.c); the call site tells a Clip / Slicer pad (@0x08068c0e) from a Sample / Multi one */
        int cls = (uint32_t)__builtin_return_address(0) > 0x08060000u;
        if (g0 > 0.0f)
            g0 = fxs_mod34((const uint8_t *)tag, (unsigned)q * 2u, g0, cls);
        if (g1 > 0.0f)
            g1 = fxs_mod34((const uint8_t *)tag, (unsigned)q * 2u + 1u, g1, cls);
        if (!(g0 > 0.0f) && !(g1 > 0.0f))
            return;
        for (int e = 0; e < 2; e++)                      /* a bus nothing went into yet this block starts at 0 */
            if ((e ? g1 : g0) > 0.0f && (!f->has[e] || f->n[e] != n)) {
                zero(f->buf[e][0], f->buf[e][1], n);
                f->has[e] = 1;
                f->n[e] = n;
            }
        send_mix(f, sl, sr, n, g0 > 0.0f ? g0 : 0.0f, g1 > 0.0f ? g1 : 0.0f);
    } else if (tag == 2)
        block(f, out1);
}

/* ---- the page (GUI task) ---- */
static uint8_t *grid(void)
{
    uint8_t *gui = GUI_PTR;
    return gui ? gui + GRID : 0;
}

/* the pad cell's markers, and the bars and knobs when it is the picked pad, for FX 3 / FX 4 */
static void cell_show(uint8_t *v, unsigned ref)
{
    unsigned row = (ref >> 4) & 0xfu, col = ref & 0xfu;
    if (row > 3 || col > 3)
        return;
    unsigned q = row * 4 + col;
    int a = get((const uint8_t *)APP_FX3, send_id[q], 0), b = get((const uint8_t *)APP_FX4, send_id[q], 0);
    uint8_t *btn = v + G_CELLS + row * 0x680u + col * 0x1a0u;
    fw_mark1(btn, a != 0);
    fw_mark2(btn, b != 0);
    if (*(uint16_t *)(v + G_PICK) == ref && v[G_PICKED]) {
        fw_bar(v + G_BAR1, P_FX1, a);
        fw_bar(v + G_BAR2, P_FX2, b);
        fw_knob(v + G_KNOB1, a);
        fw_knob(v + G_KNOB2, b);
    }
}

static void refresh(uint8_t *v, int page2)
{
    uint32_t ref[2] = {REF_TAG, 0};
    for (unsigned r = 0; r < 4; r++)
        for (unsigned c = 0; c < 4; c++) {
            ref[1] = r << 4 | c;
            fw_cell_refresh(v, ref);                     /* stock's: the name, FX 1 / FX 2 */
            if (page2)
                cell_show(v, r << 4 | c);
        }
}

static void page_setup(struct fx34 *f, uint8_t *v)
{
    int p = f->page2;
    fw_btn_label(v + G_FXBTN1, p ? "FX 3" : "FX 1");
    fw_btn_label(v + G_FXBTN2, p ? "FX 4" : "FX 2");
    *(uint16_t *)(v + G_FXBTN1 + B_ID) = p ? 0x330 : 0x300;
    *(uint16_t *)(v + G_FXBTN2 + B_ID) = p ? 0x340 : 0x310;
    unsigned sel = *(uint16_t *)(v + G_SEL);
    fw_highlight(v + G_FXBTN1, sel == (p ? 0x330u : 0x300u));
    fw_highlight(v + G_FXBTN2, sel == (p ? 0x340u : 0x310u));
    f->page_shown = (uint8_t)p;
    refresh(v, p);
}

/* the grid's notify slot: a knob's new value (0x3c / 0x3d, from the knob objects: the send's id at + 0x10, its value
   at + 0xc) goes to FX 3 / FX 4 on page 2; a pad picked shows its FX 3 / FX 4 sends */
static int grid_notify(uint8_t *v, const uint16_t *m)
{
    struct fx34 *f = state();
    if (!f || !f->next[0])
        return 0;
    if (f->page2 && (m[0] == 0x3c || m[0] == 0x3d)) {
        if (!v[G_PICKED])
            return 0;
        unsigned ref = *(const uint16_t *)(v + G_PICK), row = (ref >> 4) & 0xfu, col = ref & 0xfu;
        int id = *(const int32_t *)(m + 8), val = *(const int32_t *)(m + 6);
        if (row > 3 || col > 3 || (id != P_FX1 && id != P_FX2))
            return 0;
        val = val < 0 ? 0 : val > 1000 ? 1000 : val;
        put(id != P_FX1, send_id[row * 4 + col], val);
        cell_show(v, ref);
        return 0;
    }
    int r = f->next[0](v, m);
    if (f->page2 && m[0] == 3 && v[G_PICKED])
        cell_show(v, *(const uint16_t *)(v + G_PICK));
    return r;
}

/* the grid's message slot: after stock's refresh (0x66 one pad, 0x67 all), page 2's values on top */
static int grid_msg(uint8_t *v, const uint16_t *m)
{
    struct fx34 *f = state();
    if (!f || !f->next[1])
        return 0;
    int r = f->next[1](v, m);
    if (f->page2 && m[0] == 0x67)
        refresh(v, 1);
    else if (f->page2 && m[0] == 0x66 && !(m[4] & 0x1f00u))
        cell_show(v, m[4]);
    return r;
}

/* fxsend.c: the "..." open FX 3 / FX 4's targets while the grid shows them */
int fx34_page2(void)
{
    struct fx34 *f = state();
    return f && f->page2;
}

/* fxsend.c (GUI task): a CC moved pad q's FX 3 (fx4 0) / FX 4 (1) send to v: stock's set path, the grid with it */
void fx34_send_set(unsigned q, unsigned fx4, int v)
{
    put((int)fx4, send_id[q & 15u], v);
    struct fx34 *f = state();
    uint8_t *g = grid();
    if (f && g && f->page2)
        cell_show(g, (q >> 2 & 3u) << 4 | (q & 3u));
}

/* The FX button's next screen (for its hook): FX 1 / FX 2 -> FX 3 / FX 4 -> XY -> EQ -> FX 1 / FX 2; from any other
   screen FX 1 / FX 2. GUI task. */
int fx34_next(int now)
{
    struct fx34 *f = state();
    uint8_t *v = grid();
    if (!f || !v) {
        return now == SCR_GRID ? SCR_XY : now == SCR_XY ? SCR_EQ : SCR_GRID;
    }
    int next;
    if (now == SCR_GRID && !f->page2) {
        f->page2 = 1;
        next = SCR_GRID;
    } else {
        f->page2 = 0;
        next = now == SCR_GRID ? SCR_XY : now == SCR_XY ? SCR_EQ : SCR_GRID;
    }
    if (f->page2 != f->page_shown)
        page_setup(f, v);
    return next;
}

static uint8_t *gui_view(void)
{
    uint8_t *gui = GUI_PTR;
    return gui ? *(uint8_t **)(gui + GUI_VIEW) : 0;
}

/* stock's knob screen (0x23, vtable 0x080f07bc) on row 3 / 4 heads the page with the cell's type name, "NULL": the
   effect's name instead (after every build: the text is compared first, so a frame costs a compare) */
#define KNOBS_VT   0x080f07bcu
#define KNOBS_CELL 0x367c                                /* the cell shown (fxout.c fxout_open) */
#define KNOBS_HEAD 0x3ac                                 /* the header label; its text at + 0x65 (master.c) */
static void knob_header(uint8_t *view)
{
    if (APP[APP_SCREEN] != 0x23 || !view || *(uint32_t *)view != KNOBS_VT)
        return;
    unsigned cell = *(const uint16_t *)(view + KNOBS_CELL);
    if (cell != 0x330 && cell != 0x340)
        return;
    const char *want = cell == 0x330 ? "CRUSHER" : "FLANGER", *now = (const char *)(view + KNOBS_HEAD + 0x65);
    int i = 0;
    while (want[i] && now[i] == want[i])
        i++;
    if (want[i] || now[i])
        fw_label(view + KNOBS_HEAD, want);
}

/* once a GUI frame (wavetable_b2.c wt_poll_b2) */
void fx34_frame(void)
{
    struct fx34 *f = state();
    uint8_t *v = grid();
    if (!f || !v)
        return;
    uint32_t *vt = *(uint32_t **)v;
    if (vt != f->vt && (uint32_t)vt >= 0x08000000u && (uint32_t)vt < 0x08200000u) {
        for (int i = 0; i < VT_SLOTS; i++)
            f->vt[i] = vt[i];
        f->next[0] = (msg_fn)vt[VT_NOTIFY];
        f->next[1] = (msg_fn)vt[VT_MSG];
        f->vt[VT_NOTIFY] = (uint32_t)grid_notify;
        f->vt[VT_MSG] = (uint32_t)grid_msg;
        *(uint32_t **)v = f->vt;
    }
    /* stock's resets of row 3 (the loader @0x08096bee, New @0x08092d72, the app's @0x0809e408) leave it empty, and a
       boot with no project has both empty: the defaults, row 4's too (a reset of row 3 is a new project) */
    uint8_t *r3 = (uint8_t *)APP_FX3, *r4 = (uint8_t *)APP_FX4;
    if (*(volatile uint16_t *)(r3 + ST_COUNT) == 0) {
        defaults(r3, 0);
        *(volatile uint16_t *)(r4 + ST_COUNT) = 0;
    }
    if (*(volatile uint16_t *)(r4 + ST_COUNT) == 0)
        defaults(r4, 1);
    sends(f);
    knob_header(gui_view());
    if (f->page2 && APP[APP_SCREEN] != SCR_GRID && APP[APP_SCREEN] != 0x23 && APP[APP_SCREEN] != 0x13)
        f->page2 = 0;                                    /* left for another screen (not the FX 3 / FX 4 knobs or MOD) */
    if (f->page2 != f->page_shown)
        page_setup(f, v);
}
