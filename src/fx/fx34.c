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
 * send mix FUN_0804db4c, as for FX 1 / FX 2: 10^(2 (x / 1000 - 1)), a send at 0 not mixed unless an LFO / SEQ slot
 * opens it, 2.7). Once a block, at the reverb's return into Out 1 (@0x08053516, fxout.c fxret_mix), each effect with
 * input or a tail still sounding runs on its bus in place and the wet is added into Out 1 (stock FUN_0804da6c), before the master EQ, the Master FX, the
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
#include "fx/fx34.h"
#include "fx/hicut.h"
#include "insert/insert.h"
#include "core/j3.h"
#include "pads/padshape.h"
#include "eqx/eqx.h"
#include "fx/fxedit.h"
#include "macro/macro.h"
#include "scripts/scr.h"
#include "stepmod/stepmod.h"
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wunused-const-variable"
#include "fx/fxout_coef.inc"                                /* the FX OUT page's Low Cut: its 48 kHz biquads (fxout.c) */
#pragma GCC diagnostic pop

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
#define ST_SLOTS  0x14                                    /* ... and of its MOD slots */
#define ST_CAP     0x0c
#define GUI_PTR    (*(uint8_t *volatile *)0x24002e6cu)
#define GUI_VIEW   0x2b4
#define GUI_TOUCHES 0x214                                /* the fingers on the screen (s16; FUN_0808b050) */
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
#define BAR_H      0x10u                                 /* ... its height, and its fill's (FUN_080c2040) */
#define BAR_FILL   0x50u
#define BAR_TOUCH  0x3cu                                 /* ... a finger is on it (set after its first value, FUN_080c1f18) */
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
/* the OUT page (fxout.c's ids and page, the delay's / reverb's; the same four knobs here): Level -12 .. +12 dB, Low Cut
   Off / 30 .. 600 Hz, Output Out 1 / 2 / 3, Hi Cut (hicut.h) 500 Hz .. 12 kHz / Off; here at 0 dB, Off, Out 1, Off = how
   FX3 / FX4 came back before the page */
#define P_OUT_LEVEL 0x149
#define P_OUT_CUT   0x14a
#define P_OUT_DEST  0x148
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

/* 2.5: get() with the entry's position remembered in *at, for the audio task's reads of the FX cells' knobs (seven an
   effect a block, each a walk of the store from the top). The value is still read live every time; only the position
   is remembered, and it is checked (the entry there must carry the id) before it is trusted, so a stale one costs the
   walk, never a wrong value (as filter_dsp.c pad_setting). */
static int get_at(const uint8_t *st, unsigned id, int def, uint8_t *at)
{
    unsigned n = *(const volatile uint16_t *)(st + ST_COUNT), cap = *(const volatile uint16_t *)(st + ST_CAP);
    const uint8_t *e = *(const uint8_t *const volatile *)(st + ST_ENTRIES);
    if (!e || n > cap)
        return def;
    unsigned i = *at;
    if (i < n && *(const uint16_t *)(e + i * 8) == id)
        return *(const volatile int32_t *)(e + i * 8 + 4);
    for (i = 0; i < n; i++)
        if (*(const uint16_t *)(e + i * 8) == id) {
            *at = (uint8_t)(i < 255 ? i : 255);
            return *(const volatile int32_t *)(e + i * 8 + 4);
        }
    return def;
}

/* GUI task: set id in row 3 (which 0) or 4 (1) through stock's set path (app message 0x6e's handler FUN_0809fa50): the
   app's store, and the store handed on to the disk task's copy of the project, which is the one saved */
static void put(int which, unsigned id, int v)
{
    uint32_t ref[2] = {REF_TAG, which ? 0x340u : 0x330u};
    fw_set_param(APP, ref, (int)id, v, 0);
}

/* row 3 (which 0) or 4 (1): the four knobs, then the sixteen sends, then the OUT page's four, all at their defaults,
   into an empty store */
