/*
 * COLOR on the Pads page and on the Sequence Grid (CYBER2.11): a menu of 21 swatches over the page, Auto and the 20 colours
 * of the Conf page's "Color:" row, for the selected pad or sequence. GUI task, flash bank 2: stock at fixed addresses, no
 * memset / memcpy. The box, its two buttons, what closes it: saveload_ui.c, whose questions it is one of.
 *
 * A finger chooses the swatch it goes down on, and those it slides over; any of the page's four knobs moves the choice. The
 * title is the pad's name on the colour chosen, with the colour's own name. YES sets it, CANCEL, a touch beside the box or
 * another screen changes nothing.
 *
 * YES posts what the row's knob posts: the app's message 0x6e {pad or sequence, 0x181, colour}. So the rest is that row's:
 * the pad's store (a sequence's: layer 0, seqlayer_thunk.S), "project changed", saved with the project, the .clip and the
 * .seq. Nothing is sent when the colour is the one it has. The page is up here, where the row is on another screen, so its
 * cell is marked for drawing too.
 *
 * THE KNOBS. The page's message handler adds a turn to the knob's stepper (FUN_080b0b74: a 64-bit count, a step of 400) and
 * acts when the position has changed. While the menu is up the four steps are HOLD, so no turn changes a position and the
 * page does nothing; once a frame the counts are read, given to the menu's stepper and put back to their middle.
 */
#include <stdint.h>
#include "padcolour/colmenu.h"
#include "padcolour/padcolour.h"
#include "padcolour/padcolour_table.inc"

#define FN(a) ((a) | 1u)
#define P_COLOR 0x181u
#define MSG_PARAM 0x6eu
#define TAG 0x080cfba4u
#define VT_PADS 0x080f0e50u
#define CELLS 0x34u                /* a page's cells: rows of 0x820 (Pads), 0x680 (the grid), 0x1a0 each */
#define CELL_FULL 0x17cu
#define OV_BASE 0x1b08u            /* the grid's step dots over them, rows of 0x610, 0x184 each */
#define W_DIRTY 0x31u
#define HOLD (1 << 26)
#define LIST_STEP 200              /* a turn of the sample browser's knob by one name */
#define COLOURS (PADCOL_COUNT + 1)
_Static_assert(CM_ROWS * CM_COLS == COLOURS, "a swatch for each colour of the list");

#define fw_post ((int (*)(uint8_t *, const void *))FN(0x080aed14))
#define fw_fill ((void (*)(const int32_t *, int, void *))FN(0x0808ea22))
#define fw_text8 ((void (*)(const char *, const int32_t *, int, void *))FN(0x0808f23c))
#define fw_text16 ((void (*)(const char *, const int32_t *, int, void *))FN(0x0808ee54))
#define fw_step_set ((void (*)(uint32_t *, int))FN(0x080b074c))
#define fw_step_turn ((void (*)(uint32_t *, int))FN(0x080b0b74))

void *store_for(unsigned id);      /* rename.c */

enum { ST_COUNT, ST_STEP = 2, ST_POS, ST_N, ST_WRAP };  /* a stepper's words: the count is two */

static uint32_t *knob_of(uint8_t *view, unsigned k)
{
    static const uint16_t at[2][4] = {{0x20c0, 0x20d8, 0x20f0, 0x2b60}, {0x1a98, 0x1ab0, 0x1ac8, 0x1ae0}};
    return (uint32_t *)(view + at[*(const uint32_t *)view != VT_PADS][k]);
}

void cm_open(struct colmenu *c, uint8_t *view, unsigned id)
{
    c->view = view;
    c->id = (uint16_t)id;
    c->was = c->at = (uint8_t)padcol_of(store_for(id));
    c->held = c->moved = c->out = 0;
    c->knob[ST_STEP] = LIST_STEP;
    c->knob[ST_N] = COLOURS;
    c->knob[ST_WRAP] = 0;
    fw_step_set(c->knob, c->at);
}

void cm_hold(struct colmenu *c)
{
    for (unsigned k = 0; k < 4; k++) {
        uint32_t *s = knob_of(c->view, k);
        c->step[k] = (int32_t)s[ST_STEP];
        s[ST_STEP] = HOLD;
        fw_step_set(s, (int)s[ST_POS]);
    }
    c->held = 1;
}

void cm_close(struct colmenu *c)
{
    for (unsigned k = 0; c->held && k < 4; k++) {
        uint32_t *s = knob_of(c->view, k);
        s[ST_STEP] = (uint32_t)c->step[k];
        fw_step_set(s, (int)s[ST_POS]);
    }
    c->held = 0;
}

int cm_frame(struct colmenu *c)
{
    unsigned was = c->at, now = padcol_of(store_for(c->id));
    if (now != c->was) {           /* set meanwhile: a .clip that waited for its bar */
        c->was = (uint8_t)now;
        if (!c->moved)
            fw_step_set(c->knob, (int)now);
    }
    for (unsigned k = 0; k < 4; k++) {
        uint32_t *s = knob_of(c->view, k);
        int32_t turn = (int32_t)(s[ST_COUNT] - (s[ST_POS] * (uint32_t)HOLD + HOLD / 2u));   /* (a frame's: a few hundred) */
        if (!turn)
            continue;
        fw_step_set(s, (int)s[ST_POS]);
        fw_step_turn(c->knob, turn);
        c->moved = 1;
    }
    c->at = (uint8_t)c->knob[ST_POS];
    return c->at != was;
}

