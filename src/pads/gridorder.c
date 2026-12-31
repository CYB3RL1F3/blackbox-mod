/*
 * Tools > Main "Clips Order:" (gridorder.h): Top to bottom draws pad / sequence 1 at the top left and 16 at the bottom
 * right on every 4 x 4 grid of the unit; Bottom to top is stock's. Original 1010music Blackbox, firmware 3.1.9. Flash
 * bank 2, leaf code, GUI task: it calls stock only, at fixed addresses. No state of its own.
 *
 * HOW. A cell's number is its ref (row << 4 | col, row 0 = 1..4): every message, setting, store and engine index carries
 * it, and every lookup of a cell goes by its place in memory. Only its rect {x, y, w, h} (y up) says where it is drawn
 * and touched. So the rects of rows r and 3 - r are exchanged and nothing else moves: no number, no MIDI note, no
 * project, nothing the audio reads. Names, colours, levels, playing bars, step dots, selection and the mute swipe go by
 * the cell and follow by themselves.
 *
 *   the Pads, the Sequence Grid (cells, step dots, second overlay), the Mixer / Mute-Solo page, the FX grid (its FX1 /
 *   FX2 / "..." row stays)        laid out once, by their constructors: their rects exchanged here
 *   the 9 number pickers          laid out by stock at every opening (FUN_080ae81e): their cells' set-rect is pcell_rect
 *   the header's 4 x 4 icon       drawn from its ref alone (FUN_080b7da2): icon_draw
 *   the Song screen's small grids drawn by index (FUN_080a33c4), the big one also touched: mini_draw, mini_rect
 *   the knobs of Pads / the Grid  walk stock's two tables of refs (left to right, down / up): the refs' rows turned
 *
 * The last four need stock's object to call this file: its vtable, a constant in flash, is replaced by a copy with that
 * entry ours, in Top to bottom only. Stays as it was: the piano roll's rows (a list, 1 lowest), MIDI, external 4 x 4s.
 *
 * WHEN. gord_frame (gridorder.h) before each frame is drawn; a change (a turn on Tools, a settings.tml) turns all of it
 * at once, about 123,000 instructions, and asks for one full redraw. The mark of the order the screens have is the second
 * entry of the Pads' knob table: ref 0x31 in stock's order, 0x01 turned, 0 before stock's constructor (static, main).
 *
 * AT POWER-ON stock asks for settings.tml and opens the Pads in one pass of the app (0x080a2398); the answer comes a
 * frame or two later, so with Bottom to top set the grid would be seen turned the other way first. So nothing is turned
 * on the start-up screen, and when the first grid opens with the read still due, this waits for it, 50 ms at most (the
 * disk task has the GUI's priority: they share time; stock's HAL_Delay, which the app itself uses at 0x0809cca4), and
 * goes by the disk task's own copy of the settings, which the app takes over in its next pass. The first grid drawn is
 * then in its final order in both settings. No answer in time (a slow card), or a card put in later: the default's
 * order until it comes, as every other Tools setting.
 */
#include <stdint.h>
#include "pads/gridorder.h"

#define FN(addr) ((addr) | 1u)
typedef void (*vfn)(void);
typedef void (*rect_fn)(void *w, const int32_t *r);
typedef void (*draw_fn)(void *w, const uint8_t *dc);
typedef void (*view_fn)(void *view);
typedef void (*register_list_fn)(void *table, int param, const char *label, const char *const *names, int count,
                                 const char *xml);
typedef int (*setting_fn)(const void *store, int param);
typedef void (*row_add_fn)(void *list, int id, int value);
typedef uint32_t (*tick_fn)(void);
typedef void (*delay_fn)(uint32_t ms);
#define fw_register_list ((register_list_fn)FN(0x0808c0d8))
#define fw_setting ((setting_fn)FN(0x08093e9c))       /* a store's value (0 if it has none) */
#define fw_row_add ((row_add_fn)FN(0x080a5038))       /* a page's row list: id, value */
#define fw_mini_draw ((draw_fn)FN(0x080a33c4))        /* the Song screen's 4 x 4: draw, set-rect (it lays its cells out) */
#define fw_mini_rect ((rect_fn)FN(0x080a3358))
#define fw_icon_draw ((draw_fn)FN(0x080b7da2))        /* the header's 4 x 4 icon */
#define fw_button_rect ((rect_fn)FN(0x080a3758))      /* a button's set-rect */
#define fw_pads_sync ((view_fn)FN(0x080b4098))        /* the knobs' places in their tables, from the selection */
#define fw_grid_sync ((view_fn)FN(0x080b4c80))
#define fw_tick ((tick_fn)FN(0x0807794c))             /* HAL_GetTick (ms), HAL_Delay */
#define fw_delay ((delay_fn)FN(0x08077958))