static void defaults(uint8_t *st, int which)
{
    for (int k = 0; k < 4; k++)
        fw_store_add(st, knob_id[which][k], knob_def[which][k]);
    for (int q = 0; q < 16; q++)
        fw_store_add(st, send_id[q], 0);
    fw_store_add(st, P_OUT_LEVEL, 0);
    fw_store_add(st, P_OUT_CUT, 0);
    fw_store_add(st, P_OUT_DEST, 0);
    fw_store_add(st, P_HICUT, HICUT_OFF);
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
        *(volatile uint16_t *)(cell + REC_BYTES + ST_SLOTS) = 0;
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
    uint8_t page2, shown;                                /* GUI: the grid shows FX 3 / FX 4; bit 0: as it was last set up,
                                                            bits 1..7: the frames of the grid since (bars_again), 0: done.
                                                            Read as one: both 0, nothing to do in a frame */
    uint32_t open12;                                     /* 2.7 (the two spare bytes and the padding after them): bit
                                                            pad x 2 + send: an FX 1 / FX 2 send its LFO / SEQ slots (or
                                                            its LIVE REC take) can open at fader 0 (fxsend.c
                                                            fxs_open_mask); its pad has mask's
                                                            bit q too. GUI writes */
    msg_fn next[2];                                      /* the grid's notify and message slots before ours */
    uint32_t vt[VT_SLOTS];                               /* the grid's vtable, ours */
    struct bus *to;                                      /* where the wet in `wet` goes (Out 1, 2 or 3's bus) */
    float og[2];                                         /* OUT: the gain each effect ended its last block at */
    int32_t ocut[2];                                     /* ... the Low Cut its filter state belongs to */
    float oz[2][4];                                      /* ... the filter state: L z1, z2, R z1, z2 */
    float hz[2][5];                                      /* ... its Hi Cut's: L z1, z2, R z1, z2, the tag (fx2_room.c) */
    struct crush_state cs;
    struct flange_state fs;
    uint8_t at[2][7];                                    /* 2.5: where each knob read by effect() sits in its store */
    uint8_t held;                                        /* 2.10 (padding before): GUI: bit send: a finger was on its bar
                                                            as the page changed */
    uint32_t open34;                                     /* 2.7: the same for FX 3 / FX 4 (bit pad x 2 + send); its mask
                                                            bit too. GUI writes */
};                                                       /* (the rest of J3_FX34_BYTES: 4 KB spare since the buses left) */
/* 2.5: each effect's bus, L and R, in DTCM (fx34.h); up to 2.4 here in the J3 block (SDRAM): the same code and floats */
#define BUS(e, c) ((float *)FX34_BUS + ((e) * 2 + (c)) * FX34_MAXN)
_Static_assert(__builtin_offsetof(struct fx34, g) == J3_FX34_G - J3_FX34, "liverec_eng.c reads the sends' gains there");
_Static_assert(FX34_BUS + FX34_BUS_BYTES == EQX_BASE, "the buses end where eqx.h's block starts");
_Static_assert(FX34_BUS == 0x20000000u + FX34_POOL_END, "the buses start where stock's DTCM pool now ends");
_Static_assert(__builtin_offsetof(struct fx34, run) == 166 && __builtin_offsetof(struct fx34, open12) == 172
               && __builtin_offsetof(struct fx34, next) == 176, "2.7's open12 takes the spare bytes only");
#define FX34_MAGIC 0x34335846u                           /* "FX34" */
_Static_assert(sizeof(struct fx34) <= J3_FX34_BYTES - J3_EUCLID_BYTES - J3_RTUI_BYTES,
               "j3.h gives FX3 / FX4 J3_FX34_BYTES, euclid.c its last J3_EUCLID_BYTES, stepmod.c the J3_RTUI_BYTES below them");
_Static_assert(sizeof(struct fx34) <= J3_WTMEMO - J3_FX34, "FX3 / FX4 end before the Wavetable levels kept, the sends' extra SEQ states, the FX edit steps' state, the Wavetable rows' live state, LIVE REC's and the ratchets' pending hits (j3.h)");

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
        f->open12 = f->open34 = 0;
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

/* 2^t for |t| < 8, to ~1e-4: the whole part by the exponent bits, the fraction by a cubic */
static float exp2_(float t)
{
    int i = (int)t - (t < 0.0f);
    float fr = t - (float)i, p = 1.0f + fr * (0.6951786f + fr * (0.2261961f + fr * 0.0786253f));
    union { float f; uint32_t u; } v = {p};
    v.u += (uint32_t)i << 23;
    return v.f;
}

/* the sends' gains, stock's law for FX 1 / FX 2: 10^(2 (x / 1000 - 1)), 0 at x <= 0 (inline: sends() and
   fx34_send_gain each their own copy, the same operations) */
static inline __attribute__((always_inline)) float send_gain(int x)
{
    if (x <= 0)
        return 0.0f;
    if (x > 1000)
        x = 1000;
    __asm__("" : "+r"(x));   /* (above 1000 the fused operation of every other x, never a constant folded without it) */
    return exp2_((float)x * 0.006643856f - 6.643856f);   /* log2(10^(2 (x / 1000 - 1))) */
}

#define RCC_AHB4ENR (*(volatile uint32_t *)0x580244e0u)
#define PRISM_MEM (*(volatile uint32_t *)0x38800f70u)   /* master.c's block, as padshape.c j3_block_b2 finds it */
#define PRISM_CHECK (*(volatile uint32_t *)0x38800f74u)
#define PRISM_KEY 0x5052534du
#define MASTER_BYTES (0x56800u + 0x3e110u)
#define INS_OFFSET (0x56800u + 0xb000u)                  /* insert.c's bank: its magic (INS_MAGIC), set[q].fx34 (insert.h) */

/* insert.c insert_on: a pad that sends to FX3 / FX4 gets a mix buffer of its own, as one with an insert does (else its
   voices go straight into the output bus, and there is no mix to send). GUI task. */
