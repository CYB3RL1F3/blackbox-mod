/*
 * Waveform screen: the four corner knobs' text white with a 1 px black edge, in every pad mode. Original 1010music
 * Blackbox, firmware 3.1.9.
 *
 * Stock: the Waveform view's constructor (FUN_080a5b90) builds its four corner knobs once, for every pad mode, and
 * greys their text: FUN_080b02e6 puts colour 9 (#666666) in each knob's three labels. A knob shows one line here, its
 * + 0xf4 label (the knob's layouts 1..4: TL and BL left-aligned in a box of 151 x 20 px from x 6, TR and BR
 * right-aligned to x 309), in the 6 x 8 font at size 0x10. That grey reads 3.3:1 on the waveform's cyan (#09d7f5) and
 * 3.2:1 on the background (#141414). No single colour fixes both: white alone reads 1.7:1 on the cyan, black 1.1:1 on
 * the background.
 *
 * This makes the line white (palette 15) with a 1 px black edge (14), 12:1 or better on both: stock's own label draw
 * eight times in black, one pixel off in each direction, then once in white. All nine land in the label's box inset by
 * a pixel (the doubled glyphs touch the box's left and bottom edges), so a value that changes leaves nothing outside
 * the box the screen repaints. Each pass draws a copy of the label: the label itself (its box, its grey, its dirty
 * flags) is never touched. The line's vtable is a copy of stock's with its two draws replaced (the whole draw, and the
 * one clipped to a dirty rectangle). Same font, size and text; the knobs' name and value labels are left alone (they
 * are not shown on this screen). The GUI task pays for it: nine draws of the line where stock does one.
 *
 * From upstream pull request #9, merged into CYBERBOX in flash bank 2 (leaf code: it calls only stock, at fixed
 * addresses). The PR hooked the view's constructor, which runs while the app is built, before bank 2 is known to be
 * live; here the Waveform view's own tick (clipsel.c sel_view_tick, every frame) installs the vtable once bank 2 is
 * live, and leaves a line already ours alone. Without bank 2 the corners stay stock grey.
 */
#include <stdint.h>
#include "pads/padshape.h"

#define FN(addr) ((addr) | 1u)

#define LABEL_VT 0x080f17a4u /* the text label's vtable: [1] draw, [2] draw clipped to a rectangle */
#define LABEL_SIZE 0x58
#define LABEL_BOX 0x04    /* i32 x, y, w, h */
#define LABEL_COLOUR 0x53 /* a palette index (the palette at 0x24000000) */
#define PAL_CYAN 5        /* ccvis.c's heard value (a MIDI controller moves the knob): kept cyan, edged as the rest */
#define LABEL_SIZE_BYTE 0x54 /* 0x10: the 2x text (FUN_080c3d2c / FUN_080c3fc6 test it) */
#define KNOB_LINE 0xf4    /* the knob's "name value" label (layouts 1..4) */
#define PAL_BLACK 14
#define PAL_WHITE 15

typedef void (*label_draw_fn)(uint8_t *label, const void *ctx, const void *clip);
typedef void (*vfn)(void);

#define fw_label_draw ((label_draw_fn)FN(0x080c3d2c)) /* (label, ctx): ctx + 4 the layer */
#define fw_label_clip ((label_draw_fn)FN(0x080c3fc6)) /* (label, ctx, the dirty rectangle) */

static void edged(uint8_t *label, const void *ctx, const void *clip, label_draw_fn draw)
{
    uint32_t copy[LABEL_SIZE / 4];
    for (unsigned i = 0; i < LABEL_SIZE / 4; i++)
        copy[i] = ((const uint32_t *)label)[i];
    uint8_t *c = (uint8_t *)copy;
    int32_t *box = (int32_t *)(c + LABEL_BOX), x = box[0] + 1, y = box[1] + 1;
    box[2] -= 2;
    box[3] -= 2;
    /* At size 0x10 stock's text (FUN_0808ee54, and FUN_0808f0a0 clipped) puts every font pixel down as a 2 x 2 block,
       whole characters only, each pixel clipped on its own: the four diagonal copies then cover exactly the pixels the
       eight do (a block's 4 x 4 square), so only those four are drawn. Any other size: all eight. */
    int step = c[LABEL_SIZE_BYTE] == 0x10 ? 2 : 1;
    for (int i = 0; i < 10; i += i == 8 ? 1 : step)
    { /* the eight (or four corners) around it, then the centre (k = 4) in white */
        int k = i == 9 ? 4 : i;
        if (i == 4)
            continue;
        box[0] = x + k % 3 - 1;
        box[1] = y + k / 3 - 1;
        c[LABEL_COLOUR] = k != 4 ? PAL_BLACK : label[LABEL_COLOUR] == PAL_CYAN ? PAL_CYAN : PAL_WHITE;
        draw(c, ctx, clip);
    }
}

static void wavelabel_draw(uint8_t *label, const void *ctx)
{
    edged(label, ctx, 0, fw_label_draw);
}

static void wavelabel_clip(uint8_t *label, const void *ctx, const void *clip)
{
    edged(label, ctx, clip, fw_label_clip);
}

/* stock's (its fourteen entries and the two words after them), with the two draws ours */
static const vfn wavelabel_vt[16] = {
    (vfn)0x080c3b75, (vfn)wavelabel_draw, (vfn)wavelabel_clip, (vfn)0x080aebab, (vfn)0x080a370d, (vfn)0x080a3315,
    (vfn)0x080a370f, (vfn)0x080c3b95, (vfn)0x080a3715, (vfn)0x080a3317, (vfn)0x080aeb5f, (vfn)0x080a331b,
    (vfn)0x080aec05, (vfn)0x080a3321, 0, 0};

/* The Waveform view's tick (clipsel.c sel_view_tick), with bank 2 live: each corner knob's line (the knobs at
   view + 0x670, 0x950, 0xc30, 0xf10: TL, BL, TR, BR, as the view's constructor FUN_080a5b90 lays them out) gets the
   vtable above if it still has stock's, and is marked for a redraw the way stock's text setter marks a changed label
   (FUN_080c3b98: +0x56 when +0x52 is set, else +0x55). Once per view: from then on the vtable is ours. The waveform
   widget's draw likewise (wtwave.c: a Wavetable pad's shape). */
#define VIEW_KNOB0 0x670
#define VIEW_KNOB_N 0x2e0
void wavelabel_install(uint8_t *view)
{
    for (int i = 0; i < 4; i++)
    {
        uint8_t *l = view + VIEW_KNOB0 + i * VIEW_KNOB_N + KNOB_LINE;
        if (*(const uint32_t *)l == LABEL_VT)
        {
            *(const vfn **)l = wavelabel_vt;
            l[l[0x52] ? 0x56 : 0x55] = 1;
        }
    }
    wtwave_install(view);
}
