/*
 * A pad's one-cycle shape (padshape.c, flash bank 2), for every screen that draws one: the pad page's header (wtshape.c)
 * and the Waveform screen (wtwave.c). pad_shape_points is THE place a pad mode with a shape plugs in - the Oscillator
 * and the Wavetable; a mode added later adds its own case there and both screens draw it with no change of theirs.
 */
#ifndef PADSHAPE_H
#define PADSHAPE_H
#include <stdint.h>

#define SHAPE_NONE   0           /* not a pad with a shape: the screen draws what stock draws */
#define SHAPE_WAIT   1           /* a shape pad whose data is not there (a table still being drawn, or gone back to the
                                    heap for a file command), or a layer it does not have: a placeholder */
#define SHAPE_OK     2           /* pts holds the cycle */

#define SHAPE_NOW    0           /* layer: what the pad plays now (a Wavetable: between two frames, by its Position) */
#define SHAPE_LAYERS 8           /* at most: layers 1..info.layers are the shape's steps (a Wavetable's frames 0..7),
                                    for the Waveform screen's waterfall */

struct shape_info {
    const char *name;            /* what the shape is called (a Wavetable: its Wave's name; an Oscillator: its Shape's) */
    int pos;                     /* the position shown, per mille, or -1 for none (a Wavetable: its Position; an
                                    Oscillator: -1) */
    int layers;                  /* how many layers past SHAPE_NOW (0: none, an Oscillator) */
    uint32_t sig;                /* changes whenever a picture of SHAPE_NOW would; never 0 */
    uint32_t lkey;               /* what layers 1..layers are a function of (with n): equal keys, equal points for as
                                    long as a layer is SHAPE_OK (a Wavetable: its table + 1, its table being drawn
                                    the same each time from its number); 0: nothing to go by */
};

/* n points of one cycle from phase 0, -32767..32767 = -1..1 of full scale, as the pad plays it (not fitted: a screen
   fits them as it likes). pts 0: only the answer (and *info, if info is not 0). GUI task only: a Wavetable's table is
   read under the handshake with the disk task (wt_voice.c wt_table_in); an Oscillator's cycle is computed (no table). */
int pad_shape_points(const uint8_t *store, int layer, int16_t *pts, int n, struct shape_info *info);

uint8_t *master_block_b2(void);  /* master.c's master_block, as bank 2 finds it (0: none, or backup SRAM's clock off) */
uint8_t *j3_block_b2(void);      /* j3.c's j3_block, as bank 2 finds it (it cannot call into the cave) */

/* the two screens (bank 2) */
void wts_header_draw(uint8_t *view, const uint8_t *dc);   /* wtshape.c: from wavetable_b2.c padview_draw_b2 */
void wtwave_install(uint8_t *view);                       /* wtwave.c: from wavelabel.c wavelabel_install */

#endif