__attribute__((optimize("O2"))) static void own_buffers(uint32_t pads)
{
    if (!(RCC_AHB4ENR & (1u << 28)))
        return;
    uint32_t m = PRISM_MEM;
    if (m < 0xc0000000u || m >= 0xc4000000u - MASTER_BYTES || (m ^ PRISM_KEY) != PRISM_CHECK)
        return;
    if (*(volatile uint32_t *)(m + INS_OFFSET) == INS_MAGIC)
#pragma GCC unroll 16
        for (unsigned q = 0; q < 16; q++)
            *(volatile uint8_t *)(m + INS_OFFSET + INS_FX34_AT(q)) = (uint8_t)(pads >> q & 1u);
}

/* MIDI CC slots on the four knobs (the cell's mod slots: its store + 0x10, the count at + 0x14; ccvis.c's struct slot):
   the knob the effect plays, as fx34.h FX34_MOD_TARGETS says. Stock's sum for an FX cell (the Delay's, the Reverb's)
   reads a CC slot's 0..1 copy (stock's CC table, *0x240445d0 + 0x2b4: per channel, CC 0..119), so this does; with no
   slot, two loads. 2.12: a macro's value as well (macro.h), 2.13: a script's (scr.h) and a MOD SEQ's (seqsrc.c follows it).
   An LFO slot moves nothing, as on the Delay / Reverb (stock never adds one to their sums: test_fx34.py). Audio task (a
   reader, as get()).
   with_calls: 0 in effect(), which must not pay for a call that is only made for a script or a MOD SEQ: the first slot of
   one goes to mods_with_calls, which does the whole sum. */
struct slot {
    int32_t amount;
    uint16_t src, dest, n, pad;
};
#define MIDI_OBJ (*(const uint8_t *const volatile *)0x240445d0u)
#define MOD_RANGE(id, lo, hi) {lo, hi},
static const int16_t mod_range[8][2] = {FX34_MOD_TARGETS(MOD_RANGE)};
const float *seqsrc_fx_value(unsigned row, unsigned target, unsigned slot);   /* seqsrc.c */
static void mods_with_calls(const uint8_t *st, int e, int32_t *k);
static inline __attribute__((always_inline)) void mods(const uint8_t *st, int e, int32_t *k, const int with_calls)
{
    const struct slot *sl = *(const struct slot *const volatile *)(st + 0x10);
    unsigned n = *(const volatile uint16_t *)(st + 0x14);
    const uint8_t *midi = MIDI_OBJ;
    if (!sl || !n || n > 64 || !midi)
        return;
    float sum[4];                                        /* (no initialiser: bank 2 calls no memset) */
    for (unsigned q = 0; q < 4; q++)
        sum[q] = 0.0f;
    unsigned any = 0;
    for (unsigned i = 0; i < n; i++) {
        unsigned src = sl[i].src, q = (unsigned)sl[i].dest - knob_id[e][0];
        const volatile float *at;
        if (q > 3)
            continue;
        if (src & 0x8000u) {
            const unsigned cc = src & 0x7fu;
            if (cc > 0x77u)
                continue;
            const uint8_t *t = *(const uint8_t *const volatile *)(midi + 0x2b4u + ((src >> 5) & 0x3cu));
            if (!t)
                continue;
            at = (const volatile float *)(t + cc * 8u + 4u);
        } else if (MAC_IS_SRC(src))
            at = &MAC_VALUE(ENGINE_NOW, MAC_OF(src));
        else if (!SCR_IS_SRC(src) && !STEPMOD_IS_SRC(src))
            continue;
        else if (!with_calls) {
            mods_with_calls(st, e, k);
            return;
        } else {
            at = SCR_IS_SRC(src) ? scr_value(src, SCR_ALL) : seqsrc_fx_value(3u + (unsigned)e, sl[i].dest, sl[i].n);
            if (!at)
                continue;
        }
        sum[q] += (float)sl[i].amount * 0.001f * *at;
        any |= 1u << q;
    }
    for (unsigned q = 0; q < 4; q++)
        if (any >> q & 1u) {
            float lo = mod_range[4 * e + q][0], hi = mod_range[4 * e + q][1], h = (float)k[q] + (hi - lo) * sum[q];
            h = h < lo ? lo : h > hi ? hi : h;
            k[q] = (int32_t)(h < 0.0f ? h - 0.5f : h + 0.5f);
        }
}

static __attribute__((noinline)) void mods_with_calls(const uint8_t *st, int e, int32_t *k)
{
    mods(st, e, k, 1);
}

/* the four knobs of FX 3 (e 0) or FX 4 as the effect plays them now, from their settings k: ccvis.c's grey needles (GUI task) */
void fx34_heard(const uint8_t *st, int e, int32_t *k)
{
    mods_with_calls(st, e, k);
}

/* the OUT page on an effect's wet, in place, as fxout.c's fxout_run on the delay's (48 kHz): the Low Cut, then the
   Level ramped from the last block's gain; returns the bus it goes into (Out 2 / 3: the bus table's 1 / 2) */
