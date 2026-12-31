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
 * value, so it is not drawn again under the plot (it would run into both bottom labels); and with the top knobs bound
 * too ("Sweep:" / "Decay:", "Width:" / "Sub:") the name is the bottom-left knob's value, so it is not drawn over the
 * plot either (it would run into both top labels).
 * The pad's live store is read every frame: a turn of Wave or Position on the pad page shows on the next frame. A
 * table not drawn whole yet (the GUI draws a part of it per GUI frame) shows the name and Position only.
 * Cost (emulated, test_wtwave.py; instructions, not timed on the unit): a Wavetable pad's partial pass of the whole view
 * ~675k instructions with its frames kept (struct wview below; ~875k without), an Oscillator pad's ~590k, against
 * ~530k for stock's empty pad, every GUI frame while the screen is up; its stack under the view's draw ~1.3 KB for
 * either (wtwave_paint's frame: the points and the horizon) against stock's ~0.4 KB, on the GUI task's 8 KB.
 * Every other pad: stock's draw, at stock's depth.
 */
#include <stdint.h>
#include "core/j3.h"
#include "pads/padshape.h"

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
#define KNOB_TL_PARAM (0x670 + 0x14)   /* the view's top-left knob's id (wtknob.c binds Sweep / Width there) */
#define P_WT_POS     0x192
#define P_WT_SWEEP   0x193
#define P_OSC_WIDTH  0x13e
#define FONT         (*(const uint8_t *const *)0x240000d0u)   /* stock's 6 x 8 font (FUN_0808f23c): 8 bytes a glyph */
#define APP_PADS     (0x24020088u + 0x1840u)                  /* + row x 0xf0 + col x 0x30 */

/* A shape's layers (a Wavetable's 8 frames) do not depend on its Position, so their points are kept in the J3 block
   (J3_WVIEW) by the shape's layer key (shape_info.lkey: a Wavetable's table + 1), their count and n, with their largest
   |point|: a frame then works out only the cycle at the Position, and draws the layers from what is kept. Used only
   while the shape's table is there (the info call SHAPE_OK, as each layer's would be), filled by the same calls the
   peak pass made, so the picture is the one drawn without it, point for point. Not whole (a layer not SHAPE_OK), no
   J3 block, or more points than fit: the frame is drawn as it was, nothing kept. */
struct wview {
    uint32_t key;                /* lkey << 16 | layers << 12 | n of the points below; 0 = none */
    int32_t peak;                /* the largest |point| among them */
    int16_t pts[(J3_WVIEW_BYTES - 8u) / 2u];   /* layer L's n points at (L - 1) x n */
};
_Static_assert(sizeof(struct wview) <= J3_WVIEW_BYTES, "j3.h gives the Waveform screen J3_WVIEW_BYTES");
#define WV_PTS ((int)(sizeof(((struct wview *)0)->pts) / 2u))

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
    int st = pad_shape_points(store, SHAPE_NOW, 0, 0, &si);
    if (st == SHAPE_NONE) {
        si.name = "";                             /* the app task changed the pad since wtwave_draw looked: this frame
                                                     the background only, the next one stock's */
        si.pos = -1;
        si.layers = 0;
        si.lkey = 0;
    }
    int nl = si.layers < 0 ? 0 : si.layers > SHAPE_LAYERS ? SHAPE_LAYERS : si.layers;
    int steps = nl > 1 ? nl - 1 : 0, wide = r[2] > WAVE_W ? WAVE_W : r[2], n = wide - steps * WF_DX;
    const int32_t plot[4] = {r[0], r[1] + PLOT_LO, r[2], PLOT_HI - PLOT_LO};
    fw_fill(r, PAL_BG, surf);
    if (n >= 1) {
        uint32_t key = st == SHAPE_OK && si.lkey && si.lkey < 0x10000u && nl >= 1 && nl * n <= WV_PTS && n < 0x1000
                           ? si.lkey << 16 | (uint32_t)nl << 12 | (uint32_t)n : 0u;
        uint8_t *j = key ? j3_block_b2() : 0;    /* (an Oscillator has no key: nothing of the Wavetable's read) */
        struct wview *wv = j ? (struct wview *)(j + J3_WVIEW) : 0;
        if (wv && key && wv->key != key) {        /* kept for another shape (or none): the layers' points again */
            int32_t lp = 0;
            wv->key = 0;
            for (int layer = 1; layer <= nl; layer++) {
                int16_t *q = wv->pts + (layer - 1) * n;
                if (pad_shape_points(store, layer, q, n, 0) != SHAPE_OK)
                    break;
                for (int i = 0; i < n; i++)
                    lp = q[i] > lp ? q[i] : -q[i] > lp ? -q[i] : lp;
                if (layer == nl) {
                    wv->peak = lp;
                    wv->key = key;
                }
            }
        }
        int kept = wv && key && wv->key == key, now_ok = 0;
        int32_t peak = 0;                         /* one scale for every layer: the largest point drawn */
        if (kept) {
            peak = wv->peak;
            now_ok = pad_shape_points(store, SHAPE_NOW, pts, n, 0) == SHAPE_OK;   /* pts keeps it till the end */
            for (int i = 0; now_ok && i < n; i++)
                peak = pts[i] > peak ? pts[i] : -pts[i] > peak ? -pts[i] : peak;
        } else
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
            if (kept)
                draw_cycle(surf, fr, wv->pts + (layer - 1) * n, n, peak, PAL_FRAMES, 1, (uint8_t *)hz + o * WF_DX);
            else if (pad_shape_points(store, layer, pts, n, 0) == SHAPE_OK)
                draw_cycle(surf, fr, pts, n, peak, PAL_FRAMES, 1, (uint8_t *)hz + o * WF_DX);
        }
        int d = (1000 - (si.pos < 0 ? 1000 : si.pos > 1000 ? 1000 : si.pos)) * steps;   /* its depth x 1000 */
        const int32_t cr[4] = {plot[0] + (d * WF_DX + 500) / 1000, plot[1] + (d * WF_DY + 500) / 1000, n,
                               plot[3] - steps * WF_DY};
        if (kept ? now_ok : pad_shape_points(store, SHAPE_NOW, pts, n, 0) == SHAPE_OK)
            draw_cycle(surf, cr, pts, n, peak, PAL_WAVE, 2, 0);
    }
    /* the name over the plot, the position under it, each centred between the corner labels; not where the bottom-left
       knob's line shows the name and the top knobs are bound (wtknob.c) */
    int len = 0, tl = *(const int32_t *)(w - VIEW_WAVE + KNOB_TL_PARAM);
    while (si.name[len])
        len++;
    if (tl != P_WT_SWEEP && tl != P_OSC_WIDTH)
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