#define APP 0x24020088u
#define SETTINGS ((const uint8_t *)(APP + 0x8c90u))   /* the global settings store: entries + 4, count + 0xa */
#define APP_SCREEN 0x8ca4u                            /* u8: the screen; 1 = the start-up one ("no card" too) */
#define APP_MOUNTED 0x8cbau                           /* u8: the disk task has answered the mount */
#define CARD_FOUND (*(const volatile uint8_t *)(0x240021a4u + 0x15u))
#define DISK ((const volatile uint8_t *)0x2401f508u)  /* the disk task's object. Commands: */
#define DISK_CMD 0x14u                                /* u8: the kind of the one taken last */
#define DISK_CMDS 0x24u                               /* 16 of 0x10 bytes: u8 kind; taken / asked counts + 0x120 / + 0x124 */
#define DISK_EVS 0x128u                               /* its answers, 16 of 0x18: u8 kind; read / given + 0x2a8 / + 0x2ac */
#define DISK_SETTINGS 0x2c4u                          /* its settings store: read here, copied by the app at answer 6 */
#define CMD_SETTINGS 4u
#define EV_SETTINGS 6u
#define WAIT_MS 50u

#define GUI_PTR (*(uint8_t *const volatile *)0x24002e6cu)
#define GUI_REDRAW 0x2b8u                             /* u8 x 2: a full redraw of both passes (theme.c's) */
#define TAB_A 0x2402ef74u                             /* the knobs' tables: 16 x {vtable, u16 ref, 0} */
#define TAB_B 0x2402eef4u
#define TAB_REF(t, i) (*(volatile uint16_t *)((t) + 8u * (i) + 4u))
#define VT(w) (*(const vfn *const *)(w))
#define SET_VT(w, v) (*(const void **)(w) = (v))
#define MINI_VT 0x080efd88u
#define ICON_VT 0x080f106cu
#define PCELL_VT 0x080efe94u
#define CELL_VT 0x080effc4u

#define V_PADS 0x490u                                 /* the views, in the GUI object */
#define V_GRID 0x39f90u
#define V_MIXER 0x3e258u
#define V_FX 0x6bd40u
#define V_SONG 0x59008u
#define V_SONG_BIG 0x69734u                           /* the Song screen's big grid */

/* first cell, row stride (0x1a0 a column): the Pads, the Sequence Grid, the Mixer, the FX grid */
static const struct { uint32_t at, row; } grids[4] = {
    {V_PADS + 0x34, 0x820}, {V_GRID + 0x34, 0x680}, {V_MIXER + 0x3ac, 0x680}, {V_FX + 0x34, 0x680}};
#define GRID_DOTS (V_GRID + 0x1b08)                   /* the Sequence Grid's step dots: 0x610 a row, 0x184 a column */
static const uint32_t pickers[9] = {0x3aec, 0x12ff0, 0x1eeb0, 0x35d68, 0x55424, 0x55fc8, 0x58460, 0x70c68, 0x80af0};
static const uint32_t icons[13] = {0x3a38, 0x10db0, 0x10e64, 0x17968, 0x18360, 0x1cb54, 0x2a9d0, 0x5179c, 0x51850,
                                   0x582f4, 0x70b98, 0x73c40, 0x73cf4};
#define PCELL(c, i) ((c) + ((i) >> 2) * 0x2b0 + ((i) & 3) * 0xac)     /* a picker's 16 cells */

static void swap2(uint8_t *a, uint8_t *b)
{
    int32_t ra[4], rb[4];
    for (int i = 0; i < 4; i++) {
        ra[i] = ((const int32_t *)(a + 4))[i];
        rb[i] = ((const int32_t *)(b + 4))[i];
    }
    ((rect_fn)VT(a)[8])(a, rb);
    ((rect_fn)VT(b)[8])(b, ra);
}

static void flip(uint8_t *w, unsigned row, unsigned col)
{
    for (int c = 0; c < 4; c++, w += col) {
        swap2(w, w + 3 * row);
        swap2(w + row, w + 2 * row);
    }
}

/* a grid's cells (CELL_VT): moved, not laid out again. Stock's set-rect puts their three texts at places of its own, and the
   Mixer's constructor moves two of them 4 pixels down after it. The y's: the cell, its body, the texts */