typedef struct bus *(*busget_fn)(void *bufs, int ch);
#define fw_bus ((busget_fn)FN(0x0805f37c))
static struct bus *out_stage(struct fx34 *f, int e, const uint8_t *st, float *l, float *r, int n, void *bufs,
                             struct bus *out1)
{
    int mdb = get_at(st, P_OUT_LEVEL, 0, &f->at[e][4]), cut = get_at(st, P_OUT_CUT, 0, &f->at[e][5]);
    int dest = get_at(st, P_OUT_DEST, 0, &f->at[e][6]);
    mdb = mdb < -12000 ? -12000 : mdb > 12000 ? 12000 : mdb;
    float g1 = mdb ? exp2_((float)mdb * 1.66096405e-4f) : 1.0f, g0 = f->og[e];   /* 10^(dB / 20) */
    if (!(g0 > 0.0f && g0 < 8.0f))                       /* the effect's first block (and catches a NaN) */
        g0 = g1;
    f->og[e] = g1;
    if (cut < 0 || cut > FXOUT_CUTS)
        cut = 0;
    float *z = f->oz[e];
    if (cut != f->ocut[e]) {                             /* on or off: from rest; another cut-off keeps the state */
        if (!cut || !f->ocut[e])
            z[0] = z[1] = z[2] = z[3] = 0.0f;
        f->ocut[e] = cut;
    }
    if (cut) {
        const float *c = fxout_coef[0][cut - 1];
        float b0 = c[0], b1 = c[1], b2 = c[2], a1 = c[3], a2 = c[4];
        float lz1 = z[0], lz2 = z[1], rz1 = z[2], rz2 = z[3];
        for (int i = 0; i < n; i++) {
            float x = l[i], y = b0 * x + lz1;
            lz1 = b1 * x - a1 * y + lz2;
            lz2 = b2 * x - a2 * y;
            l[i] = y;
            x = r[i];
            y = b0 * x + rz1;
            rz1 = b1 * x - a1 * y + rz2;
            rz2 = b2 * x - a2 * y;
            r[i] = y;
        }
        z[0] = lz1;
        z[1] = lz2;
        z[2] = rz1;
        z[3] = rz2;
    }
    if (g0 != 1.0f || g1 != 1.0f) {
        float g = g0, dg = (g1 - g0) / (float)n;
        for (int i = 0; i < n; i++) {
            g += dg;
            l[i] *= g;
            r[i] *= g;
        }
    }
    struct bus *to = (dest == 1 || dest == 2) && bufs ? fw_bus(bufs, dest) : 0;
    return to ? to : out1;
}

/* the wet gathered so far into its bus (stock's "bus += bus") */
static void flush(struct fx34 *f, int n)
{
    if (f->wet.silent)
        return;
    f->wet.cap = FX34_MAXN;
    f->wet.len = (uint32_t)n;
    f->wet.stereo = 1;
    fw_mix(f->to, &f->wet);
    f->wet.silent = 1;
}

static void effect(struct fx34 *f, int e, int n, void *bufs, struct bus *out1)
{
    float *l = BUS(e, 0), *r = BUS(e, 1);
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
        f->ocut[e] = 0;                                  /* the OUT page's filter from rest, its Level from its own */
        f->og[e] = 0.0f;
        for (int i = 0; i < 5; i++)
            f->hz[e][i] = 0.0f;                          /* its Hi Cut from rest too (hicut_wet48) */
    }
    int32_t k[4];
    for (int i = 0; i < 4; i++)
        k[i] = get_at(st, knob_id[e][i], knob_def[e][i], &f->at[e][i]);
    mods(st, e, k, 0);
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
    struct bus *to = out_stage(f, e, st, l, r, n, bufs, out1);
    hicut_wet48(st, l, r, n, f->hz[e]);                  /* the Hi Cut, after the Level (as the delay's) */
    if (f->to != to)                                     /* FX3 and FX4 to different outputs: one mix each */
        flush(f, n);
    if (f->wet.silent) {
        f->wet.l = l;
        f->wet.r = r;
        f->wet.silent = 0;
        f->to = to;
    } else
        for (int i = 0; i < n; i++) {
            f->wet.l[i] += l[i];
            f->wet.r[i] += r[i];
        }
}

/* once a block, after the reverb's return went in (bufs: the engine's bus table; Out 1 is its bus 0) */
static void block(struct fx34 *f, void *bufs)
{
    struct bus *out1 = bufs ? fw_bus(bufs, 0) : 0;
    int n = out1 ? (int)(out1->len ? out1->len : out1->cap) : 0;
    f->wet.silent = 1;
    if (n > 0 && n <= FX34_MAXN) {
        effect(f, 0, n, bufs, out1);
        effect(f, 1, n, bufs, out1);
        flush(f, n);
    }
    f->has[0] = f->has[1] = 0;
}

/* the sends' gains and which pads send, from the two stores: GUI task, once a frame (the audio side only reads them;
   a word each) */
uint64_t fxs_open_mask(const uint8_t *j3);   /* fxsend.c: FX 1 / FX 2's | FX 3 / FX 4's << 32 */
/* one effect's row (st: its store) into its 16 gains g (each written once: the audio task reads them meanwhile), and the
   pads that send to it: ONE walk of the store, each id's first entry as get() gives it, an id the store does not hold 0.
   The sixteen sends sit together, as defaults() lays them out: from the store's first send entry on they are taken four
   at a time (row4: the four ids checked, four settings of 0 told at once), and whatever comes out of that order goes on
   in the walk. 2.7: no 16-word list cleared, filled and walked again (about 870 instructions a frame less) */
