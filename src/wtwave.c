/*
 * Waveform screen: a pad with a shape (an Oscillator or a Wavetable pad; padshape.c) gets its shape where stock draws a
 * sample's waveform. Original 1010music Blackbox, firmware 3.1.9. Flash bank 2, leaf code: it calls only stock at fixed
 * addresses and bank 2. Research 12-21, emulated (test_wtwave.py).
 *
 * Stock: the Waveform view (constructor FUN_080a5b90, GUI + 0xf4d0) has ONE waveform widget, at view + 0x38
 * (constructor FUN_080c5e44, the only user of its vtable 0x080f1964; rect {0, 0, 320, 150}, y up). Its draw
 * FUN_080c6338 runs in the PARTIAL pass only (it returns when dc[1] is 0) and twice there: straight from the view's draw
 * (bl @0x080a6fe4) and again from the children walk FUN_080aeaf8 through vtable [1], where it is the first child drawn,
 * so the corner knobs' labels land on top of it. Its tick (FUN_080c6c34) asks for a partial pass EVERY GUI frame, so
 * whatever is drawn here is drawn again each frame. For a pad with no file (a Wavetable pad) stock fills the rect with
 * palette 8 and draws its playhead line and the Start / End markers. Each pass draws into the off-screen surface and is
 * copied to the display only when whole (FUN_0808f7e8), so stock's picture under ours is never shown.
 *
 * This: once bank 2 is live, the Waveform view's tick (clipsel.c sel_view_tick -> wavelabel.c wavelabel_install, every
 * frame) gives the widget a copy of stock's vtable with [1] ours (wtwave_install, once a boot: the view is permanent;
 * the compose runs the tick before the draw, so the first frame is already ours). Ours hands every pad without a shape
 * - sample, Clip, Slicer, Granular, empty, a ref that is not a pad - to stock's draw as a TAIL CALL (wtwave_draw keeps
 * no frame of its own by then), so those draw exactly as stock and at stock's stack depth. A pad with a shape gets
 * (wtwave_paint): the rect in palette 8; its layers (a Wavetable's 8 frames) as a WATERFALL, frame 0 at the back (up and
 * right), frame 7 in front, 8 px across and 7 px up a step, each a 1 px line in palette 17 that hides what is behind
 * it below its line; the cycle the pad plays now on top at its own depth (by Position), 2 px in palette 7 (the colour
 * stock draws samples in); the shape's name over it (white) and the Position under it (palette 7), each centred between
 * the corner labels, in stock's 6 x 8 font doubled as the labels are. One vertical scale for every layer: the largest
 * |point| of the layers drawn. The plot keeps clear of the label rows (y 20..126). Palette indices only, so the themes
 * (theme.c) recolour it: 17 is a mid grey on all four (8 is each one's background). An Oscillator has no layers and no
 * Position: its one cycle bright across the plot, its Shape's name over it, nothing under it. With the bottom knobs
 * bound to the pad's rows (wtknob.c: "Wave:" / "Pos:", "Shape:" / "FM:") the Position is the bottom-right knob's
 * value, so it is not drawn again under the plot (it would run into both bottom labels).
 * The pad's live store is read every frame: a turn of Wave or Position on the pad page shows on the next frame. A
 * table not drawn whole yet (the GUI draws a part of it per GUI frame) shows the name and Position only.
 * Cost (emulated, test_wtwave.py; instructions, not timed on the unit): a Wavetable pad's partial pass of the whole view
 * ~660k instructions (an Oscillator pad's ~410k) against ~300k for stock's empty pad, every GUI frame while the screen
 * is up; its stack under the view's draw ~1.3 KB for either (wtwave_paint's frame: the points and the horizon) against
 * stock's ~0.4 KB, on the GUI task's 8 KB.
 * Every other pad: stock's draw, at stock's depth.
 */
#include <stdint.h>
#include "padshape.h"

#define FN(addr) ((addr) | 1u)
typedef void (*vfn)(void);
typedef void (*wave_draw_fn)(uint8_t *wave, const uint8_t *dc);
typedef void (*vspan_fn)(void *surface, unsigned x, unsigned y0, unsigned y1, unsigned colour);
typedef void (*rect_fn)(const int32_t *rect, int colour, void *surface);