static void cells_flip(uint8_t *w, unsigned row)
{
    static const uint16_t ys[5] = {0x08, 0x44, 0x78, 0xd0, 0x128};
    for (int c = 0; c < 4; c++, w += 0x1a0)
        for (unsigned k = 0; k < 2; k++) {
            uint8_t *a = w + k * row, *b = w + (3 - k) * row;
            int32_t up = *(const int32_t *)(b + 8) - *(const int32_t *)(a + 8);
            for (int i = 0; i < 5; i++) {
                *(int32_t *)(a + ys[i]) += up;
                *(int32_t *)(b + ys[i]) -= up;
            }
        }
}

/* the Song screen's 4 x 4 (drawn on the overlay pass, its letters + 0x31 and playing marks + 0x41 by index): both turned
   round stock's draw; its touch cells after its layout */
static void rows_turn(uint8_t *p)
{
    for (int i = 0; i < 8; i++) {
        uint8_t *q = p + (12 - (i & 4) * 2) + i, t = p[i];
        p[i] = *q;
        *q = t;
    }
}
static void mini_draw(uint8_t *w, const uint8_t *dc)
{
    if (dc[1]) {
        rows_turn(w + 0x31);
        rows_turn(w + 0x41);
    }
    fw_mini_draw(w, dc);
    if (dc[1]) {
        rows_turn(w + 0x31);
        rows_turn(w + 0x41);
    }
}
static void mini_rect(uint8_t *w, const int32_t *r)
{
    fw_mini_rect(w, r);
    flip(w + 0x54, 0xd0, 0x34);
}
/* the header's icon: on the full pass only, the square whose row << 4 | col is its ref (+ 0xa4) is lit; a ref that is
   none of the sixteen (nothing selected) is still none with its row turned */
static __attribute__((noinline)) void icon_turned(uint8_t *w, const uint8_t *dc)
{
    uint16_t *ref = (uint16_t *)(w + 0xa4), k = *ref;
    *ref = k ^ 0x30u;
    fw_icon_draw(w, dc);
    *ref = k;
}
static void icon_draw(uint8_t *w, const uint8_t *dc)
{
    if (dc[0])
        icon_turned(w, dc);
    else
        fw_icon_draw(w, dc);
}
/* a picker's cell, laid out by stock (rows 34 pixels apart, row 0 lowest) at every opening */
static void pcell_rect(uint8_t *w, const int32_t *r)
{
    int32_t t[4] = {r[0], r[1] + (3 - 2 * (int32_t)(*(const uint16_t *)(w + 0xa4) >> 4 & 3)) * 0x22, r[2], r[3]};
    fw_button_rect(w, t);
}

/* stock's vtables, with [1], the draw, or [8], the set-rect, ours */
#define S(x) ((vfn)(x))
static const vfn mini_vt[14] = {S(0x080a3327), S(mini_draw), S(0x080aeb1d), S(0x080aebab), S(0x080a3809), S(0x080a3315),
    S(0x080a386d), S(0x080a3323), S(mini_rect), S(0x080a3317), S(0x080aeb5f), S(0x080a331b), S(0x080aec05), S(0x080a3321)};
static const vfn icon_vt[17] = {S(0x080a3d03), S(icon_draw), S(0x080aeb1d), S(0x080aebab), S(0x080a3835), S(0x080a3315),
    S(0x080a3899), S(0x080a3323), S(0x080a3759), S(0x080a3317), S(0x080aeb5f), S(0x080a331b), S(0x080aec05), S(0x080a3321),
    S(0x080a3773), S(0x080a3979), S(0x080a377d)};
static const vfn pcell_vt[17] = {S(0x080a3d03), S(0x080a3ab1), S(0x080aeb1d), S(0x080aebab), S(0x080a38d1), S(0x080a3315),
    S(0x080a3925), S(0x080a3323), S(pcell_rect), S(0x080a3317), S(0x080aeb5f), S(0x080a331b), S(0x080aec05), S(0x080a3321),
    S(0x080a3773), S(0x080a3979), S(0x080a377d)};

static void mini(uint8_t *w, int top)
{
    int32_t r[4];
    for (int i = 0; i < 4; i++)
        r[i] = ((const int32_t *)(w + 4))[i];
    SET_VT(w, top ? (const void *)mini_vt : (const void *)MINI_VT);
    ((rect_fn)VT(w)[8])(w, r);
}

/* the setting in a store: 1 = Top to bottom (any value but 0; none there: 0, stock's order) */
static int gord_top(const uint8_t *store)
{
    const uint8_t *e = *(const uint8_t *const *)(store + 4);
    if (*(const uint16_t *)(store + 0xa) > GORD_IDX && *(const uint16_t *)(e + 8u * GORD_IDX) == P_GORD)
        return *(const int32_t *)(e + 8u * GORD_IDX + 4u) != 0;
    return fw_setting(store, P_GORD) != 0;
}

