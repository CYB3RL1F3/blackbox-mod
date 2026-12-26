/*
 * LIVE REC's screens (liverec.h). Original 1010music Blackbox, firmware 3.1.9. Flash bank 2: it runs only with bank 2
 * live (theme.c's frame hook through wavetable_b2.c, seqpage.c's MOD view); without bank 2 every list is stock's.
 *
 * THE SOURCE LIST (the pad MOD page, registry list 0x53). Bank 1's table stays stock's 17 names (duck.c); here the
 * registry entry is pointed at an 18-name copy in the J3 block (lr_state.ui): the 17 names it held, then "LREC"
 * (LR_ROW). Only the MOD view reads list 0x53 (stock's two list calls 0x080b78fc / 0x080b790e, seqpage.c's build). Its
 * count is 18 on a pad's page (its parameters and its FX 1-4 sends) and 17 on any other page (a sequence's), where LREC
 * could not play; seqpage.c sets it before each build of the page's rows (stock's list widget copies it then). seqpage.c catches the pick of row 17 before stock's notify: stock's index -> code table (0x0809a69c)
 * has 17 entries and never sees index 17.
 * THE TAKE ROW (seqpage.c, under an LREC slot's Source): a registry list per slot (take_id), two names: the take's
 * state (lr_ui_state) and "Clear".
 * THE PAD VIEW. Stock shows a knob's three mod slots as three small boxes beside it (view + 0xd09c + knob * 0xdc +
 * (2 - slot) * 0x38: FUN_080a4ff6 hands FUN_080b7d78 the slots' codes last first; palette 1 empty, 10 used; drawn by the
 * box's own draw 0x080a373a / clipped 0x080a3720 on the full pass). An LREC slot's box: outlined red while its take is armed, red while it records; every other box, and
 * every box when no lane is in use, keeps stock's vtable and stock's pixels. The box gets this file's vtable only while it
 * is marked, so a clipped redraw (a knob turned while recording) draws the mark too.
 * The played value on the knob: ccvis.c, which reads an LREC slot's lane like a MIDI source.
 * CPU: GUI task only. Once a frame seqpage.c's sqp_frame calls lrui_marks with the J3 block it already holds (no second
 * lookup): no lane in use, two loads and out. The Source list's count costs nothing a frame (set at the page's
 * refresh). lrui_frame itself has nothing left to do.
 */
#include <stdint.h>
#include "liverec.h"

#define FN(addr) ((addr) | 1u)
typedef void (*draw_fn)(uint8_t *w, const uint8_t *dc);
typedef void (*clip_fn)(uint8_t *w, const uint8_t *dc, const void *clip);
typedef void (*vfn)(void);
#define fw_box_draw ((draw_fn)FN(0x080a373a))     /* the box's draw: its children, then its fill (full pass) */
#define fw_box_clip ((clip_fn)FN(0x080a3720))     /* ... clipped */
#define fw_fill     ((void (*)(const int32_t *, int, void *))FN(0x0808ea22))                /* rect, colour, layer */
#define fw_fill_clip ((void (*)(const int32_t *, const void *, int, void *))FN(0x0808ea56)) /* rect, clip, colour, layer */

uint8_t *j3_block_b2(void);                       /* padshape.c */

#define GUI         (*(uint8_t *const volatile *)0x24002e6cu)
#define GUI_VIEW    0x2b4u
#define REGISTRY    (*(uint8_t *const volatile *)0x2401f4fcu)   /* 0x1f4 entries of 28 bytes */
#define APP_PADS    (0x24020088u + 0x1840u)
#define VT_PADVIEW  0x080f1284u
#define PV_PAD      0xd814u     /* u16 row << 4 | col */
#define PV_BIG0     (0xa5e8u + 0x40u)    /* the eight knobs, 0x3d0 apart; their id (u16) at + 0x94 */
#define PV_BIG_N    0x3d0u
#define BK_ID       0x94u
#define PV_BOX0     0xd09cu     /* knob g's box b: + g * 0xdc + b * 0x38, b = 2 - slot (FUN_080a87b6 / FUN_080b7d78) */
#define PV_BOX_G    0xdcu
#define PV_BOX_K    0x38u
#define VT_BOX      0x080efdc8u
#define PAL_RED     6           /* stock's red */
#define R_SRC       0x53u
#define N_STOCK     17u         /* list 0x53's names in bank 1 (duck.c) */

