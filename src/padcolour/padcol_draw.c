/*
 * Pad and sequence colours: the drawing (flash bank 2). Original 1010music Blackbox, firmware 3.1.9.
 *
 * Moved out of padcolour.c (bank 1) in CYBERBOX's memory fix, for bank-1 room: everything here calls only stock's own
 * functions at their fixed addresses and its own, never the cave (test_bank2.py). Bank 1 keeps the setting (its list
 * is needed while the app is built, before bank 2 is known) and one stub a hook, which comes here only with b2_live()
 * and is stock's call otherwise - so a unit without its bank 2 draws stock's look, as with every other bank-2 feature.
 * The colour and CLUT design: padcolour.c.
 */
#include <stdint.h>
#include "padcolour/padcolour.h"
#include "core/j3.h"
#include "pads/padshape.h"
#include "wavetable/wt_play.h"

#define P_COLOR 0x181

#define FN(addr) ((addr) | 1u)
typedef int (*setting_fn)(const void *store, int param);
typedef uint8_t *(*cell_fn)(uint8_t *app, const void *ref);
typedef uint8_t *(*seq_cell_fn)(uint8_t *app, const void *ref, int layer);
typedef void (*rect_fn)(const int32_t *rect, int colour, void *canvas);
typedef void (*status_fn)(uint8_t *cell, int32_t status);
#define fw_setting ((setting_fn)FN(0x08093e9c))
#define fw_pad_store ((cell_fn)FN(0x08098d0c))    /* app, {tag, row << 4 | col} -> the pad's settings store */
#define fw_seq_cell ((seq_cell_fn)FN(0x08097ce8)) /* app, {tag, 0x100 | row << 4 | col}, layer -> its cell */
#define fw_fill ((rect_fn)FN(0x0808ea22))
#define fw_outline ((rect_fn)FN(0x0808e994))
#define fw_cell_status ((status_fn)FN(0x080a4f38))
typedef int (*clut_cfg_fn)(void *dma2d, const volatile uint32_t *clut, int mode, int size, int layer);
typedef int (*clut_on_fn)(void *dma2d, int layer);
typedef int (*dma_wait_fn)(void *dma2d, uint32_t ms);
#define fw_clut_cfg ((clut_cfg_fn)FN(0x0807af64))
#define fw_clut_on ((clut_on_fn)FN(0x0807ab8c))
#define fw_dma_wait ((dma_wait_fn)FN(0x0807abc2))
#define DMA2D_HANDLE ((void *)(0x24001facu + 0xa8u))
#define DCCMVAC (*(volatile uint32_t *)0xe000ef68u)
#define PALETTE ((const volatile uint32_t *)0x24000000u)
#define FG_CLUT ((const volatile uint32_t *)0x52001400u)
#define BG_CLUT ((const volatile uint32_t *)0x52001800u)

#include "padcolour/padcolour_table.inc"

#define CLUT_FIRST PADCOL_PAL_IDLE
#define CLUT_COUNT (PADCOL_PAL_PLAY + PADCOL_COUNT) /* 74 */
_Static_assert(PADCOL_PAL_IDLE == 34 && PADCOL_PAL_PLAY == PADCOL_PAL_IDLE + PADCOL_COUNT, "the shades follow stock's 34");

/* The palette index of a colour (1..20) in a shade; 0 for Auto or anything out of range. */
int padcol_index(unsigned colour, int playing)
{
    if (colour - 1u >= PADCOL_COUNT)
        return 0;
    return (playing ? PADCOL_PAL_PLAY : PADCOL_PAL_IDLE) + (int)(colour - 1u);
}

/* The label colour that reads on that fill: stock's text white (15) or stock's background (2). */
int padcol_label(unsigned colour, int playing)
{
    if (colour - 1u >= PADCOL_COUNT)
        return 15;
    return padcol_label_pal[playing ? 1 : 0][colour - 1u];
}

