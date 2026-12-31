/*
 * The pad editing view's header on a pad with a shape (an Oscillator or a Wavetable pad; padshape.c): its name and a
 * small live picture of the wave it plays (a Wavetable's at the pad's Position). Original 1010music Blackbox, firmware
 * 3.1.9. Flash bank 2, leaf code: it calls only stock at fixed addresses and bank 2. Reached from the view's draw
 * (wavetable_b2.c padview_draw_b2, through bank 1's stub padview_draw only with bank 2 live) and from the end of wt_gui_step (wt_voice.c, once a GUI
 * frame). Research 12-21, emulated (test_wtshape.py):
 *
 * THE HEADER: the pad editing view (vtable 0x080f1284, GUI + 0x732d8) has two header bars at the same place (0, 182,
 * 320, 38; the GUI's y runs up): + 0x34 with the name box + 0xad0 (87, 182, 185, 38) between the mode icon and the play
 * button, and + 0x3ac with a wider box + 0xb70 (87, 182, 233, 38) and no play button. The refresh (message 0x66,
 * FUN_080b892c) shows + 0x3ac when the pad's slot record reads 0xffff, else + 0x34. Both boxes are text buttons
 * (0x080efe48) drawn on the FULL pass (dc[0]): body colour + 0x8c, + 0x8d while pressed (+ 0x96), and their label
 * (+ 0x34: text + 0x31, colour + 0x53) centred in the 12 x 16 font. On a Wavetable pad stock's label is empty.
 * HOW A FRAME IS DRAWN (FUN_0808b2d0): the view's tick (vtable [0]) ORs every widget's dirty bytes into flags[2]
 * (+ 0x31 -> full, + 0x32 -> partial); a full pass clears the surface, draws the whole tree with dc {1, 0} and puts it
 * on layer 0; a partial pass does the same with dc {0, 1} onto layer 1, which lies over layer 0 (index 0 =
 * transparent). Each pass redraws its layer from nothing, so what is drawn here is never left stale on the layer it goes
 * to: it is redrawn whenever that layer is.
 * SO: on a pad with a shape the visible box is drawn again here on the PARTIAL pass (layer 1, over stock's box): its
 * body, the name (the pad's own name when it has one, as stock's label holds it, else the shape's) and a small scope
 * with the cycle (a Wavetable's at the pad's Position). A partial pass already follows every turn of a row's knob;
 * wts_poll asks for one more whenever what this would draw changes (Wave, Position, the table becoming ready or not; an
 * Oscillator's Shape, Width, Sync, FM, FM Ratio; the press, the bar, the pad), read from the app's own store, which the
 * app task updates a frame or so after the knob. A pad without a shape draws nothing here and asks for nothing: pixel
 * for pixel stock. Layer 0 is never touched.
 * Cost (emulated, test_wtshape.py): the poll ~4,000 instructions a frame (~4,500 on an Oscillator pad); a partial pass
 * ~50k more than stock's on a Wavetable pad, ~58k on an Oscillator pad (stock's line function, pixel by pixel). Stack:
 * header_paint's frame only on a pad with a shape (the same depth for both); with bank 2 live every pad's draw runs
 * 16 B deeper (padview_draw_b2 around stock's; without bank 2 the stub goes to stock's draw itself).
 */
#include <stdint.h>
#include "pads/padshape.h"
#include "wavetable/wt_voice.h"

#define FN(addr) ((addr) | 1u)
typedef int (*setting_fn)(const void *store, int param);
typedef const uint8_t *(*cell_fn)(uint8_t *app, const void *ref);
typedef void (*rect_fn)(const int32_t *rect, int colour, void *canvas);
typedef void (*line_fn)(const int32_t *p0, const int32_t *p1, int colour, void *canvas);
typedef void (*text_fn)(const char *text, const int32_t *rect, int colour, void *canvas);
#define fw_setting   ((setting_fn)FN(0x08093e9c))
#define fw_pad_store ((cell_fn)FN(0x08098d0c))      /* app, {tag, row << 4 | col} -> the pad's settings store */
#define fw_fill      ((rect_fn)FN(0x0808ea22))
#define fw_line      ((line_fn)FN(0x0808ea7e))      /* {x, y}, {x, y}, colour, canvas: stock's, pixel by pixel */
#define fw_text16    ((text_fn)FN(0x0808ee54))      /* the 12 x 16 font the header's label uses (size 0x10) */

