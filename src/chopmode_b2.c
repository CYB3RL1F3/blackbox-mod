/*
 * The Wavetable and Oscillator pad modes' rows: bank 2's half of chopmode.c. Original 1010music Blackbox, firmware 3.1.9.
 * Flash bank 2, leaf code: it calls stock only (the registry, the settings store, the row add, at fixed addresses) and
 * reads its own names. Bank 1 reaches it only with bank 2 there (chop_register: b2_present; the rest: b2_live), so the
 * rows' registration, their names and the POS pages cost bank 1 a call each; the empty pad's label is asked for from
 * bank 2 (rename.c).
 *
 * Oscillator or Wavetable: P_OSC != 0 on a Sample pad is an Oscillator pad, whatever P_WT says (the rule wt_voice.c and
 * chopmode.c keep too). Free ids for the Oscillator's six rows: research 12-21 (none registered by stock or by us).
 * The rows store: Shape 1..5 (the list's "--" is never stored: the Mode list leaves the mode), Width 5..95 (type 1: a
 * percent knob's range would reach 3 %), Sub and FM 0..1000 (per mille, TYPE_PCT), Sync a list index (Off, 1.0x..8.0x),
 * FM Ratio a list index (0.5, 1, 1.41, 2..8). Detune and Decay are the Wavetable's own rows (0x165, 0x163): Decay's list
 * ends with Hold for both modes. Unison (0x164, Wavetable only, after Detune) stores 0 / 1 / 2 for 3 / 5 / 7 oscillators
 * (0: the sound before the row; wt_voice.c, wt_dsp.c).
 *
 * STARTING VALUES. The first time a pad becomes Oscillator or Wavetable (it has never been either: no kept Shape, no kept
 * table), through stock's set handler so the engine has them: Poly Mode Poly 4 if it is Mono; a Wavetable pad also
 * Detune 12 if it is 0 and Attack 800 ms if it is 0. Never again after that (a Mono picked later stays Mono).
 *
 * THE MODE SWITCH (bank 2 live; chopmode.c chop_set hands it over). A pad's Oscillator or Wavetable selector that is not
 * in use keeps its last value, so leaving a mode and coming back finds its Shape and its table as they were, as the
 * other rows (Position, Width ...) always were (GAP3-5): the table as -table in P_WT (the engine plays 1..20 only, so
 * 0 and below are "not Wavetable"; savexml writes the value, stock ignores it), the Shape in Width's bits 7..9 (Width is
 * 5..95; the engine reads Width only for an Oscillator note, and an Oscillator pad's Width is clean). Leaving for
 * Sample is stock's own mode change into Sample (GAP3-1): stock's set handler resets the pad by mode as it does from
 * any other mode (Start 0, Length and the loop to the file's frames, Launch Trigger, loop off), so the sample plays
 * again; picking a mode when it is already the pad's mode changes nothing in stock, so the pad's stored mode is made
 * Clip first for that one call. A Multisample pad (stored mode 0) made Oscillator / Wavetable goes through the same
 * mode change, whose Multisample branch dissolves it as any mode change does (GAP3-2: zone 0's file becomes the pad's,
 * the zones go). A finished recording onto one drops the mode (GAP3-3, clipsel.c sel_assign_clear), so the take plays.
 */
#include <stdint.h>
#include "osc.h"
#include "wt.h"
#include "hicut.h"

#define FN(addr) ((addr) | 1u)
typedef int (*setting_fn)(const void *store, int param);
typedef void (*row_add_fn)(void *list, int id, int value);
typedef void (*register_list_fn)(void *table, int param, const char *label, const char *const *names, int count,
                                 const char *xml);
typedef void (*register_num_fn)(void *table, int param, int type, const char *label, int min, int max, const char *xml);
typedef void (*set_fn)(void *store, int param, int value);
typedef int (*set_param_fn)(uint8_t *app, void *ref, int id, int value, int extra);
#define fw_setting       ((setting_fn)FN(0x08093e9c))
#define fw_set           ((set_fn)FN(0x08093ecc))
#define fw_store_add     ((set_fn)FN(0x08093ef6))
#define fw_set_param     ((set_param_fn)FN(0x0809fa50))    /* stock's set handler (app message 0x6e) */
#define fw_row_add       ((row_add_fn)FN(0x080a5038))
#define fw_register_list ((register_list_fn)FN(0x0808c0d8))
#define fw_register_num  ((register_num_fn)FN(0x0808c12c))

