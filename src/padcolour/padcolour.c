/*
 * Pad and sequence colours. Original 1010music Blackbox, firmware 3.1.9.
 *
 * A "Color:" row (Auto + 20 colours, host/colours/gen_pad_colours.py) on a pad's Conf page and on a sequence's page;
 * the cell is filled with that colour on the Pads screen and on the sequencer grid, a brighter shade while it plays.
 * Auto is stock's look.
 *
 * THE COLOURS ON THE GLASS. The GUI draws 8-bit palette indices into one 320 x 240 surface and the DMA2D turns them into
 * ARGB1555 through its own 256-entry CLUT (theme.c, splash.c). Stock loads entries 0..33; the splash borrows 34..255 for
 * the length of the boot and nothing touches them after. The 40 shades here live at 34..73 (idle 34..53, playing 54..73).
 * A CLUT load always starts at entry 0, so loading them is a 74-entry load: 0..33 from the live RAM palette (whatever
 * theme is on) and 34..73 from the table. It is built in the frame's own surface just before the frame is composed (the
 * splash's trick: the DMA2D reads it from there, and the full redraw asked for straight after paints over it).
 * WHEN: on a frame that draws everything anyway (a screen shown, a theme change: gui holder +0x38), if the DMA2D's own
 * CLUT (readable at 0x52001400 / 0x52001800 once it is idle) does not hold the table - after the splash, and after
 * anything that ever reloads the whole CLUT. Never a redraw of its own, so the splash (which loads 34..255 on each of its
 * frames) is not fought, and a readback that never matched would cost one CLUT load per screen change, nothing more.
 */
#include <stdint.h>
#include "padcolour/padcolour.h"