struct lrui {
    uint8_t marked;                 /* first: some box holds a mark (seqpage.c reads it: no call while 0 and no lane) */
    uint8_t _r[3];
    const char *names[LR_ROW + 1];  /* list 0x53: the 17 names it held, then "LREC" */
    const char *take[3][2];         /* slot k's Take row: its state, "Clear" */
    uint32_t marks[2];              /* the pad view's boxes, bit knob * 3 + box: [0] armed, [1] recording */
    uint8_t *view;                  /* the view the marks were put on */
};
_Static_assert(sizeof(struct lrui) <= sizeof(((struct lr_state *)0)->ui), "lr_state.ui holds the screens' state");

static const char txt_lrec[] = "LREC";
static const char txt_clear[] = "Clear";
static const char state_txt[LR_UI_NOLANE + 1][8] = {"Empty", "Armed", "Rec", "1 loop", "2 loops", "No lane"};

static struct lrui *ui(void)
{
    uint8_t *j = j3_block_b2();
    return j ? (struct lrui *)((struct lr_state *)(j + J3_LREC))->ui : 0;
}

static struct lrui *ui_of(uint8_t *j3)
{
    return (struct lrui *)((struct lr_state *)(j3 + J3_LREC))->ui;
}

/* seqpage.c, before every build of the MOD page's rows (j3: the J3 block): list 0x53 with LREC (pad: 1 on a pad's
   page). Stock's list widget copies the count when it builds a row, so it is set before stock's refresh, not after.
   1 = LREC is listed */
/* list 0x53's names: the 17 it held, then "LREC" (its count left as it is). seqpage.c calls it once, on the first frame
   (the copy's cost on no page change), and lrui_src_list again if that found no registry yet. 1 = the names are ours */
int lrui_src_names(uint8_t *j3)
{
    struct lrui *u = ui_of(j3);
    uint8_t *r = REGISTRY;
    if (!r)
        return 0;
    uint32_t *e = (uint32_t *)(r + R_SRC * 28u);
    if (e[2] != (uint32_t)u->names) {
        if (e[3] != N_STOCK || !e[2])
            return 0;                             /* not the list this was made for: left as it is */
        for (unsigned i = 0; i < N_STOCK; i++)
            u->names[i] = ((const char *const *)e[2])[i];
        u->names[LR_ROW] = txt_lrec;
        e[2] = (uint32_t)u->names;
    }
    return 1;
}

int lrui_src_list(uint8_t *j3, int pad)
{
    if (!lrui_src_names(j3))
        return 0;
    ((uint32_t *)(REGISTRY + R_SRC * 28u))[3] = pad ? LR_ROW + 1u : N_STOCK;
    return 1;
}

/* seqpage.c: slot k's Take row names for state st (LR_UI_*) */
const char *const *lrui_take(uint8_t *j3, unsigned k, unsigned st)
{
    struct lrui *u = ui_of(j3);
    if (k > 2u)
        return 0;
    u->take[k][0] = state_txt[st <= LR_UI_NOLANE ? st : LR_UI_NOLANE];
    u->take[k][1] = txt_clear;
    return u->take[k];
}

/* ---- the pad view's boxes ---- */
static unsigned mark_of(const uint8_t *box)
{
    struct lrui *u = ui();
    uint32_t at = u && u->view ? (uint32_t)(box - u->view - PV_BOX0) : 0xffffffffu;
    unsigned g = at / PV_BOX_G, k = at % PV_BOX_G / PV_BOX_K;
    if (g >= 8u || at % PV_BOX_G % PV_BOX_K)
        return 0;
    unsigned b = g * 3u + k;
    return (u->marks[0] >> b & 1u) | (u->marks[1] >> b & 1u) << 1;
}

/* one red rectangle {x, y, w, h}, clipped when clip */
static void red(int32_t x, int32_t y, int32_t w, int32_t h, const void *clip, void *layer)
{
    int32_t e[4];
    e[0] = x, e[1] = y, e[2] = w, e[3] = h;
    if (clip)
        fw_fill_clip(e, clip, PAL_RED, layer);
    else
        fw_fill(e, PAL_RED, layer);
}

/* the mark over stock's box: red (recording), or its four edges red (armed); clip 0: the whole box */
static void mark_paint(const uint8_t *box, const uint8_t *dc, const void *clip, unsigned m)
{
    const int32_t *r = (const int32_t *)(box + 4);
    void *layer = *(void *const *)(dc + 4);
    if (m != 1) {
        red(r[0], r[1], r[2], r[3], clip, layer);
        return;
    }
    red(r[0], r[1], r[2], 1, clip, layer);
    red(r[0], r[1] + r[3] - 1, r[2], 1, clip, layer);
    red(r[0], r[1], 1, r[3], clip, layer);
    red(r[0] + r[2] - 1, r[1], 1, r[3], clip, layer);
}

