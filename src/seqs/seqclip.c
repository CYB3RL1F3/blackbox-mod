/*
 * The Sequence Grid's clipboard: cut / copy / paste a WHOLE sequence from one cell to another (CYBERBOX). Original
 * 1010music Blackbox, firmware 3.1.9. The bank-1 half: four stubs, all b2_live-gated; the work is in seqclip_b2.c.
 *
 * Stock has no clipboard on the grid; the piano roll's EDIT Cut / Copy / Paste Seq copy ONE pattern (its notes and Step
 * Len / Count) and carry none of the sequence's settings, name or colour (research 12-21, emulated). This one works like
 * the Pads screen's clipboard: the grid's lower-right knob gets a third position, whose panel reads CUT / COPY / PSTE /
 * CLR (stock's own strings, as on Pads); select a sequence, COPY (or CUT: the cell empties, as CLR, and its name and
 * colour go with it), select another, PSTE: it becomes the sequence - all 4 patterns, its settings, name and colour -
 * keeping only its own play state. UNDO undoes the paste (or the cut). PSTE lights while the clipboard holds one; a
 * tap on that page only selects (it never starts or stops a sequence). The clipboard is empty at every boot and lives
 * through screen changes and project loads, as stock's clipboards do.
 * A fourth position has COLOR, the selected sequence's (2.11, colmenu.c). A tap there only selects too.
 * The knob keeps stock's two positions (the grid ctor's count of 2 at 0x080b5256 is stock's) until the clipboard is
 * there: sc_knob gives it the other two on each turn, and takes them away again if the clipboard is not. A selection
 * resets the knob as stock does (FUN_080b4c80's FUN_080b074c(view + 0x1ae0, 0)) on pages 0 and 1; only while the
 * clipboard page or COLOR's is shown does sc_reset skip it, so a tap there leaves the knob on that page.
 * Without bank 2 (or without the J3 block) the grid is stock: two positions, stock's reset, stock's buttons.
 *   sc_panels : bl @0x080b5542 (the 8 bytes @0x080b5540 become `mov r0,r5; bl sc_panels; mov r3,r0`)
 *   sc_child  : grid vtable word 0x080f0ec0 (stock 0x080b4ded)
 *   sc_knob   : bl @0x080b5528 (stock: FUN_080b0b74(view + 0x1ae0, turn), the knob's stepper update)
 *   sc_reset  : bl @0x080b4d2e (stock: FUN_080b074c(view + 0x1ae0, 0), a selection's reset of that stepper)
 */
#include <stdint.h>

#include "core/stock.h"
typedef int (*child_fn)(uint8_t *view, const uint16_t *msg);
typedef void (*step_fn)(uint8_t *stepper, int value);
#define fw_grid_child ((child_fn)FN(0x080b4dec))
#define fw_step_set ((step_fn)FN(0x080b074c))   /* a stepper to a position (its centre) */
#define fw_step_count ((step_fn)FN(0x080b0984)) /* a stepper's count (a position past it comes back) */
#define fw_step_turn ((step_fn)FN(0x080b0b74))  /* a stepper moved by a knob turn, clamped to its count */

#include "core/j3.h"

int b2_live(void);       /* cpu.c */
uint8_t *j3_block(void); /* j3.c: zeroed every boot */
void bkp_enable(void);   /* od.c: bank 2 clears seqmode.c's backup-SRAM tag after a paste */
void sc_relabel_b2(uint8_t *view, uint8_t *clip);
int sc_child_b2(uint8_t *view, const uint16_t *msg, uint8_t *clip);

static uint8_t *clip(void)
{
    uint8_t *j = b2_live() ? j3_block() : 0;
    return j ? j + J3_SEQCLIP : 0;
}

/* The 8 bytes @0x080b5540 (`add.w r2,r5,#0x1000; strb.w r3,[r2,#0xaf8]`) become `mov r0,r5; bl sc_panels; mov r3,r0`:
   the stock show / hide right after (0x080b5548: r3 == 0 shows panel 0x3d5c, else A-D) then runs on what this returns. */
int sc_panels(uint8_t *view)
{
    unsigned pos = view[0x1aec]; /* the stepper position, as stock's uxtb r3 */
    view[0x1af8] = (uint8_t)pos; /* the store the hook replaced */
    uint8_t *c = clip();
    if (!c)
        return (int)pos; /* stock (sc_knob keeps it to positions 0 and 1) */
    sc_relabel_b2(view, c);
    return pos == 1; /* positions 0, 2 and 3 show panel 0x3d5c */
}

int sc_child(uint8_t *view, const uint16_t *msg)
{
    uint8_t *c = clip();
    if (!c)
        return fw_grid_child(view, msg);
    bkp_enable();
    return sc_child_b2(view, msg, c);
}

/* bl @0x080b5528: the lower-right knob's turn. Its count is 4 (the clipboard, COLOR) only while the clipboard is there,
   else stock's 2, so the right-hand stop and the clamp are stock's without it. st = view + 0x1ae0 */
void sc_knob(uint8_t *st, int turn)
{
    fw_step_count(st, clip() ? 4 : 2);
    fw_step_turn(st, turn);
}

/* bl @0x080b4d2e: a selection's reset of that stepper, stock's own, but not while the clipboard page is shown
   (st + 0x18 = view + 0x1af8, the page shown) */
void sc_reset(uint8_t *st, int pos)
{
    if (st[0x18] < 2 || !clip())
        fw_step_set(st, pos);
}