static inline __attribute__((always_inline)) float one_send(int x, uint32_t *on, uint32_t bit)
{
    if (x <= 0)
        return 0.0f;
    float v = send_gain(x);
    if (v > 0.0f)
        *on |= bit;
    return v;
}
/* entries e[0..3] if they are ids id .. id + 3, sends q .. q + 3 (none seen yet): taken; else 0 */
static inline __attribute__((always_inline)) int row4(volatile float *g, const uint32_t *e, unsigned id, unsigned q,
                                                      uint32_t *on)
{
    if ((uint16_t)((e[0] - id) | (e[2] - id - 1u) | (e[4] - id - 2u) | (e[6] - id - 3u)))
        return 0;
    if (!(e[1] | e[3] | e[5] | e[7])) {
        g[q] = 0.0f;
        g[q + 1u] = 0.0f;
        g[q + 2u] = 0.0f;
        g[q + 3u] = 0.0f;
        return 1;
    }
#pragma GCC unroll 1
    for (unsigned k = 0; k < 4u; k++)
        g[q + k] = one_send((int)e[2u * k + 1u], on, 1u << (q + k));
    return 1;
}
static inline __attribute__((always_inline)) uint32_t sends_row(volatile float *g, const uint8_t *st)
{
    uint32_t seen = 0, on = 0;
    unsigned n = *(const volatile uint16_t *)(st + ST_COUNT), cap = *(const volatile uint16_t *)(st + ST_CAP);
    const uint8_t *en = *(const uint8_t *const volatile *)(st + ST_ENTRIES);
    if (en && n <= cap)
        for (const uint8_t *end = en + 8u * n; en != end; en += 8) {
            unsigned q = *(const uint16_t *)en - 0x150u;   /* send_id[0..11] */
            if (q >= 12u) {
                q -= 0x177u - 0x150u - 12u;              /* send_id[12..15]: 0x177.. */
                if (q - 12u >= 4u)
                    continue;
            }
            if (q == 0 && !seen && (unsigned)(end - en) >= 16u * 8u) {
                const uint32_t *e = (const uint32_t *)en;
                unsigned k = !row4(g, e, 0x150u, 0, &on) ? 0u : !row4(g, e + 8, 0x154u, 4, &on) ? 4u
                             : !row4(g, e + 16, 0x158u, 8, &on) ? 8u : !row4(g, e + 24, 0x177u, 12, &on) ? 12u : 16u;
                if (k == 16u)
                    return on;
                if (k) {
                    seen = (1u << k) - 1u;
                    en += 8u * k - 8u;
                    continue;
                }
            }
            uint32_t bit = 1u << q;
            if (seen & bit)
                continue;
            seen |= bit;
            g[q] = one_send(*(const volatile int32_t *)(en + 4), &on, bit);
            if (seen == 0xffffu)
                return on;
        }
    for (uint32_t m = ~seen & 0xffffu; m; m &= m - 1u)
        g[__builtin_ctz(m)] = 0.0f;
    return on;
}
/* bits 0, 2, 4 .. 30 of x -> bits 0 .. 15 */
static inline __attribute__((always_inline)) uint32_t even_bits(uint32_t x)
{
    x &= 0x55555555u;
    x = (x | x >> 1) & 0x33333333u;
    x = (x | x >> 2) & 0x0f0f0f0fu;
    x = (x | x >> 4) & 0x00ff00ffu;
    return (x | x >> 8) & 0xffffu;
}
static inline __attribute__((always_inline)) void sends(struct fx34 *f)   /* (in fx34_frame's own code: test_sendabs.py) */
{
    uint32_t mask = 0;
    for (unsigned e = 0; e < 2; e++)
        mask |= sends_row(f->g[e], (const uint8_t *)APP_FX3 + e * REC_BYTES) << (16u * e);
    /* 2.7: a send at fader 0 that its LFO / SEQ slots can open (fxsend.c fxs_open_mask: no LIVE REC slot, and a slot
       that can push it above 0), or whose LIVE REC take can play, is mixed too: FX 3 / FX 4 here (fxs_mod34, open34), FX 1 / FX 2 by fxsend.c fxs_open12
       from the pad's output mix (open12); both need the pad's own mix buffer. Any other pad keeps 2.6's path. */
    const uint8_t *j3 = (const uint8_t *)f - J3_FX34;
    const uint32_t *fm = (const uint32_t *)(j3 + J3_FXS);   /* (written by read_pad, in this task too) */
    __asm__("" : "+r"(fm));                              /* one base register for the four words */
    uint32_t o12 = 0, o34 = 0;
    if (fm[J3_FXS_LFO / 4] | fm[J3_FXS_SEQ / 4] | fm[J3_FXS_LFO34 / 4] | fm[J3_FXS_SEQ34 / 4]) {
        uint64_t o = fxs_open_mask(j3);
        o12 = (uint32_t)o;
        o34 = (uint32_t)(o >> 32);
        if (o34)                                     /* bit pad x 2 + send -> bit send x 16 + pad */
            mask |= even_bits(o34) | even_bits(o34 >> 1) << 16;
        if (o12)                                     /* (its FX 3 gain stays as it is: 0 unless the fader is up) */
            mask |= even_bits(o12 | o12 >> 1);
    }
    f->open12 = o12;
    f->open34 = o34;
    f->mask = mask;
    own_buffers((mask | mask >> 16) & 0xffffu);
}

