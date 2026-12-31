/*
 * Sample browser: touch a name to load it. Original 1010music Blackbox, firmware 3.1.9.
 *
 * Stock: the sample browser (app screen 8; the view at GUI + 0x13cb8, built by FUN_080b3950 from the GUI's constructor
 * at 0x0808be78, vtable 0x080f0e10) lists a folder in seven text labels (view + 0x3b4, 0x58 bytes apart, 20 px high,
 * top to bottom at y 130, 110 .. 10: y counts up). The selected entry is always the middle label: FUN_080b2cb0 writes
 * entry sel + r - 3 into label r (an empty text past either end). No label takes a touch (a label's "takes a touch"
 * slot, vtable + 0x1c, returns 0), nor does the view, so a finger on a name does nothing: the knob selects and the Load
 * button (view + 0xa24, id 0x13) loads, through the view's notify FUN_080b3194: a folder ("\" first) opens, a file goes
 * onto the pad (FUN_080a0ac8).
 *
 * This: with bank 2 live, the view's vtable becomes a copy of stock's in which four slots are ours (the vtable word in
 * the view is swapped once by touchload_install, from padcol_draw.c's once-a-frame hook; nothing in bank 1 changes):
 *  - find (+0x28): stock's FUN_080aeb5e first (the buttons, the File menu, the confirm box keep every touch they get
 *    today); only a touch stock gives to nobody, on a label that shows an entry, comes to the view;
 *  - down / move / up (+0x10 / +0x14 / +0x18; the GUI's touch pass FUN_0808b050 calls them with the point and the
 *    finger's id): a tap is a finger that went down on a row, moved 8 px or less, and lifted. Then the tapped entry
 *    becomes the selection as stock's own select-by-name does it (FUN_080b2d48: FUN_080b2cb0, then the knob's position
 *    FUN_080b074c, so the knob goes on from there), and the Load button's own release message (FUN_080a386c: kind 2,
 *    id 0x13) goes up the chain to the notify: the same code as a press of Load, so a folder opens, a file loads, an
 *    unreadable file gets Load's error. A finger that moves further, a second finger on the list, the File menu or the
 *    confirm box up, Load disabled (sample slots full), the list changed under the finger, another screen by the
 *    time it lifts: nothing. After a tap fires, every touch on the list is ignored until all fingers are up (the GUI's
 *    own finger count, GUI + 0x214, is 0 at the next down), so one tap cannot open two levels.
 * The list has no "up one level" row (stock's list skips names starting with '.'); going up is the "^" button (id
 * 0x55), a button as before. Knob, Load, Play, BACK, File: stock's. Preset lists, save and rename are other views.
 * Its notify and its messages go through saveload_ui.c (2.8), which shows the same browser on .clip and .seq files; for
 * the WAV files and the MIDI files both are stock's.
 * State: 12 bytes in the CYBERBOX block's rename slot (rename.c uses its first 8 of 0x40), zero at boot.
 */
#include <stdint.h>
#include "core/j3.h"
#include "pads/padshape.h"

#define FN(addr) ((addr) | 1u)

#define GUI_PTR (*(uint8_t *const volatile *)0x24002e6cu)
#define GUI_FINGERS 0x214u        /* i16: fingers the GUI tracks (the current one not yet counted in its down) */
#define GUI_VIEW (0x280u + 0x34u) /* the screen holder's current view */
#define BROWSER 0x13cb8u          /* GUI + this: the sample browser (literal at 0x0808bf34) */
#define BROWSER_VT 0x080f0e10u

#define W_BOX 0x04u     /* i32 x, y, w, h */
#define W_HIDDEN 0x30u
#define B_ENABLED 0x9cu /* a button that answers a press */
#define L_TEXT 0x31u    /* a label's text */
#define V_ROWS 0x3b4u
#define ROWS 7
#define ROW_SIZE 0x58u
#define ROW_SEL 3       /* the selected entry's row */
#define V_POS 0x6d0u    /* the knob's position in the list: + 0x10 the count */
#define V_COUNT 0x6e0u
#define V_SEL 0x6e8u
#define V_LOAD 0xa24u
#define V_MENU 0xdd0u   /* File's menu */
#define V_BOX 0x20e0u   /* the confirm box (Overwrite / Trim / Delete) */
#define SLOP2 64        /* 8 px, squared */

struct tl {
    uint8_t fid1, lock, row, _r; /* the finger's id + 1 (0: none); touch ignored until all fingers are up; its row */
    int16_t x, y;                /* where it went down */
    int32_t sel, count;          /* the list as it was then */
};
_Static_assert(J3_TOUCH + sizeof(struct tl) <= J3_CCVIS, "the touch state runs into ccvis.c's");

typedef void (*vfn)(void);
#define fw_find ((int (*)(uint8_t *, const int32_t *, uint8_t **))FN(0x080aeb5e))  /* children, then the widget */
#define fw_select ((void (*)(uint8_t *, int, int, int))FN(0x080b2cb0)) /* (view, entry, redraw, preview) */
#define fw_place ((void (*)(uint8_t *, int))FN(0x080b074c))            /* the knob's position := entry */
#define fw_release ((void (*)(uint8_t *))FN(0x080a386c))               /* a button's release message, posted up */