/*
 * 2.6: a Slicer / ChopShop slice's Direction (slicedir.h) on the waveform. Only for a pad whose store holds a Direction
 * word (one is added only for a slice that is not Forward, chopmode_b2.c chop_dir_set): every other pad tail-calls
 * stock's draw as before. For such a pad stock draws first, all of it; then, per slice that is not Forward and on
 * screen, between its markers (columns xa + 1 .. xb - 1, xa / xb the columns of its start and of the next slice's start
 * or the file's end, FUN_080c6310's own arithmetic):
 * - Reversed: the slice MIRRORED, column x showing stock's column xa + xb - x. Taken from the widget's tiles (stock's
 *   80-column bitmaps of the waveform alone, no marker or playhead in them), and only where the frame still holds the
 *   tile's own pixel, so every marker, flag and playhead pixel stock drew on top stays (their palette indices, 3 / 0x20 /
 *   0x04 / 0x03, are never the tiles' 7 / 8 / 0x11). All or nothing, per slice and per frame: when one of its columns
 *   on screen has its source in no ready tile (past the tiles' window, about 400 columns: a slice far longer than the
 *   screen at a deep zoom, its mirror centre off screen; or a tile still waiting for its peaks), the whole slice stays
 *   as stock drew it (Forward) with an "R" mark, like the "G" / "?" ones, at its first column on screen. The next frame
 *   that has every source ready draws it mirrored again, without the "R". Never a mix of mirrored and Forward columns.
 *   The playhead line stays stock's: its column (+0x23c) is also the stopped view's centre line (follow mode keeps it
 *   at the centre column, FUN_080c6c34 @0x080c6dc2), so it is not moved.
 * - Glitch: a "G", Random: a "?" (rolled at every start), in white near the slice's top, when the slice is wide enough.
 * The pad's store is read every frame, so a Direction change, a re-chop, a marker move, a zoom or a scroll shows on the
 * next frame. Nothing is kept between frames.
 */