/* Stock's get FUN_08093e9c's answer (a store: entries at +4, count at +0xa, 8-byte entries {u16 id, -, i32 value}; 0 if
   none), searched from the END: Color and the three name words are a pad's or a sequence's last four settings (a Sample
   pad's entries 105..108 of 109), where stock's loop walks the whole store to them. The same answer as its first match
   because no store holds an id twice (stock's set FUN_08093ecc only changes an entry already there, and no add repeats
   an id: test_stores.py); test_padcost.py holds it against stock's get for 0..110 entries, every position. rename.c's
   name_get asks it too. */
int store_last(const void *store, unsigned id)
{
    const uint8_t *const base = *(const uint8_t *const *)((const uint8_t *)store + 4);
    const unsigned n = *(const uint16_t *)((const uint8_t *)store + 0xa);
    const uint8_t *e = base + 8 * n;
    if ((n & 1u) && *(const uint16_t *)(e -= 8) == id)
        return *(const int32_t *)(e + 4);
    while (e != base) {                     /* two at a time: a pad may hold Main+'s settings behind these (padfx.c) */
        if (*(const uint16_t *)(e - 8) == id)
            return *(const int32_t *)(e - 4);
        if (*(const uint16_t *)(e -= 16) == id)
            return *(const int32_t *)(e + 4);
    }
    return 0;
}

/* 1..20, or 0 = Auto (and anything the loader brought back out of range: it never clamps). Here in bank 2 with the
   drawing, so only ever asked with bank 2 live (rename.c's name strip too). */
unsigned padcol_of(const void *store)
{
    unsigned c = store ? (unsigned)store_last(store, P_COLOR) : 0u;
    return c <= PADCOL_COUNT ? c : 0u;
}

static int clut_holds(const volatile uint32_t *c)
{
    for (int i = 0; i < PADCOL_COUNT; i++)
        if (c[PADCOL_PAL_IDLE + i] != padcol_argb[0][i] || c[PADCOL_PAL_PLAY + i] != padcol_argb[1][i])
            return 0;
    return 1;
}

struct surface
{
    uint8_t *buf;
    uint16_t w, h;
    uint8_t format, orient;
};
#define GUI_SURFACE 0x274 /* splash.c: the frame's 320 x 240 L8 surface */
#define GUI_HOLDER 0x280  /* theme.c: +0x38 / +0x39 = redraw / full redraw wanted */

void touchload_install(uint8_t *gui); /* touchload.c: the sample browser's names answer a tap */
void stepmod_frame(uint8_t *gui);     /* stepmod.c: MOD in the mode list, the MOD editor, its engine sync */

/* theme.c's compose hook calls this before every frame. Nonzero = it loaded the shades (on a frame redrawn whole). */
int padcol_clut_b2(uint8_t *gui)
{
    touchload_install(gui);
    stepmod_frame(gui);
    if (!gui || !gui[GUI_HOLDER + 0x38])
        return 0; /* only on a frame that draws everything anyway (a screen
                     shown, a theme change): never a redraw of our own, so
                     a readback that never matches costs a CLUT load per
                     screen change, and the boot splash is not fought */
    void *h = DMA2D_HANDLE;
    fw_dma_wait(h, 100); /* the CLUT reads back only while the DMA2D is idle */
    if (clut_holds(FG_CLUT) && clut_holds(BG_CLUT))
        return 0;
    const struct surface *s = (const struct surface *)(gui + GUI_SURFACE);
    if (!s->buf || ((uint32_t)s->buf & 3u) || s->format != 5 || s->w != 320 || s->h != 240)
        return 0; /* not the surface this was written for: Auto look only */
    uint32_t *clut = (uint32_t *)s->buf;
    for (int i = 0; i < CLUT_FIRST; i++)
        clut[i] = PALETTE[i];
    for (int i = 0; i < PADCOL_COUNT; i++)
    {
        clut[PADCOL_PAL_IDLE + i] = padcol_argb[0][i];
        clut[PADCOL_PAL_PLAY + i] = padcol_argb[1][i];
    }
    for (uint32_t a = (uint32_t)clut & ~31u; a < (uint32_t)clut + CLUT_COUNT * 4u; a += 32u)
        DCCMVAC = a;
    __asm volatile("dsb" ::: "memory");
    for (int layer = 0; layer < 2; layer++)
    {
        fw_dma_wait(h, 100);
        fw_clut_cfg(h, (const volatile uint32_t *)clut, 0, CLUT_COUNT - 1, layer);
        fw_dma_wait(h, 100);
        fw_clut_on(h, layer);
        fw_dma_wait(h, 100);
    }
    return 1;
}