__attribute__((optimize("O2"))) static void zero(float *l, float *r, int n)
{
    for (int i = 0; i < n; i++)
        l[i] = r[i] = 0.0f;
}

/* a pad's mix into the two effects' buses at their gains (one pass; a gain of 0 skips its bus) */
__attribute__((optimize("O2"))) static void send_mix(const float *sl, const float *sr, int n, float g0,
                                                     float g1)
{
    float *al = BUS(0, 0), *ar = BUS(0, 1), *bl = BUS(1, 0), *br = BUS(1, 1);
    __asm__("" : "+r"(al), "+r"(ar), "+r"(bl), "+r"(br));   /* four pointers of their own, each stepped as it goes (as
                                                              2.4's from f): constants, the compiler would derive all four
                                                              from one each sample (4 instructions a frame more) */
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
void fxs_open12(void *src, const uint8_t *pad, int class_b, unsigned z);   /* fxsend.c: sends z at fader 0 */

/* Stock's "bus += bus" (FUN_0804da6c) at three kinds of site, through the dispatcher (rename_thunk.S fx34_mix):
   a pad's mix into its output bus (meter.c's thunk: tag = the pad), and the delay's / reverb's return into Out 1
   (fxout.c fxret_mix: tag 1 / 2, bufs = the engine's bus table). Audio task. */
/*
 * 2.6: a delay Type change while it sounds no longer cuts the repeats dead. Any change into, out of or between Munchi,
 * Relapse and Confetti clears the three lines over ~16 blocks (munchi.cpp delay_slot), the slot silent meanwhile; the
 * old Type now plays one more block first, faded out across it. delay_slot reads the Type through fx_type
 * (fxtype_thunk.S, bank 2 live): the block a change is seen, this hands it the Type that played (the one the lines and
 * MODE hold), so it runs that, and marks the fade; fx34_mix_b2 fades the delay's return over that block (after its
 * High Cut, as it goes into its output); the next block gets the new Type, and delay_slot clears and starts it as
 * before (one block, 2.7 ms, later). A change that clears nothing (Delay <-> Motion: the same stock lines) or one made
 * during a clear goes through at once, as before. Without bank 2: stock's lookup, as before.
 */
#define MODE_RAW (*(volatile uint32_t *)0x38800b14u)    /* munchi.cpp: the Type that ran last, MODE_EPOCH << 16 | it */
#define MODE_EPOCH 0x4d32u                               /* (a clear under way holds another epoch there) */
enum { DT_DELAY, DT_MUNCHI, DT_MOTION, DT_RELAPSE, DT_CONFETTI, DT_TYPES };   /* munchi.cpp's list */
typedef int (*setting_fn)(const void *store, unsigned param);
#define fw_setting ((setting_fn)FN(0x08093e9c))

static unsigned dly_lines(unsigned t)                    /* who has the three lines: Motion is the stock delay */
{
    return t == DT_MOTION || t >= DT_TYPES ? DT_DELAY : t;
}

int dly_type_b2(const void *store, unsigned param)
{
    int v = fw_setting(store, param);
    struct fxedit *fe = fxedit_b2();
    if (!fe)
        return v;
    uint32_t raw = MODE_RAW;
    unsigned had = raw & 0xffu;
    if ((raw >> 16) != MODE_EPOCH || dly_lines((unsigned)v) == had) {
        fe->dly_fade = 0;                                /* no change, a clear under way, or MODE unknown: as before */
        fe->dly_type = (uint8_t)v;
        return v;
    }
    if (fe->dly_fade) {                                  /* the old Type has had its block: the change goes ahead */
        fe->dly_fade = 2;
        return v;
    }
    fe->dly_fade = 1;
    return dly_lines(fe->dly_type) == had ? fe->dly_type : (int)had;   /* (Motion stays Motion for its last block) */
}

void fx34_mix_b2(void *dst, void *src, uint32_t tag, void *bufs)
{
    if (tag == 1) {
        hicut_ret(src);                                  /* the delay's return: its High Cut first (fx2_room.c) */
        struct fxedit *fe = fxedit_b2();
        struct bus *b = (struct bus *)src;
        if (fe && fe->dly_fade == 1) {                   /* a Type change: the old Type's last block, faded out */
            fe->dly_fade = 2;
            int n = b ? (int)(b->len ? b->len : b->cap) : 0;
            if (n > 0 && n <= 4096 && !b->silent) {
                float g = 1.0f, dg = 1.0f / (float)n;
                for (int i = 0; i < n; i++) {
                    g -= dg;
                    b->l[i] *= g;
                    if (b->stereo && b->r != b->l)
                        b->r[i] *= g;
                }
            }
        }
    }
    fw_mix(dst, src);
    struct fx34 *f = state();
    if (!f)
        return;
    if (tag >= 0x20000000u) {
        int q = pad_index((const uint8_t *)tag);
        if (q < 0 || !(f->mask & (0x10001u << q)))
            return;
        unsigned q2 = (unsigned)q * 2u, o12 = f->open12 >> q2 & 3u;
        if (o12) {                                       /* 2.7: an FX 1 / FX 2 send its slots can open, */
            int cb = (uint32_t)__builtin_return_address(0) > 0x08060000u;
            const float *gp = (const float *)(tag + (cb ? 0xb84u : 0x558u));   /* (the pad's FX 1 / FX 2 gains) */
            unsigned z = (o12 & 1u) && gp[0] == 0.0f ? 1u : 0u;
            if ((o12 & 2u) && gp[1] == 0.0f)
                z |= 2u;
            if (z)                                       /* ... its fader at 0 this block (up: stock's own call) */
                fxs_open12(src, (const uint8_t *)tag, cb, z);
            if (!(f->g[0][q] > 0.0f) && !(f->g[1][q] > 0.0f) && !(f->open34 >> q2 & 3u))
                return;                                  /* nothing for FX 3 / FX 4 (what follows would end so) */
        }
        const struct bus *b = (const struct bus *)src;
        int n = (int)(b->len ? b->len : b->cap);
        if (b->silent || n <= 0 || n > FX34_MAXN)
            return;
        const float *sl = b->l, *sr = b->stereo ? b->r : b->l;
        float g0 = f->g[0][q], g1 = f->g[1][q];
        /* 2.5: only a send with an LFO / SEQ slot goes to fxsend.c (fxs_mod34 hands any other's gain back as it is):
           its two masks read here, from the same J3 block, instead of a call for every send of every pad */
        const uint8_t *fxs = (const uint8_t *)f - J3_FX34 + J3_FXS;
        uint32_t mm = (*(const volatile uint32_t *)(fxs + J3_FXS_LFO34) | *(const volatile uint32_t *)(fxs + J3_FXS_SEQ34))
                      >> q2;
        if (mm & 3u) {
            /* the call site tells a Clip / Slicer pad (@0x08068c0e) from a Sample / Multi one (its LFO 1) */
            int cls = (uint32_t)__builtin_return_address(0) > 0x08060000u;
            uint32_t o34 = f->open34 >> q2;              /* 2.7: a send at fader 0 too, when its slots can open it */
            if ((mm & 1u) && (g0 > 0.0f || (o34 & 1u)))
                g0 = fxs_mod34((const uint8_t *)tag, q2, g0, cls);
            if ((mm & 2u) && (g1 > 0.0f || (o34 & 2u)))
                g1 = fxs_mod34((const uint8_t *)tag, q2 + 1u, g1, cls);
        }
        if (!(g0 > 0.0f) && !(g1 > 0.0f))
            return;
        for (int e = 0; e < 2; e++)                      /* a bus nothing went into yet this block starts at 0 */
            if ((e ? g1 : g0) > 0.0f && (!f->has[e] || f->n[e] != n)) {
                zero(BUS(e, 0), BUS(e, 1), n);
                f->has[e] = 1;
                f->n[e] = n;
            }
        send_mix(sl, sr, n, g0 > 0.0f ? g0 : 0.0f, g1 > 0.0f ? g1 : 0.0f);
    } else if (tag == 2)
        block(f, bufs);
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
    f->shown = (uint8_t)(p | 1u << 1);
    f->held = *(const int16_t *)(v - GRID + GUI_TOUCHES) ? (uint8_t)(v[G_BAR1 + BAR_TOUCH] | v[G_BAR2 + BAR_TOUCH] << 1) : 0;
    refresh(v, p);
}

/* the grid's notify slot: a knob's new value (0x3c / 0x3d, from the knob objects: the send's id at + 0x10, its value
   at + 0xc), and a finger's on a send bar (the bar's own 0x6e for the app, FUN_080c20e4: the id at + 0xc, the value at
   + 0x10), go to FX 3 / FX 4 on page 2; a pad picked shows its FX 3 / FX 4 sends. A finger still on a bar from page 1
   (f->held) moves nothing there before it is lifted: the send it was put on is no longer shown */
static int grid_notify(uint8_t *v, const uint16_t *m)
{
    struct fx34 *f = state();
    if (!f || !f->next[0])
        return 0;
    unsigned bar = m[0] == 0x6e && *(const uint32_t *)(m + 6) - P_FX1 < 2u;
    if (f->page2 && (m[0] == 0x3c || m[0] == 0x3d || bar)) {
        if (!v[G_PICKED])
            return 0;
        unsigned ref = *(const uint16_t *)(v + G_PICK), row = (ref >> 4) & 0xfu, col = ref & 0xfu;
        int id = *(const int32_t *)(m + (bar ? 6 : 8)), val = *(const int32_t *)(m + (bar ? 8 : 6));
        if (row > 3 || col > 3 || (id != P_FX1 && id != P_FX2))
            return 0;
        val = val < 0 ? 0 : val > 1000 ? 1000 : val;
        if (bar && !v[(id == P_FX1 ? G_BAR1 : G_BAR2) + BAR_TOUCH])
            f->held &= (uint8_t)~(id - P_FX1 + 1);       /* a finger put down now */
        if (!bar || !(f->held & (id - P_FX1 + 1)))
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

/* 2.7, GUI task (ccvis.c's grey markers on the grid's send bars, fxsend.c fxs_heard): the id of pad q's (row x 4 +
   col) FX 3 / FX 4 send in rows 3 / 4, and the gain the send mix takes for a setting (sends()) */
unsigned fx34_send_id(unsigned q)
{
    return send_id[q & 15u];
}

float fx34_send_gain(int x)
{
    return send_gain(x);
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
    if (f->page2 != (f->shown & 1u))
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
#define FXOUT_MAGIC (*(volatile uint32_t *)0x38800a60u)  /* fxout.c's state (backup SRAM): "FXO1", then its page bits: */
#define FXOUT_PAGE  (*(volatile uint8_t *)0x38800a64u)   /* bit 2: the OUT page is up on FX3's / FX4's screen */
static void knob_header(uint8_t *view)
{
    if (APP[APP_SCREEN] != 0x23 || !view || *(uint32_t *)view != KNOBS_VT)
        return;
    unsigned cell = *(const uint16_t *)(view + KNOBS_CELL);
    if (cell != 0x330 && cell != 0x340)
        return;
    int out = (RCC_AHB4ENR & (1u << 28)) && FXOUT_MAGIC == 0x46584f31u && (FXOUT_PAGE >> 2 & 1u);
    const char *want = cell == 0x330 ? (out ? "CRSH OUT" : "CRUSHER") : out ? "FLNG OUT" : "FLANGER";
    const char *now = (const char *)(view + KNOBS_HEAD + 0x65);
    int i = 0;
    while (want[i] && now[i] == want[i])
        i++;
    if (want[i] || now[i])
        fw_label(view + KNOBS_HEAD, want);
}

/* 2.10, a net under the picked pad's two bars: a unit showed FX 2's 80 % on FX 4's bar after the FX button, FX 4 at 0 and silent;
   the emulator never did, and what caused it is not known. So 4, 16 and 48 frames after a page change they are put and drawn
   again, and on page 2 a bar found off its send, looked at every 8 frames, is put back (nothing drawn otherwise). Page 1 is
   left alone after that: it costs nothing there, nor on the other screens */
static int bar_off(const uint8_t *b, int x)
{
    return *(const int32_t *)(b + BAR_FILL) != (int)((float)x / 1000.0f * (float)*(const int32_t *)(b + BAR_H));
}

static void bars_again(struct fx34 *f, uint8_t *v)
{
    uint32_t ref[2] = {REF_TAG, *(const uint16_t *)(v + G_PICK)};
    unsigned n = f->shown >> 1, q = (ref[1] >> 4 & 3u) * 4u + (ref[1] & 3u);
    if (APP[APP_SCREEN] != SCR_GRID || !v[G_PICKED])
        return;
    f->shown = (uint8_t)(!f->page2 && n == 48u ? 0u : f->page2 | (n < 63u ? n + 1u : 56u) << 1);
    if (n == 4u || n == 16u || n == 48u) {
        fw_cell_refresh(v, ref);
        if (f->page2)
            cell_show(v, ref[1]);
    } else if (f->page2 && !(n & 7u) && (bar_off(v + G_BAR1, get((const uint8_t *)APP_FX3, send_id[q], 0)) ||
                                         bar_off(v + G_BAR2, get((const uint8_t *)APP_FX4, send_id[q], 0))))
        cell_show(v, ref[1]);
}

/* the grid's second page, on or just left */
static __attribute__((noinline)) void page_frame(struct fx34 *f, uint8_t *v)
{
    unsigned scr = APP[APP_SCREEN];
    if (f->page2 && scr != SCR_GRID && scr != 0x23 && scr != 0x13 && scr != 8 && scr != 0x10)
        f->page2 = 0;                                    /* left for another screen (not the FX 3 / FX 4 knobs, MOD, or its
                                                            files' browser and keyboard) */
    if (f->page2 != (f->shown & 1u))
        page_setup(f, v);
    bars_again(f, v);
}

/* once a GUI frame (wavetable_b2.c wt_poll_b2) */
__attribute__((optimize("O2"))) void fx34_frame(void)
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
        *(volatile uint16_t *)(r4 + ST_SLOTS) = 0;
    }
    if (*(volatile uint16_t *)(r4 + ST_COUNT) == 0)
        defaults(r4, 1);
    sends(f);
    knob_header(gui_view());
    typedef uint16_t __attribute__((may_alias)) both;
    if (*(const both *)&f->page2)                        /* (page2, shown) */
        page_frame(f, v);
}