#include "chop/slicedir.h"
#define W_LEN        0x158           /* i32 the file's frames */
#define W_ZOOM       0x168           /* float frames a column */
#define W_SLICES     0x184           /* {u32 *starts, u32 count}: the slice starts in frames */
#define W_X0         0x240           /* i32 the centre's column */
#define W_CENTRE     0x244           /* i32 the centre's frame */
#define W_TILES      0x40            /* 7 tiles of 0x24: a surface {buf, u16 w, u16 h, fmt, orient}, i32 x @0x14, ...*/
#define T_X          0x14
#define T_VIS        0x20
#define T_PEND       0x21
#define N_TILES      7
#define TILE_W       80
#define SD_MAXSL     DIR_SLICES
#define PAL_MARK     15

/* the store's Direction words (slicedir.h) into wd; 0 when it has none. They are the run at the store's end
   (stretch_dsp.c dir_word): a store without one stops at its last entry. */
static uint32_t sd_words(const uint8_t *store, uint32_t *wd)
{
    const uint16_t *en = *(const uint16_t *const *)(store + 4);
    unsigned c = *(const uint16_t *)(store + 10);
    uint32_t any = 0;
    for (int k = 0; k < 8; k++)
        wd[k] = 0;
    while (c--) {
        unsigned id = en[c * 4];
        int k = 0;
        if (id - 0x111u > 0x17bu - 0x111u)
            break;
        while (k < 8 && slicedir_word[k] != id)
            k++;
        if (k == 8)
            break;
        wd[k] = *(const uint32_t *)(en + c * 4 + 2);
        any |= wd[k];
    }
    return any;
}

/* FUN_080c6310: a frame's column */
static int sd_col(const uint8_t *w, int32_t f)
{
    return (int)((float)(f - *(const int32_t *)(w + W_CENTRE)) / *(const float *)(w + W_ZOOM)) +
           *(const int32_t *)(w + W_X0);
}

/* the first ready tile (in the widget's order) holding column x, its bitmap column in *c, or 0; and in *run how many
   columns from x on, a step s (+1 / -1) at a time, that tile stays the first ready one holding the column: an earlier
   tile that starts on the way ends the run. A run so needs one lookup, not one a column. */
static const uint8_t *sd_run(const uint8_t *w, int x, int s, int *c, int *run)
{
    const uint8_t *f = 0;
    int n = 0x7fffffff;
    for (int k = 0; k < N_TILES; k++) {
        const uint8_t *t = w + W_TILES + 0x24 * k;
        int tx = *(const int32_t *)(t + T_X), e;
        if (!t[T_VIS] || t[T_PEND] || *(const uint16_t *)(t + 4) != TILE_W || t[8] != 5 || t[9] != 1)
            continue;
        if (x >= tx && x < tx + TILE_W) {
            f = t;
            *c = x - tx;
            e = s > 0 ? tx + TILE_W - x : x - tx + 1;
            n = e < n ? e : n;
            break;
        }
        e = s > 0 ? tx - x : x - tx - (TILE_W - 1);  /* the columns before this earlier tile takes over (<= 0: never) */
        n = e > 0 && e < n ? e : n;
    }
    *run = n;
    return f;
}

/* slice k's columns and Direction; 0 when it is Forward or has no column inside */
static int sd_slice(const uint8_t *w, const uint32_t *wd, int k, int *xa, int *xb)
{
    const uint32_t *st = *(const uint32_t *const *)(w + W_SLICES);
    int n = *(const int32_t *)(w + W_SLICES + 4);
    int d = (int)(wd[k >> 4] >> ((k & 15) * 2)) & 3;
    if (!d)
        return 0;
    *xa = sd_col(w, (int32_t)st[k]);
    *xb = sd_col(w, k + 1 < n ? (int32_t)st[k + 1] : *(const int32_t *)(w + W_LEN));
    return *xb - *xa >= 2 ? d : 0;
}

/* one column of a Reversed slice, th rows from the top: the frame's pixel ps, where it is still the forward tile's
   own (pf), becomes the mirrored tile's (pf + dm). Its own function, so the loop keeps every pointer in a register. */
static void __attribute__((noinline)) sd_column(uint8_t *ps, const uint8_t *pf, int dm, unsigned sw, unsigned th)
{
    do {
        unsigned v = *pf;
        if (*ps == v)
            *ps = pf[dm];
        pf += TILE_W;
        ps += sw;
    } while (--th);
}