/* ---- the grids ----
 * Pads (screen view vtable 0x080f0e50), the Sequence Grid (0x080f0e90), the Mixer (0x080f0f10) and the FX grid (both
 * pages; its vtable is stock's 0x080f0808 or fxsend.c's / fx34.c's copy, all with stock's tick 0x080ac3b5 in word 0)
 * draw the shared pad cell (FUN_080a43b8, as do the layer grid and EXT, which stay stock's), so every hook here first
 * checks whose cell it is: cell + 0x2c = the parent view. A Pads cell's pad: the stock ref at cell + 0x34 ({0x080eaf38,
 * row << 4 | col}). A grid cell's sequence: the same id with 0x100, layer 0. A Mixer or FX grid cell's pad: where it
 * sits (view + 0x3ac / + 0x34, + row x 0x680 + col x 0x1a0, rows 0..3: the FX grid's FX cells are its row 4), the same
 * pad as the Pads cell at that row and column (ccvis.c, fx34.c). */
#define APP ((uint8_t *)0x24020088u)
#define REF_TAG 0x080eaf38u
#define VT_PADS 0x080f0e50u
#define VT_SEQGRID 0x080f0e90u
#define VT_MIXER 0x080f0f10u
#define FXGRID_TICK 0x080ac3b5u /* the FX grid's vtable word 0 */
#define MX_CELLS 0x3acu
#define FX_CELLS 0x34u
#define CELL_PARENT 0x2c
#define CELL_ID 0x38
#define CELL_STATUS 0x190   /* playback: 0..1099 = playing (its progress), -100 idle, -200 / 1100 other states */
#define CELL_SEQ_ON 0x19e   /* a sequence cell: playing */
#define CELL_FULL 0x17c     /* full redraw of this cell wanted */
#define CELL_UNMUTED 0x189  /* 0 = muted: stock's cell draw paints the red mute bar (0x080a4414 .. 0x080a446e) */
#define LABEL_COLOUR_A 0xc3 /* the three labels' colour bytes (stock's ctor writes 3 once) */
#define LABEL_COLOUR_B 0x11b
#define LABEL_COLOUR_C 0x173

/* A pad cell's three label colours: stock's 3, or the one that reads on its colour (padcol_label: 15 or 2). Any other
   colour is not ours and stays (ccvis.c's cyan for a Mixer value a controller drives, put back after the draw). */
static void labels(uint8_t *cell, int colour)
{
    static const uint16_t at[3] = {LABEL_COLOUR_A, LABEL_COLOUR_B, LABEL_COLOUR_C};
    for (int i = 0; i < 3; i++)
    {
        uint8_t *l = cell + at[i];
        if (*l == 3 || *l == 15 || *l == 2)
            *l = (uint8_t)colour;
    }
}

/* where a view's pad cells start: the Mixer's and the FX grid's; 0 for any other view */
static uint32_t pad_cells(const uint8_t *view)
{
    const uint32_t *vt = *(const uint32_t *const *)view;
    return (uint32_t)vt == VT_MIXER ? MX_CELLS : vt[0] == FXGRID_TICK ? FX_CELLS
                                                                      : 0u;
}

/* 1 = a Pads cell, 2 = a Sequence Grid cell, 3 = a Mixer or FX grid pad cell, 0 = none of ours; *id = its row << 4 |
   col */
static unsigned owner(const uint8_t *cell, unsigned *id)
{
    const uint8_t *p = *(uint8_t *const *)(cell + CELL_PARENT);
    if (!p)
        return 0;
    uint32_t vt = *(const uint32_t *)p;
    if (vt == VT_PADS || vt == VT_SEQGRID)
    {
        *id = cell[CELL_ID];
        return vt == VT_PADS ? 1u : 2u;
    }
    uint32_t first = pad_cells(p), at = (uint32_t)(cell - p) - first;
    if (!first || at % 0x1a0u || at >= 4u * 0x680u)
        return 0;
    *id = at / 0x680u << 4 | at % 0x680u / 0x1a0u;
    return 3;
}