#define APP          ((uint8_t *)0x24020088u)
#define APP_SCREEN   0x8ca4      /* 0x18 + page while the pad editing view is up */
#define GUI_PTR      (*(uint8_t *const volatile *)0x24002e6cu)
#define GUI_PADVIEW  0x732d8
#define VT_PADVIEW   0x080f1284u
#define PV_REF       0xd810      /* {tag, row << 4 | col} of the view's pad */
#define PV_BAR_NAME  0x34
#define PV_BAR_BOX   0x3ac
#define PV_NAME      0xad0
#define PV_BOX       0xb70
#define W_RECT       0x04        /* i32 x, y, w, h */
#define W_HIDDEN     0x30
#define W_PARTIAL    0x32        /* partial redraw wanted (collected by the button's tick 0x080a3d02) */
#define BTN_FILL     0x8c
#define BTN_FILL_ON  0x8d
#define BTN_ON       0x96
#define BTN_LABEL    0x34
#define LBL_TEXT     0x31
#define LBL_COLOUR   0x53

static const uint16_t name_id[3] = {0x185, 0x187, 0x18a};   /* name.c: the pad's own name, four characters a word */

#define PAL_BG       2           /* the screens' background (#141414 on Stock) */
#define PAL_DIM      25          /* the scope's axis */
#define PAL_WAVE     5           /* stock's waveform colour */
#define PAL_WAVE_LO  26          /* its darker shade, under the line */

struct wts_state {
    uint32_t sig;                /* what the header last asked to be drawn; 0 = nothing of ours */
};
_Static_assert(sizeof(struct wts_state) <= WTA_SHAPE_BYTES, "the header's state outgrew its room (wt_voice.h)");

#define SCOPE_MAX 128            /* points: the widest scope (bar + 0x3ac's 233 px box) has 120 */

/* n points (-32767..32767) across r = {x, y, w, h} (y up), each fitted to the cycle's own peak: a line in `line`, each
   column filled from the centre to it first in `fill`. Every pixel stays inside r. */
static void cycle_draw(const int16_t *pts, int n, const int32_t *r, int line, int fill, void *canvas)
{
    int32_t peak = 0;
    for (int i = 0; i < n; i++)
        peak = pts[i] > peak ? pts[i] : -pts[i] > peak ? -pts[i] : peak;
    peak = peak < 256 ? 32767 : peak;             /* a (near) silent cycle: a flat line, not noise blown up */
    int32_t half = (r[3] - 1) / 2, mid = r[1] + half;
    int32_t prev[2], p[2], c[2];
    for (int i = 0; i < n; i++) {
        int32_t v = pts[i] * half;
        p[0] = r[0] + (n > 1 ? i * (r[2] - 1) / (n - 1) : 0);
        p[1] = mid + (v >= 0 ? (v + peak / 2) / peak : -((-v + peak / 2) / peak));
        if (p[1] != mid) {
            c[0] = p[0];
            c[1] = mid;
            fw_line(c, p, fill, canvas);
        }
        if (i)
            fw_line(prev, p, line, canvas);
        prev[0] = p[0];
        prev[1] = p[1];
    }
}

static uint8_t *header_box(uint8_t *view)     /* the box the refresh left visible, or 0 */
{
    uint8_t *box = !view[PV_BAR_NAME + W_HIDDEN] ? view + PV_NAME : !view[PV_BAR_BOX + W_HIDDEN] ? view + PV_BOX : 0;
    return box && !box[W_HIDDEN] ? box : 0;
}

/* name.c name_get's test: the pad has a name of its own (then stock's label, set by rename.c pn_header, holds it) */
static int has_name(const void *store)
{
    int n = 0;
    for (int k = 0; k < 3; k++) {
        uint32_t w = (uint32_t)fw_setting(store, name_id[k]);
        for (int b = 0; b < 4; b++, w >>= 8) {
            unsigned ch = w & 0x7fu;
            if (ch < ' ' || ch > '~')
                return n;
            n |= ch != ' ';
        }
    }
    return n;
}