#define fw_wave_draw ((wave_draw_fn)FN(0x080c6338))   /* the waveform widget's draw (its vtable [1]) */
#define fw_vspan     ((vspan_fn)FN(0x0808f740))       /* (surface, x, y0, y1, colour): a column, 8-bit surface */
#define fw_fill      ((rect_fn)FN(0x0808ea22))        /* ({x, y, w, h}, colour, surface) */

#define WAVE_VT      0x080f1964u     /* the waveform widget's vtable (FUN_080c5e44 its only user) */
#define VIEW_WAVE    0x38
#define W_RECT       0x04            /* i32 x, y, w, h (y up) */
#define W_PAD        0x38            /* u16 the pad: row << 4 | col (FUN_080c6042); bits 8.. a ref's kind (0 = a pad) */
#define KNOB_BR_PARAM (0xf10 + 0x14)   /* the view's bottom-right knob's id (wtknob.c binds Position there) */
#define P_WT_POS     0x192
#define FONT         (*(const uint8_t *const *)0x240000d0u)   /* stock's 6 x 8 font (FUN_0808f23c): 8 bytes a glyph */
#define APP_PADS     (0x24020088u + 0x1840u)                  /* + row x 0xf0 + col x 0x30 */

#define PAL_BG       8               /* stock's waveform background */
#define PAL_FRAMES   17              /* mid grey on every theme (16 nearly vanishes on Blue LCD and Amber VFD) */
#define PAL_WAVE     7               /* stock's waveform colour */
#define PAL_NAME     15

#define WAVE_W       320             /* points at most: one a column */
#define WF_DX        8               /* the waterfall's step a layer */
#define WF_DY        7
#define PLOT_LO      20              /* clear of the bottom corner labels (LpStr / LpEnd, y 2..16) */
#define PLOT_HI      127             /* ... and of the top ones (Str / Len, y 129..143) */

/* rows lo..hi of column x (y up): straight into the layer when it is the GUI's (8-bit, orientation 1: FUN_0808f740's own
   arithmetic for it), else through FUN_0808f740; nothing outside the layer */
static void column(void *surf, int x, int lo, int hi, int colour)
{
    const uint8_t *l = surf;         /* {u32 buffer, u16 w, u16 h, u8 format, u8 orientation} */
    unsigned w = *(const uint16_t *)(l + 4), h = *(const uint16_t *)(l + 6);
    if (lo < 0 || lo > hi || (unsigned)hi >= h || (unsigned)x >= w)
        return;
    if (l[8] != 5 || l[9] != 1) {
        fw_vspan(surf, (unsigned)x, (unsigned)lo, (unsigned)hi, (unsigned)colour);
        return;
    }
    uint8_t *p = *(uint8_t *const *)l + (h - 1u - (unsigned)hi) * w + (unsigned)x;
    for (int y = hi; y >= lo; y--, p += w)
        *p = (uint8_t)colour;
}

/* n points (-peak..peak) across r = {x, y, w, h} (y up, n <= w): a line, each column from the last point to this one,
   `thick` px. Full scale 2 px inside r. Nothing outside r or the layer. hz (not 0): the waterfall's horizon, a byte a
   column from r's x: the frames are drawn front to back, and a column shows only what is above everything in front
   of it (hz = the row above the highest pixel drawn there so far) - the same picture as drawing back to front with
   each frame hiding what is behind it below its line, without painting the background under every line. */