static const void *store_of(unsigned id, unsigned who)
{
    struct
    {
        uint32_t tag;
        uint16_t id, pad;
    } ref = {REF_TAG, (uint16_t)id, 0};
    if (who != 2)
        return fw_pad_store(APP, &ref);
    ref.id |= 0x100u;
    return fw_seq_cell(APP, &ref, 0); /* a sequence cell's store is its first 16 bytes */
}

static int playing(const uint8_t *cell, unsigned who)
{
    return who != 2 ? (uint32_t)*(const int32_t *)(cell + CELL_STATUS) < 1100u : cell[CELL_SEQ_ON] != 0;
}

/* Replaces the cell draw's idle and selected fills (bl FUN_0808ea22 @0x080a444c colour 1, @0x080a4440 colour 4). The
   rect is the cell's own (cell + 4). Stock still draws the mute bar, the labels and the outline over this. */
void padcol_fill_b2(const int32_t *rect, int colour, void *canvas)
{
    uint8_t *cell = (uint8_t *)rect - 4;
    unsigned id = 0, who = owner(cell, &id), c = who ? padcol_of(store_of(id, who)) : 0u;
    if (!c)
    {
        if (who & 1)
            labels(cell, 3); /* a colour taken off */
        fw_fill(rect, colour, canvas);
        return;
    }
    int lit = playing(cell, who);
    fw_fill(rect, padcol_index(c, lit), canvas);
    if (!cell[CELL_UNMUTED])
    { /* muted: stock paints its red bar (colour 12) over the top 4 rows
         after this (0x080a4452); a dark band under it first, so the red
         reads on every colour as it does on stock's grey (red on a red,
         pink or crimson fill would all but vanish) */
        int32_t band[4] = {rect[0], rect[1] + rect[3] - 6, rect[2], 6};
        fw_fill(band, 2, canvas);
    }
    if (colour == 4)
    { /* selected: stock's pink, as a double frame inside the colour's
         edge, where stock's white playing outline (drawn after this,
         0x080a44a6, on the edge itself) does not cover it */
        int32_t in1[4] = {rect[0] + 1, rect[1] + 1, rect[2] - 2, rect[3] - 2};
        int32_t in2[4] = {rect[0] + 2, rect[1] + 2, rect[2] - 4, rect[3] - 4};
        fw_outline(in1, 4, canvas);
        fw_outline(in2, 4, canvas);
    }
    if (who & 1)
        labels(cell, padcol_label(c, lit));
}

/* Replaces the Pads tick's status setter (bl FUN_080a4f38 @0x080b47d0, per pad per frame): a coloured pad that starts or
   stops playing is redrawn whole, so its fill changes shade (stock only redraws the strip on its overlay). An Oscillator
   or Wavetable note has no sample for stock to find it playing (wt_play.h): where stock says idle and a note of ours
   sounds on the cell's pad, the cell shows it playing, at the start of its strip (0: no sample, so no progress). Every
   other status - a Sample, Clip, Slicer, ChopShop, Granular or MultiSam pad's own - is stock's, untouched. */
#define STATUS_IDLE (-100)
static int32_t heard(unsigned id, int32_t status)
{
    const uint8_t *j = status == STATUS_IDLE ? j3_block_b2() : 0;
    return j && wt_play_sounds(j + J3_WT, (id >> 2 & 0xcu) | (id & 3u)) ? 0 : status;
}

void padcol_status_b2(uint8_t *cell, int32_t status)
{
    unsigned id = 0;
    int was = playing(cell, 1);
    fw_cell_status(cell, heard(cell[CELL_ID], status));
    if (playing(cell, 1) != was && owner(cell, &id) == 1 && padcol_of(store_of(id, 1)))
        cell[CELL_FULL] = 1;
}