/* settings.tml since power-on: 1 = asked for, not read yet; 2 = read, the app has not taken it over; else 0. An answer's
   kind stays in its place after the app has read it, so a read of long ago is never taken for one still due */
static int settings_due(void)
{
    uint32_t rd = *(const volatile uint32_t *)(DISK + 0x2a8), n = *(const volatile uint32_t *)(DISK + 0x2ac) - rd;
    int seen = 0;
    for (uint32_t i = 0; i < 16u; i++)
        if (DISK[DISK_EVS + 0x18u * i] == EV_SETTINGS) {
            if (((i - rd) & 15u) < n)
                return 2;
            seen = 1;
        }
    if (seen)
        return 0;
    for (uint32_t i = *(const volatile uint32_t *)(DISK + 0x120); i != *(const volatile uint32_t *)(DISK + 0x124); i++)
        if (DISK[DISK_CMDS + 0x10u * (i & 15u)] == CMD_SETTINGS)
            return 1;
    return DISK[DISK_CMD] == CMD_SETTINGS;
}

static void gord_switch(uint8_t *gui, int top)
{
    for (int k = 0; k < 4; k++)
        cells_flip(gui + grids[k].at, grids[k].row);
    flip(gui + GRID_DOTS, 0x610, 0x184);
    for (int i = 0; i < 16; i++) {                    /* the Grid's other overlay keeps no rect (FUN_080ace00): the
                                                         first one's, which stock gives both (FUN_080b4f34) */
        uint8_t *o = gui + V_GRID + 0x3348 + (i >> 2) * 0x1e0 + (i & 3) * 0x78;
        ((rect_fn)VT(o)[8])(o, (const int32_t *)(gui + GRID_DOTS + (i >> 2) * 0x610 + (i & 3) * 0x184 + 4));
    }
    for (int k = 0; k < 9; k++) {                     /* exchanged with stock's set-rect in place, then ours put in */
        uint8_t *c = gui + pickers[k] + 0x34;
        for (int i = 0; i < 16; i++)
            SET_VT(PCELL(c, i), (const void *)PCELL_VT);
        flip(c, 0x2b0, 0xac);
        if (top)
            for (int i = 0; i < 16; i++)
                SET_VT(PCELL(c, i), pcell_vt);
    }
    for (int k = 0; k < 13; k++)
        SET_VT(gui + icons[k], top ? (const void *)icon_vt : (const void *)ICON_VT);
    for (int k = 0; k < 32; k++) {                    /* the Song list's two to a line, and the big one */
        mini(gui + V_SONG + 0x34 + 0x7f8 * k + 0x34, top);
        mini(gui + V_SONG + 0x34 + 0x7f8 * k + 0x3e8, top);
    }
    mini(gui + V_SONG_BIG, top);
    for (int i = 0; i < 16; i++) {                    /* the knobs still walk left to right, then down */
        TAB_REF(TAB_A, i) ^= 0x30u;
        TAB_REF(TAB_B, i) ^= 0x30u;
    }
    fw_pads_sync(gui + V_PADS);
    fw_grid_sync(gui + V_GRID);
    gui[GUI_REDRAW] = gui[GUI_REDRAW + 1] = 1;
}

void gord_change(void)
{
    uint8_t *gui = GUI_PTR;
    unsigned ref = TAB_REF(TAB_A, 1);
    if (!gui || (ref & ~0x30u) != 1 || *(const uint32_t *)(gui + V_PADS + 0x34) != CELL_VT)
        return;                                       /* no screens yet, or not the ones this was written for */
    int now = ref == 1, top = gord_top(SETTINGS);
    if (top == now)
        return;                                       /* another value for the same order */
    const volatile uint8_t *app = (const volatile uint8_t *)APP;
    if (app[APP_SCREEN] == 1 && !(app[APP_MOUNTED] && !CARD_FOUND))
        return;                                       /* the start-up screen: settings.tml comes next, unless no card */
    int due = settings_due();
    for (uint32_t t0 = fw_tick(); due == 1 && fw_tick() - t0 < WAIT_MS; due = settings_due())
        fw_delay(1);
    if (due == 2)
        top = gord_top((const uint8_t *)DISK + DISK_SETTINGS);
    if (top != now)
        gord_switch(gui, top);
}

static const char *const gord_names[2] = {"Bottom to top", "Top to bottom"};
void gord_register(void *table)
{
    fw_register_list(table, P_GORD, "Clips Order:", gord_names, 2, "clipsorder");
}
/* the row shows the order the screens take (1 for any value but 0); a turn writes 0 or 1 */
void gord_row(void *list)
{
    fw_row_add(list, P_GORD, gord_top(SETTINGS));
}