/* swatch i's place in the box */
static void place(int32_t r[4], const int32_t *box, unsigned i)
{
    r[0] = box[0] + 3 + (int32_t)(i % CM_COLS) * CM_PITCH_X;
    r[1] = box[1] + box[3] - 2 - CM_TITLE - (int32_t)(i / CM_COLS + 1u) * CM_PITCH_Y;
    r[2] = CM_PITCH_X - 2;
    r[3] = CM_PITCH_Y - 2;
}

int cm_touch(struct colmenu *c, const int32_t *box, const int32_t *pt, int down)
{
    if (down)
        c->out = pt[0] < box[0] || pt[0] >= box[0] + box[2] || pt[1] < box[1] || pt[1] >= box[1] + box[3];
    if (c->out)
        return 0;
    for (unsigned i = 0; i < COLOURS; i++) {
        int32_t r[4];
        place(r, box, i);
        if (pt[0] < r[0] || pt[0] >= r[0] + CM_PITCH_X || pt[1] < r[1] || pt[1] >= r[1] + CM_PITCH_Y)
            continue;
        c->moved = 1;
        if (c->at == i)
            return 0;
        fw_step_set(c->knob, (int)i);
        c->at = (uint8_t)i;
        return 1;
    }
    return 0;
}

/* the box where nothing else fills it: under all of it, one fill more would write 47,000 pixels twice, in every frame while
   a pad of the page plays (its line is in the same layer) */
static void ground(const int32_t *box, int32_t title, void *canvas)
{
    const int32_t low = title - CM_ROWS * CM_PITCH_Y, right = CM_COLS * CM_PITCH_X + 1;
    const int32_t bar[4][4] = {{box[0], title + CM_TITLE, box[2], box[1] + box[3] - title - CM_TITLE},      /* over the title */
                               {box[0], box[1], box[2], low - box[1]},                                      /* the buttons' */
                               {box[0], low, 3, title + CM_TITLE - low},                                    /* the two sides */
                               {box[0] + right, low, box[2] - right, title + CM_TITLE - low}};
    for (unsigned i = 0; i < 4; i++)
        fw_fill(bar[i], 2, canvas);
    for (int32_t i = 1; i <= CM_ROWS; i++) {
        const int32_t r[4] = {box[0], title - i * CM_PITCH_Y + CM_PITCH_Y - 2, box[2], 2};
        fw_fill(r, 2, canvas);
    }
    for (int32_t i = 1; i < CM_COLS; i++) {
        const int32_t r[4] = {box[0] + 1 + i * CM_PITCH_X, low, 2, title - low};
        fw_fill(r, 2, canvas);
    }
}

static int32_t len(const char *s)
{
    int32_t n = 0;
    while (s[n])
        n++;
    return n;
}

static int fill_of(unsigned colour)
{
    return colour ? padcol_index(colour, 0) : 1;       /* Auto: stock's cell */
}

void cm_draw(const struct colmenu *c, const int32_t *box, const char *name, void *canvas)
{
    const char *colour = padcol_names[c->at];
    const int32_t y = box[1] + box[3] - 2 - CM_TITLE, cn = len(colour) * 12;
    const int32_t title[4] = {box[0] + 2, y, box[2] - 4, CM_TITLE};
    int32_t at[4] = {box[0] + 8, y + (CM_TITLE - 16) / 2, box[2] - 16 - cn - 12, 16};
    char cut[27];
    int32_t n = len(name), room = at[2] / 12;
    for (int32_t i = 0; i < room && i <= n; i++)
        cut[i] = n > room && i >= room - 2 ? '.' : name[i];
    cut[n < room ? n : room] = 0;
    ground(box, y, canvas);
    fw_fill(title, fill_of(c->at), canvas);
    fw_text16(cut, at, padcol_label(c->at, 0), canvas);
    at[0] = box[0] + box[2] - 8 - cn;
    at[2] = cn;
    fw_text16(colour, at, padcol_label(c->at, 0), canvas);
    for (unsigned i = 0; i < COLOURS; i++) {
        int32_t r[4];
        place(r, box, i);
        if (i == c->at) {
            const int32_t edge[4] = {r[0] - 2, r[1] - 2, r[2] + 4, r[3] + 4};
            const int32_t in[4] = {r[0] + 1, r[1] + 1, r[2] - 2, r[3] - 2};
            fw_fill(edge, 15, canvas);
            fw_fill(r, 2, canvas);
            fw_fill(in, fill_of(i), canvas);
        } else
            fw_fill(r, fill_of(i), canvas);
        if (!i) {
            const int32_t t[4] = {r[0] + (r[2] - 24) / 2, r[1] + (r[3] - 8) / 2, 24, 8};
            fw_text8(padcol_names[0], t, 15, canvas);
        }
    }
}

void cm_apply(const struct colmenu *c)
{
    if (c->at == c->was)
        return;
    const struct {
        uint16_t type, r0;
        uint32_t tag;
        uint16_t cell, r1;
        uint32_t id, value, extra;
    } m = {MSG_PARAM, 0, TAG, c->id, 0, P_COLOR, c->at, 0};
    fw_post(c->view, &m);
    unsigned row = c->id >> 4 & 15u, col = c->id & 15u;
    if (c->id & 0x100u) {
        c->view[CELLS + row * 0x680u + col * 0x1a0u + CELL_FULL] = 1;
        c->view[OV_BASE + row * 0x610u + col * 0x184u + W_DIRTY] = 1;
    } else
        c->view[CELLS + row * 0x820u + col * 0x1a0u + CELL_FULL] = 1;
}