/* Once a GUI frame (wavetable_b2.c wt_poll_b2), with the Mixer or the FX grid on screen: their pad cells have no status
   of their own (stock sets it only on the Pads screen: its tick, bl @0x080b47d0), so a COLOURED pad's is worked out here
   as that tick does (FUN_0809a96c, an Oscillator / Wavetable note too) into the cell's status word, which nothing else
   reads on these two views, and the cell is redrawn whole when it starts or stops playing, for its other shade. An Auto
   pad costs its colour look-up and nothing more; any other screen, two loads. */
typedef void (*progress_fn)(int32_t *out, uint8_t *app, const void *ref);
#define fw_progress ((progress_fn)FN(0x0809a96c))
#define GUI_PTR (*(uint8_t *const volatile *)0x24002e6cu)
#define GUI_VIEW 0x2b4
void padcol_frame(void)
{
    uint8_t *gui = GUI_PTR, *v = gui ? *(uint8_t **)(gui + GUI_VIEW) : 0;
    uint32_t first = v ? pad_cells(v) : 0u;
    if (!first)
        return;
    for (unsigned id = 0; id < 0x34u; id += (id & 3u) == 3u ? 13u : 1u)
    {
        uint8_t *cell = v + first + (id >> 4) * 0x680u + (id & 3u) * 0x1a0u;
        if (!padcol_of(store_of(id, 1)))
            continue;
        struct
        {
            uint32_t tag;
            uint16_t id, pad;
        } ref = {REF_TAG, (uint16_t)id, 0};
        int32_t out[3];
        fw_progress(out, APP, &ref);
        int was = playing(cell, 3);
        *(int32_t *)(cell + CELL_STATUS) = heard(id, out[2]);
        if (playing(cell, 3) != was)
            cell[CELL_FULL] = 1;
    }
}

/* The Sequence Grid's dot matrix (padcol_thunk.S, from bl FUN_0808ea22 @0x080c196e): the empty-step dots of a coloured
   sequence take the other shade of its colour, so the cell reads as its colour with the steps on it. ov = the overlay
   (view + 0x1b08 + row * 0x610 + col * 0x184; its view at ov + 0x2c). Returns the palette index for the overlay's empty
   steps, 0 = stock's colour (Auto, not a grid overlay); the thunk keeps stock's colour 1 for the dots past Step Count.
   ONCE PER OVERLAY DRAW: the thunk keeps the answer in the overlay draw's own frame (slot) for the rest of its dots and
   comes here only for a dot whose step before it is set, or step 0, or a call that is not the overlay draw's own (slot
   0, dot unused: the answer is worked out and nothing kept). With a slot this dot (its note byte at dot + 0x38) is the
   call's first empty step only if every step before it is set; if one is not, the slot is already this call's. */
#define OV_BASE 0x1b08
#define OV_ROW 0x610
#define OV_COL 0x184
#define OV_STEPS (16u * 9u) /* FUN_080c18f2's steps p = col * 9 + row, note bytes at ov + 0x38 + 2p */
int padcol_dot_b2(const uint8_t *ov, const uint8_t *dot, const int32_t *slot)
{
    if (slot && (uint32_t)(dot - ov) < 2u * OV_STEPS)
        for (const uint8_t *q = dot; q > ov;)
        {
            q -= 2;
            if (!q[0x38])
                return *slot; /* an empty step before this one: this call's colour is kept */
        }
    const uint8_t *view = *(uint8_t *const *)(ov + CELL_PARENT);
    if (view && *(const uint32_t *)view == VT_SEQGRID)
    {
        uint32_t k = (uint32_t)(ov - (view + OV_BASE));
        uint32_t row = k / OV_ROW, col = (k % OV_ROW) / OV_COL;
        if (row < 4 && col < 4)
        {
            const uint8_t *cell = view + 0x34 + row * 0x680 + col * 0x1a0;
            unsigned c = padcol_of(store_of(cell[CELL_ID], 2));
            if (c)
                return padcol_index(c, !playing(cell, 2));
        }
    }
    return 0;
}