static void draw_cycle(void *surf, const int32_t *r, const int16_t *pts, int n, int32_t peak, int colour, int thick,
                       uint8_t *hz)
{
    const uint8_t *l = surf;
    unsigned sw = *(const uint16_t *)(l + 4), sh = *(const uint16_t *)(l + 6);
    uint8_t *buf = l[8] == 5 && l[9] == 1 ? *(uint8_t *const *)l : 0;
    int half = (r[3] - thick) / 2, mid = r[1] + half, top = r[1] + r[3] - 1, bot = r[1] < 0 ? 0 : r[1], yp = 0;
    int32_t q = ((int32_t)(half - 2) << 16) / peak;
    top = top >= (int)sh ? (int)sh - 1 : top;
    for (int i = 0; i < n; i++) {
        int y = mid + (int)((pts[i] * q) >> 16);
        int lo = i && yp < y ? yp : y, hi = (i && yp > y ? yp : y) + thick - 1;
        unsigned x = (unsigned)(r[0] + i);
        yp = y;
        lo = lo < bot ? bot : lo;
        hi = hi > top ? top : hi;
        if (hz) {
            lo = lo < hz[i] ? hz[i] : lo;
            hz[i] = hi >= hz[i] ? (uint8_t)(hi + 1) : hz[i];
        }
        if (x >= sw || lo > hi)
            continue;
        if (!buf) {
            fw_vspan(surf, x, (unsigned)lo, (unsigned)hi, (unsigned)colour);
            continue;
        }
        uint8_t *p = buf + (sh - 1u - (unsigned)hi) * sw + x;
        for (int k = hi - lo; k >= 0; k--, p += sw)
            *p = (uint8_t)colour;
    }
}

/* stock's font, doubled (the corner labels' size), x / y its lower left */
static void text2x(void *surf, int x, int y, const char *t, int colour)
{
    const uint8_t *font = FONT;
    for (; *t; t++, x += 12) {
        unsigned ch = (uint8_t)*t - 0x20u;
        if (ch >= 0x60u)
            continue;
        const uint8_t *g = font + ch * 8u;
        for (int row = 0; row < 8; row++)
            for (int c = 0; c < 6; c++)
                if (g[row] & (0x80u >> c)) {
                    int px = x + 2 * c, py = y + 2 * (7 - row);
                    column(surf, px, py, py + 1, colour);
                    column(surf, px + 1, py, py + 1, colour);
                }
    }
}

/* A pad with a shape: everything (see the top). Kept out of wtwave_draw so its frame (the points) is never on the stack
   when stock's draw runs for the other pads. */
