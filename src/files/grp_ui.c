/*
 * CYBER2.10: SAVE and LOAD of the Pads page (saveload.h); 2.11: their UNDO, and COLOR. Original 1010music Blackbox, firmware
 * 3.1.9. GUI task, flash bank 2: stock at fixed addresses, no memset / memcpy.
 *
 * The Pads view's lower-right knob has 3 positions (stock's VEL and clipboard, solo.c's MUTE / SOLO). A 4th one, the
 * last, shows SAVE, LOAD, UNDO and COLOR on the clipboard's four buttons, which solo.c already uses twice. All of it from
 * bank 2, once, when the GUI first runs with bank 2 live (touchload.c -> slu_install -> grp_install), so without
 * BBEXTRA.BIN the page is what it was:
 *   the knob    its stepper's count is 4 (FUN_080b0984, view + 0x2b60)
 *   the panel   (*(view + 0x2b5c), stock's vtable 0x080f1144) gets a copy of its vtable with two slots of ours:
 *     hide      (+0x2c) is the last thing solo.c's pads_panels calls after a turn. On the 4th position the texts and the
 *               ids it has just written become ours; on the three others nothing of ours is written
 *     notify    (+0x30) is asked first by a button that is pressed or released: our four ids stop here, every other
 *               goes on to the view (solo.c pads_child_msg, then stock)
 * The Pads view's own vtable stays: padcolour.c and padcol_draw.c know the view by it. Nothing here runs in a frame.
 *
 * A button acts when it is released as what it was pressed as. The knob turned while one is held: its release does
 * nothing, in both directions (the Velocity position hides the buttons with the ids they had, so it is marked, MOVED).
 *
 * LOAD opens the browser on the .clip and .clipgrp files (a .clip goes into the selected pad), SAVE asks for the name of
 * a .clipgrp (saveload_ui.c), COLOR opens the selected pad's colours (colmenu.c). The Sequence Grid's are on its own panel
 * (seqclip_b2.c).
 */
#include <stdint.h>
#include "core/j3.h"
#include "files/saveload.h"

#define FN(addr) ((addr) | 1u)
#define GUI_PTR (*(uint8_t *const volatile *)0x24002e6cu)
#define PADS 0x490u                /* GUI + this: the Pads view */
#define PADS_SEL 0x20b8u           /* u16: the pad selected */
#define PADS_BUTTONS 0x2b5cu       /* the panel of four buttons */
#define PADS_STEP 0x2b60u          /* the knob's stepper; + 0xc its position */
#define PADS_POS 0x2b6cu
#define PANEL_VT 0x080f1144u
#define BTN_ID 0x14u
#define BTN_TEXT 0x87u             /* its text's colour; it can be pressed (0: grey) */
#define BTN_ON 0x9cu
#define FILES 3                    /* our position */
#define ID_GLOAD 0x7ebu            /* the ids of 2.10, whatever their order on the panel */
#define ID_GSAVE 0x7ecu
#define ID_GUNDO 0x7edu
#define ID_GCOLOR 0x7eeu

typedef void (*vfn)(void);
#define fw_label ((void (*)(uint8_t *, const char *))FN(0x080a3dec))
#define fw_btn_enable ((void (*)(uint8_t *, int, int))FN(0x080a3f0c))   /* a button that can be pressed, or grey */
#define fw_step_count ((void (*)(uint8_t *, int))FN(0x080b0984))
#define fw_hide ((void (*)(uint8_t *, int))FN(0x080b810c))        /* stock's slot + 0x2c of this panel */

uint8_t *j3_block_b2(void);

#define MOVED 0xffffu
static uint16_t *pressed(void)     /* the button of ours that is held: its id, 0 none */
{
    uint8_t *j = j3_block_b2();
    return j ? (uint16_t *)(j + J3_GRPBTN) : 0;
}

/* UNDO is grey while there is nothing to undo, as on the FX pages; the same button is PSTE and SOLO on the other positions */
void grp_light(void)
{
    uint8_t *view = GUI_PTR + PADS, *panel = *(uint8_t **)(view + PADS_BUTTONS);
    uint8_t *b = panel + 0x174;
    int on = *(const int32_t *)(view + PADS_POS) != FILES || sl_undo_is();
    if (b[BTN_ON] == on)
        return;
    fw_btn_enable(b, on, 0);
    if (on)
        b[BTN_TEXT] = 3;           /* stock gives it colour 15, which this panel's texts have once they were pressed */
}

static void panel_hide(uint8_t *panel, int hidden)
{
    static const uint16_t at[4] = {0x34, 0xd4, 0x174, 0x214};
    static const char *const text[4] = {"SAVE", "LOAD", "UNDO", "COLOR"};
    static const uint16_t ids[4] = {ID_GSAVE, ID_GLOAD, ID_GUNDO, ID_GCOLOR};
    uint16_t *held = pressed();
    if (*(const int32_t *)(GUI_PTR + PADS + PADS_POS) != FILES) {
        if (held && *held)
            *held = MOVED;
    } else
        for (unsigned k = 0; k < 4; k++) {
            fw_label(panel + at[k], text[k]);
            *(uint32_t *)(panel + at[k] + BTN_ID) = ids[k];
        }
    grp_light();
    fw_hide(panel, hidden);
}

/* 1: not ours, on to the view (stock's slot says so to everything) */
static int panel_notify(uint8_t *panel, const uint16_t *msg)
{
    (void)panel;
    uint8_t *view = GUI_PTR + PADS;
    uint16_t *held = pressed();
    unsigned type = msg[0], id = msg[6];
    if (!held || (type != 1 && type != 2))
        return 1;
    unsigned was = *held;
    int ours = id >= ID_GLOAD && id <= ID_GCOLOR;
    *held = (uint16_t)(type == 1 && ours ? id : 0);
    if (!ours)
        return !(type == 2 && was);                    /* pressed as one of ours, another's now */
    if (type == 1 || was != id)
        return 0;
    unsigned pad = *(const uint16_t *)(view + PADS_SEL);
    int one = (pad >> 4) < 4u && (pad & 15u) < 4u;
    if (id == ID_GLOAD && one)
        slu_pads_browser(view, pad);
    else if (id == ID_GCOLOR && one)
        slu_color(view, pad);
    else if (id == ID_GSAVE)
        slu_grp_save(view, SL_GRID(SL_K_CLIPS));
    else if (id == ID_GUNDO)
        slu_undo();
    return 0;
}

/* stock's 0x080f1144 with the two */
static const vfn panel_vt[14] = {
    (vfn)0x080b86d9, (vfn)0x080aeaf9, (vfn)0x080aeb1d, (vfn)0x080aebab, (vfn)0x080a370d,
    (vfn)0x080a3315, (vfn)0x080a370f, (vfn)0x080a3711, (vfn)0x080b811d, (vfn)0x080a3317,
    (vfn)0x080aeb5f, (vfn)panel_hide, (vfn)panel_notify, (vfn)0x080a3321};

/* saveload_ui.c slu_install, once */
void grp_install(uint8_t *gui)
{
    uint8_t *view = gui + PADS, *panel = *(uint8_t **)(view + PADS_BUTTONS);
    if (*(const uint32_t *)panel != PANEL_VT)
        return;
    *(const vfn **)panel = panel_vt;
    fw_step_count(view + PADS_STEP, FILES + 1);
}