#define P_COLOR 0x181            /* "Color:" on pads and sequences. Registered by no one else, in stock or in the mod
                                    (test_param_ids.py), but NOT free in the engine: the transport object (engine id
                                    0x10400, handler 0x08068cf4) takes 0x181 as the song position, and 0x185 / 0x187 (the
                                    name's words) too. A pad posts to 0xRRCC and a sequence to 0x1RRCC, and that object
                                    reads only its own id off the queue it shares with sequence 0x10001 (0x08068d40), so
                                    pads and sequences are safe; chopmode.c chop_set lets no other cell be given one */

#include "core/stock.h"
typedef void (*register_list_fn)(void *table, int param, const char *label, const char *const *names, int count,
                                 const char *xml);
typedef void (*store_add_fn)(void *store, int param, int value);
typedef void (*rect_fn)(const int32_t *rect, int colour, void *canvas);
typedef void (*status_fn)(uint8_t *cell, int32_t status);
#define fw_register_list ((register_list_fn)FN(0x0808c0d8))
#define fw_store_add     ((store_add_fn)FN(0x08093ef6))
#define fw_fill          ((rect_fn)FN(0x0808ea22))
#define fw_cell_status   ((status_fn)FN(0x080a4f38))

#include "padcolour/padcolour_table.inc"

int b2_live(void);                                /* cpu.c */
int b2_present(void);                             /* cpu.c: app build only */
extern const char *const j3_none[];               /* chopmode.c: the Mode list's 9, then Auto and 20 "---" */

/* ---- the setting: one id for pads and sequences (the registry is keyed by id; each cell type has its own store) ---- */

/* Without bank 2 the colours are not drawn (the hooks below): JOEBOX 2's pattern, the row stays (a project keeps its
   colours) and its list reads Auto (the stock look, which is what every cell has then), the 20 colours "---" */
void padcol_register(void *table)
{
    fw_register_list(table, P_COLOR, "Color:", b2_present() ? padcol_names : j3_none + 9, PADCOL_COUNT + 1, "color");
}

void name_defaults(void *store);                  /* name.c: the three name words */

/* chopmode.c chop_defaults: every pad cell type (sample and empty) */
void padcol_defaults(void *store)
{
    fw_store_add(store, P_COLOR, 0);
    name_defaults(store);
}

/* Replaces the last add of a sequence's defaults (bl FUN_08093ef6 @0x08094426, "0x7a = 0", cell type 0x47): ours follow
   it, on all four layers of all 80 sequence cells; the grid and the Seq tab read layer 0. */
void seq_defaults(void *store, int param, int value)
{
    fw_store_add(store, param, value);
    fw_store_add(store, 0x195, 0);                  /* EUCLID (euclid.c): 0 = not, 1 / 2 = with / without guide circles */
    padcol_defaults(store);
}

/* ---- the hooks: the drawing is in bank 2 (padcol_draw.c), reached with bank 2 live; stock's call otherwise ---- */

/* the shared pad-cell draw's idle and selected fills (bl FUN_0808ea22 @0x080a444c colour 1, @0x080a4440 colour 4). Only
   a Pads, Sequence Grid, Mixer or FX grid cell can take a colour: its view (cell + 0x2c, the rect being cell + 4) has
   vtable 0x080f0e50, 0x080f0e90 or 0x080f0f10, or the FX grid's tick 0x080ac3b5 in its vtable's word 0 (stock's table
   0x080f0808 or fxsend.c's / fx34.c's copy of it). Every other view's cell (layer grid, EXT) goes to stock's fill before
   b2_live is even asked: 14 instructions a cell (8 before the Mixer and the FX grid took colours), where b2_live,
   padcol_fill_b2 and owner() took 36 (no bank 2) to 57. In assembly because C kept the three arguments across b2_live
   on that path too (17 instructions, 20 bytes more). */
__attribute__((naked)) void padcol_fill(const int32_t *rect, int colour, void *canvas)
{
    (void)rect, (void)colour, (void)canvas;
    __asm volatile(
        "ldr     r3, [r0, #0x28]\n"            /* the cell's view */
        "cbz     r3, 1f\n"
        "ldr     r3, [r3]\n"                   /* its vtable, less Pads' ... */
        "ldr     ip, =0xf7f0f1b0\n"
        "add     ip, r3\n"
        "cmp     ip, #0xc0\n"                  /* ... the Mixer's 0xc0 */
        "beq     2f\n"
        "bics    ip, ip, #0x40\n"              /* ... 0 or the Sequence Grid's 0x40 */
        "beq     2f\n"
        "ldr     r3, [r3]\n"                   /* its word 0: the FX grid's tick */
        "ldr     ip, =0x080ac3b5\n"
        "cmp     r3, ip\n"
        "bne     1f\n"
        "2: push {r0, r1, r2, lr}\n"
        "bl      b2_live\n"
        "mov     r3, r0\n"
        "pop     {r0, r1, r2, lr}\n"
        "cbz     r3, 1f\n"
        "b.w     padcol_fill_b2\n"
        "1: b.w  padcol_stock_fill\n"
        ".ltorg\n"
        ".type   padcol_stock_fill, %function\n"
        ".set    padcol_stock_fill, 0x0808ea23\n");    /* stock's fill FUN_0808ea22 (Thumb) */
}

/* the Pads tick's status setter (bl FUN_080a4f38 @0x080b47d0) */
__attribute__((naked)) void padcol_status(uint8_t *cell, int32_t status)
{
    (void)cell, (void)status;                           /* (b2_live() ? padcol_status_b2 : fw_cell_status)(cell, status),
                                                           in 22 bytes rather than C's 40: bank-1 room for padcol_fill's
                                                           view test and the dots' once-per-draw look-up */
    __asm volatile(
        "push    {r0, r1, r2, lr}\n"
        "bl      b2_live\n"
        "mov     r3, r0\n"
        "pop     {r0, r1, r2, lr}\n"
        "cbz     r3, 1f\n"
        "b.w     padcol_status_b2\n"
        "1: b.w  padcol_stock_status\n"
        ".type   padcol_stock_status, %function\n"
        ".set    padcol_stock_status, 0x080a4f39\n");  /* stock's status setter FUN_080a4f38 (Thumb) */
}

/* the Sequence Grid's empty-step dots (bl FUN_0808ea22 @0x080c196e): padcol_thunk.S, which looks the colour up once per
   overlay draw (b2_live, then padcol_dot_b2) and keeps it in that draw's own frame for the rest of its dots */

/* theme.c's compose hook, before every frame: the shades into the DMA2D's CLUT when a frame is redrawn whole */
int padcol_clut(uint8_t *gui)
{
    return b2_live() ? padcol_clut_b2(gui) : 0;
}