static void __attribute__((noinline)) wtwave_paint(uint8_t *w, const uint8_t *dc, const uint8_t *store)
{
    const int32_t *r = (const int32_t *)(w + W_RECT);
    void *surf = *(void *const *)(dc + 4);
    int16_t pts[WAVE_W];
    uint32_t hz[WAVE_W / 4];                      /* the waterfall's horizon (draw_cycle), 0 = nothing in front */
    struct shape_info si;
    if (pad_shape_points(store, SHAPE_NOW, 0, 0, &si) == SHAPE_NONE) {
        si.name = "";                             /* the app task changed the pad since wtwave_draw looked: this frame
                                                     the background only, the next one stock's */
        si.pos = -1;
        si.layers = 0;
    }
    int nl = si.layers < 0 ? 0 : si.layers > SHAPE_LAYERS ? SHAPE_LAYERS : si.layers;
    int steps = nl > 1 ? nl - 1 : 0, wide = r[2] > WAVE_W ? WAVE_W : r[2], n = wide - steps * WF_DX;
    const int32_t plot[4] = {r[0], r[1] + PLOT_LO, r[2], PLOT_HI - PLOT_LO};
    fw_fill(r, PAL_BG, surf);
    if (n >= 1) {
        int32_t peak = 0;                         /* one scale for every layer: the largest point drawn */
        for (int layer = 0; layer <= nl; layer++)
            if (pad_shape_points(store, layer, pts, n, 0) == SHAPE_OK)
                for (int i = 0; i < n; i++)
                    peak = pts[i] > peak ? pts[i] : -pts[i] > peak ? -pts[i] : peak;
        peak = peak < 256 ? 32767 : peak;
        /* layer 1 (a Wavetable's frame 0) at the back, up and right, the last layer in front; each hides what is
           behind it below its line. Drawn front to back against the horizon, which is kept in screen columns (each
           layer starts o steps of WF_DX to the right) */
        for (int i = 0; i < WAVE_W / 4; i++)
            hz[i] = 0;
        for (int layer = nl; layer >= 1; layer--) {
            int o = nl - layer;
            const int32_t fr[4] = {plot[0] + o * WF_DX, plot[1] + o * WF_DY, n, plot[3] - steps * WF_DY};
            if (pad_shape_points(store, layer, pts, n, 0) == SHAPE_OK)
                draw_cycle(surf, fr, pts, n, peak, PAL_FRAMES, 1, (uint8_t *)hz + o * WF_DX);
        }
        int d = (1000 - (si.pos < 0 ? 1000 : si.pos > 1000 ? 1000 : si.pos)) * steps;   /* its depth x 1000 */
        const int32_t cr[4] = {plot[0] + (d * WF_DX + 500) / 1000, plot[1] + (d * WF_DY + 500) / 1000, n,
                               plot[3] - steps * WF_DY};
        if (pad_shape_points(store, SHAPE_NOW, pts, n, 0) == SHAPE_OK)
            draw_cycle(surf, cr, pts, n, peak, PAL_WAVE, 2, 0);
    }
    /* the name over the plot, the position under it, each centred between the corner labels */
    int len = 0;
    while (si.name[len])
        len++;
    text2x(surf, r[0] + (r[2] - 12 * len) / 2, r[1] + r[3] - 21, si.name, PAL_NAME);
    if (si.pos < 0 || *(const int32_t *)(w - VIEW_WAVE + KNOB_BR_PARAM) == P_WT_POS)
        return;                                   /* no Position, or the bottom-right knob shows it ("Pos:", wtknob.c) */
    char pos[8];
    int i = 0, pm = si.pos > 1000 ? 1000 : si.pos;
    if (pm >= 1000)
        pos[i++] = '1';
    if (pm >= 100)
        pos[i++] = (char)('0' + pm / 100 % 10);
    pos[i++] = (char)('0' + pm / 10 % 10);
    pos[i++] = '.';
    pos[i++] = (char)('0' + pm % 10);
    pos[i++] = '%';
    pos[i] = 0;
    text2x(surf, r[0] + (r[2] - 12 * i) / 2, r[1] + 2, pos, PAL_WAVE);
}

/* The widget's draw (vtable [1]): which pads are ours. No locals in memory, so the last line is a real tail call. */
static void wtwave_draw(uint8_t *w, const uint8_t *dc)
{
    unsigned id = *(const uint16_t *)(w + W_PAD), row = id >> 4, col = id & 0xfu;
    if (dc[1] && row < 4u && col < 4u) {         /* the partial pass, and a pad: row < 4 also rejects every id with a
                                                    kind in bits 8.. (id & 0xff00: a sequence's ref...), col < 4 EXT */
        const uint8_t *store = (const uint8_t *)(APP_PADS + row * 0xf0u + col * 0x30u);
        if (pad_shape_points(store, SHAPE_NOW, 0, 0, 0) != SHAPE_NONE) {
            wtwave_paint(w, dc, store);
            return;
        }
    }
    fw_wave_draw(w, dc);                          /* every other pad, and the full pass: stock's, as it was */
}

/* stock's (its fourteen entries and the two words after them), with the draw ours */
static const vfn wtwave_vt[16] = {
    (vfn)0x080c6c35, (vfn)wtwave_draw, (vfn)0x080aeb1d, (vfn)0x080aebab, (vfn)0x080c6955, (vfn)0x080c5c11,
    (vfn)0x080c5d65, (vfn)0x080c5be1, (vfn)0x080c5be5, (vfn)0x080a3317, (vfn)0x080aeb5f, (vfn)0x080a331b,
    (vfn)0x080aec05, (vfn)0x080a3321, 0, 0};

/* wavelabel.c wavelabel_install (the Waveform view's tick, bank 2 live): the widget gets the vtable above if it still
   has stock's. Once per boot (the view is permanent); a vtable already swapped (or anyone else's) is left alone. */
void wtwave_install(uint8_t *view)
{
    uint8_t *w = view + VIEW_WAVE;
    if (*(const uint32_t *)w == WAVE_VT)
        *(const vfn **)w = wtwave_vt;
}