/* Clean and invalidate the D-cache lines of rows x n bytes at a, stride apart (DCCIMVAC, then DSB). The surface and the
   tiles are in SDRAM, MPU region 8 (RASR 0x13030033, set at boot by 0x08078d06: write-back, no write-allocate), where
   only a read brings a line into the D-cache, and the DMA2D blits, fills and converts them in SDRAM: sd_column's reads
   are the only CPU reads of these buffers (euclid_draw.c: stock only writes them). Every line they brought in leaves
   the cache here, its stores (the mirrored pixels, the G / ? marks) written back, so neither the next blit nor a CPU
   store meets a cached copy. A line shared with the next row or another buffer is only written back and dropped. */
#define DCCIMVAC (*(volatile uint32_t *)0xe000ef70u)
static void __attribute__((noinline)) sd_uncache(uint32_t a, uint32_t n, uint32_t stride, unsigned rows)
{
    __asm volatile("dsb" ::: "memory");
    do {                                              /* two lines a turn: a line past the end is only written back */
        uint32_t p = a & ~31u, e = a + n;
        do {
            DCCIMVAC = p;
            DCCIMVAC = p + 32u;
            p += 64u;
        } while (p < e);
        a += stride;
    } while (--rows);
    __asm volatile("dsb" ::: "memory");
}

/* A Reversed slice's columns lo..hi (all on the surface l), column x showing xs - x. Pass 0: can every one be mirrored
   (it and its source in ready tiles of one height inside the surface, or it is its own source)? Pass 1, only then:
   mirror them, the surface lines read leaving the cache here and each tile's columns read recorded in t (tlo[7],
   thi[7]). Run by run: a column and its source keep their tiles until one of them ends. 1 when mirrored, 0 when
   nothing was drawn. Its own function, so sd_draw's loop over the slices keeps its registers. */
static int __attribute__((noinline)) sd_rev(const uint8_t *w, const uint8_t *l, int lo, int hi, int xs, uint8_t *t)
{
    const int32_t *r = (const int32_t *)(w + W_RECT);
    unsigned sw = *(const uint16_t *)(l + 4), sh = *(const uint16_t *)(l + 6), utop = sh;
    uint8_t *buf = *(uint8_t *const *)l;
    int ulo = 0x7fffffff, uhi = -1;                   /* the surface columns read, their top row */
    for (int go = 0; go < 2; go++)
        for (int x = lo; x <= hi;) {
            int cf, cm, nf, nm, m = xs - x;
            if (m == x) {
                x++;
                continue;
            }
            const uint8_t *tf = sd_run(w, x, 1, &cf, &nf), *tm = tf ? sd_run(w, m, -1, &cm, &nm) : 0;
            unsigned th = tm ? *(const uint16_t *)(tf + 6) : 0;
            if (!tm || th != *(const uint16_t *)(tm + 6) || r[1] < 0 || r[1] + (int)th > (int)sh)
                return 0;                             /* only in pass 0: pass 1 finds the same runs */
            nf = nf < nm ? nf : nm;
            nf = nf < hi - x + 1 ? nf : hi - x + 1;
            if (go && th) {
                unsigned top = sh - (unsigned)r[1] - th;
                const uint8_t *pf = *(const uint8_t *const *)tf + cf, *pm = *(const uint8_t *const *)tm + cm;
                uint8_t *ps = buf + top * sw + (unsigned)(r[0] + x);
                for (int i = 0; i < nf; i++)
                    if (m - i != x + i)
                        sd_column(ps + i, pf + i, (int)(pm - i - (pf + i)), sw, th);
                ulo = r[0] + x < ulo ? r[0] + x : ulo;
                uhi = r[0] + x + nf - 1 > uhi ? r[0] + x + nf - 1 : uhi;
                utop = top < utop ? top : utop;
                unsigned a = (unsigned)((tf - (w + W_TILES)) / 0x24), b = (unsigned)((tm - (w + W_TILES)) / 0x24);
                t[a] = cf < t[a] ? (uint8_t)cf : t[a];
                t[N_TILES + a] = cf + nf - 1 > t[N_TILES + a] ? (uint8_t)(cf + nf - 1) : t[N_TILES + a];
                t[b] = cm - nf + 1 < t[b] ? (uint8_t)(cm - nf + 1) : t[b];
                t[N_TILES + b] = cm > t[N_TILES + b] ? (uint8_t)cm : t[N_TILES + b];
            }
            x += nf;
        }
    if (uhi >= ulo)                                   /* every surface line read: rows utop .. sh - r[1] - 1 */
        sd_uncache((uint32_t)buf + utop * sw + (unsigned)ulo, (unsigned)(uhi - ulo + 1), sw,
                   sh - (unsigned)r[1] - utop);
    return 1;
}