#define P_MODE       0x8b
#define P_WT         0x18b
#define P_WT_POS     0x192
#define P_WT_SWEEP   0x193
#define P_WT_DECAY   0x163
#define P_WT_DETUNE  0x165
#define P_WT_UNISON  0x164
#define P_POLY       0xa0       /* stock's Poly Mode: 0 Mono, 1 Poly 2, 2 Poly 4 .. */
#define P_ATTACK     0x3c       /* stock's Attack, ms */
#define P_OSC        0x13d
#define P_OSC_WIDTH  0x13e
#define P_OSC_SUB    0x13f
#define P_OSC_SYNC   0x140
#define P_OSC_FM     0x141
#define P_OSC_RATIO  0x142
#define TYPE_PCT     8
#define TYPE_BIPOLAR 9
#define MODE_CLIP    1
#define P_CHOP       0x14d
#define P_MULTISAM   0xea
#define P_DEFTEMPLATE 0xdf
#define SHAPE_SHIFT  7          /* Width's bits 7..9: the Shape kept while the pad is not an Oscillator */

/* the selector `id` of a Sample pad's store when it is in use, else 0: the engine's rule (wt_voice.c), any Shape but 0,
   a table above 0 (a kept table is 0 or below) */
static int sel(const void *store, int id)
{
    int v = wt_pad_sel(store, id);          /* wt_voice.c: the cached read, stock's get otherwise */
    return id == P_WT && v < 0 ? 0 : v;
}

/* The two selectors as the Mode list leaves a pad: want 0 = neither mode, 1 = Oscillator, 2 = Wavetable. The one picked
   gets its kept value back (the first time: Saw, Analog); the other is put away. Also chopmode.c's when a pad stops
   being either (chop_invariant: a mode reset to another mode, a Multisample) and clipsel.c's (a finished recording). */
void chop_sel_b2(uint8_t *cell, int want)
{
    int t = fw_setting(cell, P_WT), s = fw_setting(cell, P_OSC), wd = fw_setting(cell, P_OSC_WIDTH);
    if (t < 0)
        t = -t;
    if (t > WT_TABLES)
        t = 0;
    if (s < 1 || s > OSC_SHAPES)
        s = (wd >> SHAPE_SHIFT) & 7;
    if (s > OSC_SHAPES)
        s = 0;
    wd &= (1 << SHAPE_SHIFT) - 1;
    fw_set(cell, P_OSC, want == 1 ? (s ? s : OSC_SAW) : 0);
    fw_set(cell, P_OSC_WIDTH, want == 1 ? wd : wd | s << SHAPE_SHIFT);
    fw_set(cell, P_WT, want == 2 ? (t ? t : 1) : -t);
}

/* LFO 1 (ids 8..0xd) for an EMPTY pad (cell type 0x4c) made Oscillator / Wavetable: chopmode.c's lfo1 (the loader's
   copy stays there, as it runs without bank 2 too), stock's Sample-pad values. 1 = added (it had none). */
static const int16_t lfo1[6][2] = {{8, 0}, {9, 100}, {0xb, 1000}, {0xd, 0}, {0xc, 0}, {0xa, 0}};

static int lfo1_add(uint8_t *store)
{
    if (!store || store[8] != 0x4c)
        return 0;
    const uint16_t *en = *(const uint16_t *const *)(store + 4);
    for (unsigned i = *(const uint16_t *)(store + 10); i--; )
        if (en[i * 4] == 8)
            return 0;
    for (int i = 0; i < 6; i++)
        fw_store_add(store, lfo1[i][0], lfo1[i][1]);
    return 1;
}

/* chopmode.c chop_set, the Mode list, bank 2 live: want as chop_sel_b2, pos the list position. 1 = done here (Oscillator
   or Wavetable picked); 0 = chopmode.c goes on with its own part and stock's set (another mode: the selectors are put
   away first, and for Sample the stored mode is made Clip so that stock's set runs its mode change). */
int chop_mode_b2(uint8_t *app, void *ref, uint8_t *cell, int want, int pos, int extra)
{
    int was = sel(cell, P_OSC) || sel(cell, P_WT);
    if (!want && !was)
        return 0;                                    /* neither mode, before or after: not this file's */
    int first = cell && !was && !fw_setting(cell, P_WT) && !(fw_setting(cell, P_OSC_WIDTH) >> SHAPE_SHIFT & 7);
                                                     /* never either before: no kept table, no kept Shape */
    if (cell)
        chop_sel_b2(cell, want);
    if (!want) {
        if (!pos && cell)
            fw_set(cell, P_MODE, MODE_CLIP);         /* Sample: stock's mode change into Sample (GAP3-1) */
        return 0;
    }
    if (cell) {                                      /* a Sample pad underneath, with nothing of a sample's own that
                                                        would fight the oscillator (loops, reverse, a window) */
        fw_set(cell, P_CHOP, 0);
        if (!was && fw_setting(cell, P_MULTISAM) && !fw_setting(cell, P_MODE))
            fw_set(cell, P_MODE, MODE_CLIP);         /* a Multisample: stock's mode change dissolves it (GAP3-2) */
    }
    fw_set_param(app, ref, P_MODE, 0, extra);
    if (!was) {
        if (cell)
            fw_set(cell, P_DEFTEMPLATE, 0);          /* an empty pad: no longer stock's untouched template, or every
                                                        project load re-applies the template's defaults to it (a pad
                                                        with a sample has no such setting: a no-op) */
        static const uint16_t clear[6] = {0x8e, 0x6c, 0xfa, 0x8f, 0x90, P_MULTISAM};   /* loop, reverse, fade, start,
                                                                                         length, multisample */
        for (int i = 0; i < 6; i++)
            fw_set_param(app, ref, clear[i], 0, extra);
        if (lfo1_add(cell))                          /* an empty pad: LFO 1, through stock's set so the engine has it */
            for (int i = 0; i < 6; i++)
                fw_set_param(app, ref, lfo1[i][0], lfo1[i][1], extra);
    }
    if (first) {                                     /* the starting values (see the top), each only over its default */
        static const int16_t start[3][2] = {{P_POLY, 2}, {P_WT_DETUNE, 12}, {P_ATTACK, 800}};
        for (int i = 0; i < (want == 2 ? 3 : 1); i++)
            if (!fw_setting(cell, start[i][0]))
                fw_set_param(app, ref, start[i][0], start[i][1], extra);
    }
    return 1;
}