/* What the header would show now, as one word; 0 = nothing of ours */
static uint32_t header_sig(uint8_t *view, uint8_t **boxp)
{
    const uint8_t *store = fw_pad_store(APP, view + PV_REF);
    struct shape_info si;
    uint8_t *box = *boxp = header_box(view);
    if (!box || pad_shape_points(store, SHAPE_NOW, 0, 0, &si) == SHAPE_NONE)
        return 0;
    uint32_t s = si.sig;
    const uint32_t in[3] = {(uint32_t)(box[BTN_ON] != 0) | (uint32_t)(box == view + PV_BOX) << 1,
                            *(const uint16_t *)(view + PV_REF + 4), (uint32_t)fw_setting(store, name_id[0])};
    for (int i = 0; i < 3; i++)
        s = (s ^ in[i]) * 0x01000193u;
    return s | 1u;
}

/* wt_gui_step's last step, once a GUI frame (before the frame's tick): what the header would show changed -> one
   partial pass, through the box's own dirty byte. Nothing while another screen is up (showing the view again redraws
   it whole). The first name word only: a rename sends the refresh 0x66, which dirties both bars. */
void wts_poll(uint8_t *area)
{
    uint8_t *gui = GUI_PTR;
    unsigned screen = APP[APP_SCREEN];
    if (!gui || screen - 0x18u > 5u)
        return;
    uint8_t *view = gui + GUI_PADVIEW, *box;
    if (*(const uint32_t *)view != VT_PADVIEW)
        return;
    struct wts_state *st = (struct wts_state *)(area + WTA_SHAPE);
    uint32_t sig = header_sig(view, &box);
    if (sig == st->sig)
        return;
    st->sig = sig;
    if (box)
        box[W_PARTIAL] = 1;                       /* collected by its own tick into the frame's partial flag */
}

/* A pad with a shape: the box again over stock's - body, name, scope. Kept out of wts_header_draw so its frame (the
   points) is on the stack only for those pads. */
static void __attribute__((noinline)) header_paint(uint8_t *box, const uint8_t *store, const uint8_t *dc)
{
    const int32_t *r = (const int32_t *)(box + W_RECT);
    int32_t sw = r[2] - 111;                      /* the name the left part: 8 characters of the 12 x 16 font */
    sw = sw < 48 ? 48 : sw > SCOPE_MAX + 2 ? SCOPE_MAX + 2 : sw;
    const int32_t sc[4] = {r[0] + r[2] - 4 - sw, r[1] + 4, sw, r[3] - 8};
    const int32_t in[4] = {sc[0] + 1, sc[1] + 2, sc[2] - 2, sc[3] - 4};
    const int32_t axis[4] = {in[0], in[1] + (in[3] - 1) / 2, in[2], 1};
    int16_t pts[SCOPE_MAX];
    struct shape_info si;
    int got = pad_shape_points(store, SHAPE_NOW, pts, in[2], &si);
    if (got == SHAPE_NONE)
        return;                                   /* the app task changed the pad since wts_header_draw looked */
    void *canvas = *(void *const *)(dc + 4);
    const uint8_t *label = box + BTN_LABEL;
    const char *name = has_name(store) ? (const char *)label + LBL_TEXT : si.name;
    const int32_t at[4] = {r[0] + 6, r[1] + (r[3] - 16) / 2, sc[0] - 4 - (r[0] + 6), 16};
    fw_fill(r, box[BTN_ON] ? box[BTN_FILL_ON] : box[BTN_FILL], canvas);
    fw_text16(name, at, label[LBL_COLOUR], canvas);
    fw_fill(sc, PAL_BG, canvas);
    fw_fill(axis, PAL_DIM, canvas);
    if (got == SHAPE_OK)
        cycle_draw(pts, in[2], in, PAL_WAVE, PAL_WAVE_LO, canvas);
}

/* The view's draw (wavetable_b2.c padview_draw_b2, after stock's FUN_080aeaf8): on the partial pass, on a pad with a shape,
   header_paint. The scope: the right part of the box, 4 px in (74 x 30 on bar + 0x34, 122 x 30 on bar + 0x3ac), its
   axis, the cycle filled under its line; only the axis while the shape is not there. Every other pad: nothing, with no
   frame of header_paint's on the stack. */
void wts_header_draw(uint8_t *view, const uint8_t *dc)
{
    uint8_t *box;
    if (!dc[1] || !(box = header_box(view)))
        return;                                   /* layer 1 only, a header shown */
    const uint8_t *store = fw_pad_store(APP, view + PV_REF);
    if (pad_shape_points(store, SHAPE_NOW, 0, 0, 0) != SHAPE_NONE)
        header_paint(box, store, dc);
}