#define I32(v, o) (*(const int32_t *)((v) + (o)))

static struct tl *st(void)
{
    uint8_t *j = j3_block_b2();
    return j ? (struct tl *)(j + J3_TOUCH) : 0;
}

/* the row (0..6) a point is on, if it shows an entry the Load button may take now; else -1 */
static int tl_row(const uint8_t *v, int32_t x, int32_t y)
{
    if (v[W_HIDDEN] || !v[V_MENU + W_HIDDEN] || !v[V_BOX + W_HIDDEN] || v[V_LOAD + W_HIDDEN] ||
        !v[V_LOAD + B_ENABLED] || x < I32(v, W_BOX) || x >= I32(v, W_BOX) + I32(v, W_BOX + 8))
        return -1;
    for (int r = 0; r < ROWS; r++) {
        const uint8_t *l = v + V_ROWS + r * ROW_SIZE;
        int32_t top = I32(l, W_BOX + 4);
        if (y >= top && y < top + I32(l, W_BOX + 12)) {
            int32_t i = I32(v, V_SEL) + r - ROW_SEL;
            return !l[W_HIDDEN] && l[L_TEXT] && i >= 0 && i < I32(v, V_COUNT) ? r : -1;
        }
    }
    return -1;
}

static int far(const struct tl *s, const int32_t *pt)
{
    int32_t dx = pt[0] - s->x, dy = pt[1] - s->y;
    return dx * dx + dy * dy > SLOP2;
}

static int tl_find(uint8_t *v, const int32_t *pt, uint8_t **out)
{
    int got = fw_find(v, pt, out);
    if (!got && tl_row(v, pt[0], pt[1]) >= 0) {
        *out = v;
        got = 1;
    }
    return got;
}

static void tl_down(uint8_t *v, const int32_t *pt, int fid)
{
    struct tl *s = st();
    uint8_t *gui = GUI_PTR;
    if (!s || !gui)
        return;
    if (!*(const int16_t *)(gui + GUI_FINGERS))
        s->fid1 = s->lock = 0; /* every finger was up */
    if (s->lock || s->fid1) {
        s->fid1 = 0;           /* a second finger on the list: not a tap */
        return;
    }
    int r = tl_row(v, pt[0], pt[1]);
    if (r < 0)
        return;
    s->fid1 = (uint8_t)(fid + 1);
    s->row = (uint8_t)r;
    s->x = (int16_t)pt[0];
    s->y = (int16_t)pt[1];
    s->sel = I32(v, V_SEL);
    s->count = I32(v, V_COUNT);
}

static void tl_move(uint8_t *v, const int32_t *pt, int fid)
{
    (void)v;
    struct tl *s = st();
    if (s && s->fid1 && s->fid1 == (uint8_t)(fid + 1) && far(s, pt))
        s->fid1 = 0;           /* a drag: nothing loads */
}

static void tl_up(uint8_t *v, const int32_t *pt, int fid)
{
    struct tl *s = st();
    uint8_t *gui = GUI_PTR;
    if (!s || !gui || !s->fid1 || s->fid1 != (uint8_t)(fid + 1))
        return;
    s->fid1 = 0;
    if (s->lock || far(s, pt) || *(uint8_t *const *)(gui + GUI_VIEW) != v || I32(v, V_SEL) != s->sel ||
        I32(v, V_COUNT) != s->count || tl_row(v, s->x, s->y) != s->row)
        return;
    int i = s->sel + s->row - ROW_SEL;
    s->lock = 1;
    fw_select(v, i, 1, 0);     /* as stock's select-by-name, FUN_080b2d48 */
    fw_place(v + V_POS, i);
    fw_release(v + V_LOAD);    /* Load */
}

int slb_notify(uint8_t *v, const uint16_t *msg);  /* saveload_ui.c */
int slb_message(uint8_t *v, const uint16_t *msg);
void slu_install(uint8_t *gui);

/* stock's 0x080f0e10 (its fourteen slots and the two words after them), with find, down, move, up, the notify and the
   messages ours */
static const vfn touchload_vt[16] = {
    (vfn)0x080b3d7d, (vfn)0x080b3e3d, (vfn)0x080aeb1d, (vfn)0x080aebab, (vfn)tl_down, (vfn)tl_move,
    (vfn)tl_up, (vfn)0x080a3711, (vfn)0x080a3715, (vfn)0x080a3317, (vfn)tl_find, (vfn)0x080a331b,
    (vfn)slb_notify, (vfn)slb_message, 0, 0};

/* padcol_draw.c padcol_clut_b2 (theme.c's compose hook, once a GUI frame, bank 2 live): the browser gets the vtable
   above while it still has stock's, and the other views what saveload_ui.c puts in them once. One compare a frame from
   then on. */
void touchload_install(uint8_t *gui)
{
    if (gui && *(const uint32_t *)(gui + BROWSER) == BROWSER_VT) {
        *(const vfn **)(gui + BROWSER) = touchload_vt;
        slu_install(gui);
    }
}