static void box_draw(uint8_t *box, const uint8_t *dc)
{
    fw_box_draw(box, dc);
    unsigned m = dc[0] ? mark_of(box) : 0;
    if (m)
        mark_paint(box, dc, 0, m);
}

static void box_clip(uint8_t *box, const uint8_t *dc, const void *clip)
{
    fw_box_clip(box, dc, clip);
    unsigned m = dc[0] ? mark_of(box) : 0;
    if (m)
        mark_paint(box, dc, clip, m);
}

/* stock's box vtable (0x080efdc8: its fourteen entries and the two words after them), the two draws ours */
static const vfn box_vt[16] = {
    (vfn)0x080aeb45, (vfn)box_draw, (vfn)box_clip, (vfn)0x080aebab, (vfn)0x080a370d, (vfn)0x080a3315,
    (vfn)0x080a370f, (vfn)0x080a3711, (vfn)0x080a3715, (vfn)0x080a3317, (vfn)0x080aeb5f, (vfn)0x080a331b,
    (vfn)0x080aec05, (vfn)0x080a3321, 0, 0};

/* the marks the shown pad view wants now (m[0] armed, m[1] recording): its pad's LREC slots on its eight knobs */
static void marks_now(uint8_t *view, uint32_t *m)
{
    unsigned id = *(const uint16_t *)(view + PV_PAD), row = id >> 4, col = id & 0xfu;
    if (id > 0x33u || col > 3u)
        return;
    const uint8_t *store = (const uint8_t *)(APP_PADS + row * 0xf0u + col * 0x30u);
    const uint8_t *sl = *(const uint8_t *const *)(store + 0x10);   /* {i32 amount, u16 src, u16 dest, i16 slot, u16} */
    unsigned n = sl ? *(const uint16_t *)(store + 0x14) : 0u;
    for (unsigned i = 0; i < n; i++, sl += 12) {
        uint32_t src = *(const uint16_t *)(sl + 4), k = *(const uint16_t *)(sl + 8);
        if (!LR_IS_SRC(src) || k > 2u)
            continue;
        unsigned st = lr_ui_state(src, LR_OWN_PAD(row * 4u + col), *(const uint16_t *)(sl + 6), k);
        if (st != LR_UI_ARMED && st != LR_UI_REC)
            continue;
        for (unsigned g = 0; g < 8u; g++)
            if (*(const uint16_t *)(view + PV_BIG0 + g * PV_BIG_N + BK_ID) == *(const uint16_t *)(sl + 6))
                m[st == LR_UI_REC] |= 1u << (g * 3u + 2u - k);
    }
}

/* seqpage.c sqp_frame, once a GUI frame while a lane is in use or a box is marked (j3: the J3 block): the shown pad
   view's marks */
void lrui_marks(uint8_t *j3)
{
    struct lr_state *st = (struct lr_state *)(j3 + J3_LREC);
    struct lrui *u = (struct lrui *)st->ui;
    uint8_t *gui = GUI, *view = gui ? *(uint8_t *const *)(gui + GUI_VIEW) : 0;
    if (view && *(const uint32_t *)view != VT_PADVIEW)
        view = 0;
    uint32_t m[2] = {0, 0};
    if (view && st->used)
        marks_now(view, m);
    if (m[0] == u->marks[0] && m[1] == u->marks[1] && (!(m[0] | m[1]) || view == u->view))
        return;
    uint8_t *v = view ? view : u->view;
    if (v)
        for (unsigned b = 0; b < 24u; b++) {
            uint32_t *w = (uint32_t *)(v + PV_BOX0 + b / 3u * PV_BOX_G + b % 3u * PV_BOX_K);
            uint32_t want = ((m[0] | m[1]) >> b & 1u) ? (uint32_t)box_vt : VT_BOX;
            if (*w == VT_BOX || *w == (uint32_t)box_vt)
                *w = want;
        }
    u->marks[0] = m[0];
    u->marks[1] = m[1];
    u->marked = (m[0] | m[1]) != 0;
    u->view = v;
    if (view)
        gui[0x2b8] = gui[0x2b9] = 1;              /* redraw, as seqpage.c's build */
}

void lrui_frame(void)
{
}                                                 /* the work runs from sqp_frame (lrui_marks), which has the J3 block */

void lrui_padview_draw(uint8_t *view, const uint8_t *dc)
{
    (void)view, (void)dc;                         /* the marks draw with their boxes (box_vt) */
}
