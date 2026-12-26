/*
 * A Slicer / ChopShop slice's Direction (2.6): what stretch_dsp.c (the engine), chopmode_b2.c (the row, the edit) and
 * eqx.c (the load) share. All bank 2.
 *
 * P_DIR is the POS page's "Direction:" row (Forward, Reversed, Glitch, Random), shown under "Slice:" for the slice it
 * names. It is never stored: the page carries the value, and an edit writes the slice's 2 bits into the pad's own store,
 * word k = P_DIRW<k> holding slices 16k .. 16k + 15 (bits 2 x (slice & 15)). A word is added only when a slice in it is
 * not Forward, so a project that never sets one stores, saves and plays as before.
 * Ids: registered by neither stock nor ours (test_param_ids.py), and each one posted to a Slicer's, a Sample pad's and a
 * Clip pad's engine object changes nothing (test_slicedir_fw.py). Not 0x15f: the engine's pad object acts on it. Not
 * 0x16e: TOOLS' Monitoring (monitor.h P_MON) is registered there.
 */
#ifndef SLICEDIR_H
#define SLICEDIR_H

#define P_DIR    0x13c
#define P_DIRW0  0x114
#define P_DIRW1  0x160
#define P_DIRW2  0x115
#define P_DIRW3  0x16f
#define P_DIRW4  0x17b
#define P_DIRW5  0x111
#define P_DIRW6  0x112
#define P_DIRW7  0x113
#define P_SLICE  0x4e            /* stock's "Slice:" (1 .. 128): the slice index is the value - 1 */
#define DIR_SLICES 128

#include <stdint.h>
extern const uint16_t slicedir_word[8];    /* chopmode_b2.c: P_DIRW0 .. 7 */
extern const char *const slicedir_xml[8];  /* their xml names, "slicedir0" .. "slicedir7" */
void chop_dir_set(void *store, int value); /* chopmode_b2.c: the row's edit (rename.c pn_notify_b2) */

#endif