static void sd_draw(uint8_t *w, const uint8_t *dc, const uint32_t *wd)
{
    const int32_t *r = (const int32_t *)(w + W_RECT);
    const uint8_t *l = *(const uint8_t *const *)(dc + 4);
    int n = *(const int32_t *)(w + W_SLICES + 4), xa, xb;
    n = !*(const uint32_t *const *)(w + W_SLICES) || n < 0 ? 0 : n > SD_MAXSL ? SD_MAXSL : n;
    fw_wave_draw(w, dc);
    if (l[8] != 5 || l[9] != 1)
        return;
    unsigned sw = *(const uint16_t *)(l + 4), sh = *(const uint16_t *)(l + 6);
    int x0 = r[0] < 0 ? 0 : r[0], x1 = r[0] + r[2] > (int)sw ? (int)sw : r[0] + r[2];
    uint8_t tlo[2 * N_TILES], *thi = tlo + N_TILES;   /* each tile's columns read (none: tlo > thi) */
    for (int t = 0; t < N_TILES; t++)
        tlo[t] = TILE_W, thi[t] = 0;
    for (int k = 0; k < n; k++) {
        int d = sd_slice(w, wd, k, &xa, &xb), a = xa;   /* a + 2: the mark's column */
        if (!d)
            continue;
        if (d == 1) {
            int lo = xa + 1, hi = xb - 1;
            lo = lo < x0 - r[0] ? x0 - r[0] : lo;
            hi = hi > x1 - 1 - r[0] ? x1 - 1 - r[0] : hi;
            if (lo > hi)
                continue;                             /* not on screen */
            if (sd_rev(w, l, lo, hi, xa + xb, tlo))
                continue;
            a = lo - 1;                               /* not all: Forward, an "R" at its first column on screen */
        }
        static const char mark[4] = {0, 'R', 'G', '?'};
        int gx = r[0] + a + 2, gy = r[1] + 110;
        if (xb - a < 10 || gx < x0 || gx + 6 > x1 || gy < 0 || gy + 8 > (int)sh)
            continue;
        const uint8_t *g = FONT + ((unsigned)mark[d] - 0x20u) * 8u;
        for (int row = 0; row < 8; row++)
            for (int c = 0; c < 6; c++)
                if (g[row] & (0x80u >> c))
                    column((void *)l, gx + c, gy + 7 - row, gy + 7 - row, PAL_MARK);
    }
    for (int t = 0; t < N_TILES; t++)                 /* every tile line read: its columns, or the whole tile */
        if (tlo[t] <= thi[t]) {
            const uint8_t *tl = w + W_TILES + 0x24 * t;
            uint32_t tb = *(const uint32_t *)tl;
            unsigned th = *(const uint16_t *)(tl + 6), nc = thi[t] - tlo[t] + 1u;
            if (nc >= 40u)
                sd_uncache(tb, TILE_W * th, 0, 1);
            else
                sd_uncache(tb + tlo[t], nc, TILE_W, th);
        }
}

/* a Direction word that is not 0 at the store's end (sd_words' walk, in registers: no frame) */
static inline __attribute__((always_inline)) int sd_has(const uint8_t *store)
{
    const uint16_t *en = *(const uint16_t *const *)(store + 4);
    unsigned c = *(const uint16_t *)(store + 10);
    while (c--) {
        unsigned id = en[c * 4];
        int k = 0;
        if (id - 0x111u > 0x17bu - 0x111u)
            return 0;
        while (k < 8 && slicedir_word[k] != id)
            k++;
        if (k == 8)
            return 0;
        if (*(const uint32_t *)(en + c * 4 + 2))
            return 1;
    }
    return 0;
}

/* stock's draw, then the Directions, in its own frame (the words) */
static void __attribute__((noinline)) sd_paint(uint8_t *w, const uint8_t *dc, const uint8_t *store)
{
    uint32_t wd[8];
    sd_words(store, wd);
    sd_draw(w, dc, wd);
}

/* a pad with no shape: stock's draw as a tail call when it has no Direction word (no frame here either), else
   sd_paint */
static void __attribute__((noinline)) sd_route(uint8_t *w, const uint8_t *dc, const uint8_t *store)
{
    if (sd_has(store))
        sd_paint(w, dc, store);
    else
        fw_wave_draw(w, dc);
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
        sd_route(w, dc, store);                   /* stock's draw, then any slice that is not Forward (2.6) */
        return;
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