static const char *const wt_unison_names[3] = {"3", "5", "7"};   /* oscillators a note (with Detune) */

/* chopmode.c chop_register, with bank 2 present: both modes' rows (without it, chopmode.c registers the same ids under
   the same xml names itself, as numbers labelled "---", so a project's values still load and save) */
void fx34_register(void *table); /* fx34.c: FX3 / FX4's knobs and sends (registered only with bank 2 there) */

void chop_rows_register(void *table)
{
    fx34_register(table);
    fw_register_list(table, P_WT, "Wave:", wt_wave_names, WT_TABLES + 1, "wtwave");
    fw_register_num(table, P_WT_POS, TYPE_PCT, "Position:", 0, 1000, "wtpos");
    fw_register_num(table, P_WT_SWEEP, TYPE_BIPOLAR, "Sweep:", -1000, 1000, "wtsweep");
    fw_register_list(table, P_WT_DECAY, "Decay:", wt_decay_names, WT_DECAY_STEPS + 1, "wtdecay");
    fw_register_num(table, P_WT_DETUNE, 1, "Detune:", 0, 50, "wtdetune");
    fw_register_list(table, P_WT_UNISON, "Unison:", wt_unison_names, 3, "wtunison");
    fw_register_list(table, P_OSC, "Shape:", osc_shape_names, OSC_SHAPES + 1, "oscshape");
    fw_register_num(table, P_OSC_WIDTH, 1, "Width:", 5, 95, "oscwidth");
    fw_register_num(table, P_OSC_SUB, TYPE_PCT, "Sub:", 0, 1000, "oscsub");
    fw_register_list(table, P_OSC_SYNC, "Sync:", osc_sync_names, OSC_SYNC_STEPS, "oscsync");
    fw_register_num(table, P_OSC_FM, TYPE_PCT, "FM:", 0, 1000, "oscfm");
    fw_register_list(table, P_OSC_RATIO, "FM Ratio:", osc_fm_ratio_names, OSC_FM_RATIOS, "oscfmratio");
    hicut_register(table);       /* the reverb's High Cut (fx2_room.c): its names are in bank 2 too, and the registry is
                                    one table for every cell; fx2.c adds it to the reverb's store on the same verdict */
}

/* chopmode.c chop_pages, POS page, bank 2 live: an Oscillator or a Wavetable pad gets its own rows instead of a
   sample's (which mean nothing on it). 1 = done, 0 = neither mode: the page is stock's (or ChopShop's). */
int chop_rows_page(void *list, const void *cell)
{
    static const uint16_t osc_rows[8] = {P_OSC, P_OSC_WIDTH, P_OSC_SUB, P_WT_DETUNE, P_OSC_SYNC, P_OSC_FM, P_OSC_RATIO,
                                         P_WT_DECAY};
    static const uint16_t wt_rows[6] = {P_WT, P_WT_POS, P_WT_SWEEP, P_WT_DECAY, P_WT_DETUNE, P_WT_UNISON};
    const uint16_t *rows = sel(cell, P_OSC) ? osc_rows : sel(cell, P_WT) ? wt_rows : 0;
    if (!rows)
        return 0;
    unsigned k = rows == osc_rows ? 8u : 6u;
    *(uint32_t *)list = 0;
    for (unsigned i = 0; i < k; i++)
        fw_row_add(list, rows[i], fw_setting(cell, rows[i]));
    return 1;
}

/* rename.c pad_info_b2 (bank 2 live): an empty pad's label on the Pads screen - its shape's name (Oscillator) or its
   table's (Wavetable), else 0 */
const char *chop_rows_label(const void *store)
{
    int o = sel(store, P_OSC);
    if (o)
        return osc_shape_names[o >= 1 && o <= OSC_SHAPES ? o : OSC_SAW];   /* (an out-of-range Shape plays a Saw) */
    int w = sel(store, P_WT);
    return w >= 1 && w <= WT_TABLES ? wt_wave_names[w] : 0;
}
