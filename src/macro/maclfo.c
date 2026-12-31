/*
 * The LFO of a macro on the screen (2.13, macro.h): the "..." of a Source row that says LFO on its MOD page, and the
 * page behind it. Original 1010music Blackbox, firmware 3.1.9. Flash bank 2, GUI task: stock at fixed addresses and
 * bank 2 only.
 *
 * THE "..." stands at the right end of the row, over it: the list widget gets a copy of its vtable (rows_vtable) while
 * a row says LFO, with our box after its own draw, and a finger on the box ours. It asks the row where it is each time,
 * so it scrolls with it, cut where the list ends as the row is. Let go on the box, it opens the page; slid off it,
 * nothing. The rest of the row, and the encoders, are the row's as ever.
 *
 * THE PAGE is stock's page of eight knobs, as a pad's LFO+ page is, of our own and a child of the MOD view while it is
 * up, in the list's place:
 *
 *   Wave  Trig
 *   Rate  Offset
 *
 * Its knobs are four settings that are in the registry only (macro.h P_MACP_*), copies of the pads' LFO 2 (lfo.c): the
 * same names, ranges and needles. A knob turned tells the view, and that is where it stops: the macro's number is
 * written (mac_lfo_set), no pad's setting. A macro has ONE LFO: its three slots open the same page, whatever their
 * Amounts.
 *
 * Its memory, 12,848 bytes, is taken for good at the first opening since power-on, never before, and only if 64 KB are
 * left after it: stock's allocator hangs when it is out of room. Without it the "..." is grey and opens nothing.
 */
#include "macro/maclist.h"

#pragma GCC optimize("Os", "no-tree-loop-distribute-patterns")

struct rect {                      /* stock's: heights count upward */
    int32_t left, bottom, width, height;
};
struct point {
    int32_t x, y;
};
struct canvas {                    /* what a widget is asked to draw: the still layer, the lines' layer */
    uint8_t still, lines;
    uint16_t _r;
    const void *surface;
};
struct setting {                   /* a setting in stock's registry */
    uint16_t id, kind;
    const char *label;
    uint32_t range[4];             /* its default, its values, their names or text: taken over as they are */
    const char *saved_as;
};
_Static_assert(sizeof(struct setting) == 28, "the registry's entries");
struct lfo_page {
    uint8_t knobs[0x3224];         /* stock's page of eight knobs */
    int32_t shown;                 /* the macro's number the knobs were set to */
    uint32_t _r[2];
};
_Static_assert(sizeof(struct lfo_page) == 0x3230, "12,848 bytes, as said above");

/* ---- stock */
#define STOCK(address) ((address) | 1u)
typedef void (*entry)(void);
#define stock_knobs_new    ((void (*)(uint8_t *page))STOCK(0x080a8428))
#define stock_knobs_place  ((void (*)(uint8_t *page, const struct rect *))STOCK(0x080a8678))
#define stock_knobs_fill   ((void (*)(uint8_t *page, const void *list))STOCK(0x080a87b6))
#define stock_knobs_turn   ((void (*)(uint8_t *page, unsigned encoder, int32_t by))STOCK(0x080a86a0))
#define stock_list_add     ((void (*)(void *list, int setting, int value))STOCK(0x080a5038))
#define stock_child_add    ((void (*)(uint8_t *view, uint8_t *widget))STOCK(0x080aec44))
#define stock_child_remove ((void (*)(uint8_t *view, uint8_t *widget))STOCK(0x080aec62))
#define stock_rows_draw    ((void (*)(uint8_t *list, const struct canvas *))STOCK(0x080b95f4))
#define stock_rows_at      ((int (*)(uint8_t *list, const struct point *, uint8_t **widget))STOCK(0x080b964e))
/* a box, as far as it is inside another one */
#define stock_fill_inside \
    ((void (*)(const struct rect *, const struct rect *inside, int colour, const void *surface))STOCK(0x0808ea56))
#define stock_permanent    ((uint32_t (*)(uint32_t bytes, int))STOCK(0x0804436c))
#define stock_critical_in  ((void (*)(void))STOCK(0x08087fd8))
#define stock_critical_out ((void (*)(void))STOCK(0x08088024))

/* free memory is what is left between the permanent blocks, which grow up, and the heap, which grows down */
#define PERMANENT_END  (*(const volatile uint32_t *)0x2400008cu)
#define HEAP_LOW       (*(const volatile uint32_t *)0x24000088u)
#define ROOM_LEFT      0x10000u    /* what every take leaves (saveload.c) */
#define ROOM_ALIGN     16u
#define REGISTRY       (*(struct setting *const volatile *)0x2401f4fcu)
#define FIRST_LFO2     0x1a9u      /* lfo.c: a pad's LFO 2, Wave, Rate, Trig, Offset */

#define GUI            (*(uint8_t *const volatile *)0x24002e6cu)
#define GUI_DRAW_STILL 0x2b8u      /* 1: the layer that holds still is to be drawn whole, */
#define GUI_DRAW_LINES 0x2b9u      /* .. the lines' */
#define LIST_ROWS      0xe8u       /* the list widget's rows, */
#define LIST_ROW_BYTES 0x328u
#define WIDGET_RECT    4u          /* .. a widget's rect */

/* the messages to the view, in halfwords: which, the setting, its value */
#define MESSAGE_TURNED  0x6eu      /* a knob turned */
#define MESSAGE_CHOSEN  0x14eu     /* another knob chosen */
#define MESSAGE_SETTING 6
#define MESSAGE_VALUE   8

/* the "...", from its row's left and bottom */
#define FINGER_LEFT 268            /* a finger from here on is on it */
#define BOX_LEFT    274
#define BOX_WIDTH   44
#define BOX_MARGIN  2
#define DOT_LEFT    11             /* .. its three squares, from the box's left */
#define DOT_SIZE    3
#define DOT_STEP    9
#define DOT_COUNT   3
#define COLOUR_GREY  1
#define COLOUR_INK   3
#define COLOUR_BLACK 14
#define COLOUR_FAINT 17            /* stock's own for a row that is off */

/* struct mac's dots */
#define DOTS_ROWS      0xffffu     /* bit r: row r says LFO */
#define DOTS_HELD      0xff0000u   /* the finger that came down on one, + 1 */
#define DOTS_FINGER(f) ((((uint32_t)(f) & 0x7fu) + 1u) << 16)
#define DOTS_SLID      0x1000000u  /* .. it has slid off */
#define DOTS_FAINT     0x2000000u  /* no memory for the page */

static const uint16_t knob_setting[MAC_L_N] = {P_MACP_WAVE, P_MACP_RATE, P_MACP_TRIG, P_MACP_OFFSET};

uint8_t *j3_block_b2(void);        /* padshape.c */

/* the macros' state; 0 while the mod's memory is not there */
static struct mac *macros(void)
{
    uint8_t *block = j3_block_b2();
    return block ? MAC(block) : 0;
}

/* there is enough free memory for the page, and what a take has to leave */
static int room(void)
{
    const uint32_t low = PERMANENT_END, high = HEAP_LOW;
    return high > low && high - low >= sizeof(struct lfo_page) + ROOM_ALIGN + ROOM_LEFT;
}

/* ---- the "..." of a row */
static const struct rect *rect_of(const uint8_t *widget)
{
    return (const struct rect *)(widget + WIDGET_RECT);
}

/* where a row of the list is; 0: it is not in sight */
static const struct rect *row_rect(const uint8_t *list, unsigned row)
{
    const uint8_t *widget = list + LIST_ROWS + row * LIST_ROW_BYTES;
    return widget[W_SHUT] ? 0 : rect_of(widget);
}

/* the "..." of one row, cut where the list ends: a row half scrolled out leaves nothing of it on the header */
static void box_draw(const struct rect *row, const struct rect *list, int ink, const void *surface)
{
    const int32_t height = row->height - 2 * BOX_MARGIN;
    const struct rect box = {row->left + BOX_LEFT, row->bottom + BOX_MARGIN, BOX_WIDTH, height};
    const struct rect face = {box.left + 1, box.bottom + 1, box.width - 2, box.height - 2};
    stock_fill_inside(&box, list, COLOUR_BLACK, surface);
    stock_fill_inside(&face, list, COLOUR_GREY, surface);
    struct rect dot = {box.left + DOT_LEFT, box.bottom + (height - DOT_SIZE + 1) / 2, DOT_SIZE, DOT_SIZE};
    for (int i = 0; i < DOT_COUNT; i++) {
        stock_fill_inside(&dot, list, ink, surface);
        dot.left += DOT_STEP;
    }
}

/* the list drawn: stock's rows, then the "..." of those that say LFO */
static void rows_draw(uint8_t *list, const struct canvas *canvas)
{
    const struct mac *mac = macros();
    stock_rows_draw(list, canvas);
    if (!mac || !canvas->lines)
        return;
    const uint32_t dots = mac->dots;
    const int ink = dots & DOTS_FAINT ? COLOUR_FAINT : COLOUR_INK;
    for (uint32_t rows = dots & DOTS_ROWS; rows; rows &= rows - 1u) {
        const struct rect *row = row_rect(list, (unsigned)__builtin_ctz(rows));
        if (row)
            box_draw(row, rect_of(list), ink, canvas->surface);
    }
}

/* a finger is on the right end of this row: on its "...", or right beside it */
static int on_end(const struct rect *row, const struct point *finger)
{
    const int32_t across = finger->x - row->left, up = finger->y - row->bottom;
    return across >= FINGER_LEFT && across < row->width && up >= 0 && up < row->height;
}

/* a finger is on a "...". Above the list it is on the header, whatever row is scrolled under it */
static int on_dots(const uint8_t *list, uint32_t dots, const struct point *finger)
{
    const struct rect *all = rect_of(list);
    if (finger->y >= all->bottom + all->height)
        return 0;
    for (uint32_t rows = dots & DOTS_ROWS; rows; rows &= rows - 1u) {
        const struct rect *row = row_rect(list, (unsigned)__builtin_ctz(rows));
        if (row && on_end(row, finger))
            return 1;
    }
    return 0;
}

/* the widget under a finger: the list itself on a "...", so that the finger comes to us; else its row, as stock has
   it */
static int rows_at(uint8_t *list, const struct point *finger, uint8_t **widget)
{
    const struct mac *mac = macros();
    if (mac && !list[W_SHUT] && on_dots(list, mac->dots, finger)) {
        *widget = list;
        return 1;
    }
    return stock_rows_at(list, finger, widget);
}

/* a finger came down on a "...": the first one has it, another is nobody's */
static void rows_finger_down(uint8_t *list, const struct point *at, int finger)
{
    struct mac *mac = macros();
    (void)list;
    (void)at;
    if (mac && !(mac->dots & DOTS_HELD))
        mac->dots |= DOTS_FINGER(finger);
}

/* .. it moved: off the "...", or back on it */
static void rows_finger_moved(uint8_t *list, const struct point *at, int finger)
{
    struct mac *mac = macros();
    if (!mac || (mac->dots & DOTS_HELD) != DOTS_FINGER(finger))
        return;
    if (on_dots(list, mac->dots, at))
        mac->dots &= ~DOTS_SLID;
    else
        mac->dots |= DOTS_SLID;
}

/* .. it is let go: on the "...", the page is asked for (without memory for it mac_page_open does nothing) */
static void rows_finger_up(uint8_t *list, const struct point *at, int finger)
{
    struct mac *mac = macros();
    (void)list;
    (void)at;
    if (!mac || (mac->dots & DOTS_HELD) != DOTS_FINGER(finger))
        return;
    if (!(mac->dots & DOTS_SLID))
        mac->list.ask = ASK_LFO;
    mac->dots &= DOTS_ROWS | DOTS_FAINT;
}

/* the list widget's vtable: stock's, the draw and the finger ours */
enum { LIST_FRAME, LIST_DRAW, LIST_DRAW_ROWS, LIST_PASS_DOWN, LIST_FINGER_DOWN, LIST_FINGER_MOVED, LIST_FINGER_UP,
       LIST_ANSWER, LIST_PLACE, LIST_NUMBER, LIST_AT, LIST_SHUT, LIST_FROM_ROW, LIST_MESSAGE, LIST_ENTRIES };
static const entry rows_vtable[LIST_ENTRIES] = {
    [LIST_FRAME] = (entry)STOCK(0x080b9fa8),
    [LIST_DRAW] = (entry)rows_draw,
    [LIST_DRAW_ROWS] = (entry)STOCK(0x080aeb1c),
    [LIST_PASS_DOWN] = (entry)STOCK(0x080aebaa),
    [LIST_FINGER_DOWN] = (entry)rows_finger_down,
    [LIST_FINGER_MOVED] = (entry)rows_finger_moved,
    [LIST_FINGER_UP] = (entry)rows_finger_up,
    [LIST_ANSWER] = (entry)STOCK(0x080a3710),
    [LIST_PLACE] = (entry)STOCK(0x080b9b80),
    [LIST_NUMBER] = (entry)STOCK(0x080a3316),
    [LIST_AT] = (entry)rows_at,
    [LIST_SHUT] = (entry)STOCK(0x080a331a),
    [LIST_FROM_ROW] = (entry)STOCK(0x080b9c08),
    [LIST_MESSAGE] = (entry)STOCK(0x080a3320),
};

/* the rows of a macro's MOD page as they are now, a bit for each that says LFO: seqpage.c, whenever it looks at them.
   Rows that changed are drawn anew by it; the squares turning grey, or white again, is ours to have drawn */
void ml_rows(uint8_t *block, uint8_t *view, unsigned rows)
{
    struct mac *mac = MAC(block);
    if (mac->list.head != HEAD_MOD)
        return;
    const uint32_t faint = rows && !mac->page && !room() ? DOTS_FAINT : 0u;
    if ((mac->dots & DOTS_ROWS) != rows)
        mac->dots = rows | faint;
    else if ((mac->dots & DOTS_FAINT) != faint) {
        mac->dots ^= DOTS_FAINT;
        GUI[GUI_DRAW_LINES] = 1;
    }
    *(uint32_t *)(view + M_LIST) = rows ? (uint32_t)rows_vtable : LIST_VT;
}

/* ---- the page */
static struct lfo_page *page_of(const uint8_t *block)
{
    return (struct lfo_page *)MAC(block)->page;
}

/* the four settings in the registry: a pad's LFO 2's under their own numbers, their labels without its "2" */
static void settings_register(void)
{
    static const char label[MAC_L_N][8] = {"Wave:", "Rate:", "Trig:", "Offset:"};
    static const char saved_as[MAC_L_N][10] = {"macwave", "macrate", "mactrig", "macoffset"};
    struct setting *registry = REGISTRY;
    for (unsigned i = 0; i < MAC_L_N; i++) {
        const struct setting *from = &registry[FIRST_LFO2 + i];
        struct setting *to = &registry[knob_setting[i]];
        to->id = knob_setting[i];
        to->kind = from->kind;
        to->label = label[i];
        for (unsigned n = 0; n < sizeof to->range / sizeof *to->range; n++)
            to->range[n] = from->range[n];
        to->saved_as = saved_as[i];
    }
}

/* the page's memory, zeroed (it is noise at power-on); 0: there is not enough. The disk task takes memory too, and
   stock's allocator has no lock: the look at what is free and the take are one */
static struct lfo_page *page_memory(void)
{
    uint32_t at = 0;
    stock_critical_in();
    if (room())
        at = stock_permanent(sizeof(struct lfo_page), 1);
    stock_critical_out();
    if (at)
        for (uint32_t word = at; word < at + sizeof(struct lfo_page); word += 4u)
            *(uint32_t *)word = 0;
    return (struct lfo_page *)at;
}

/* the page, made at its first opening; 0: no memory for it */
static struct lfo_page *page_made(uint8_t *block)
{
    static const struct rect under_header = {0, 41, 320, 139};
    if (MAC(block)->page)
        return page_of(block);
    struct lfo_page *page = page_memory();
    if (!page)
        return 0;
    stock_knobs_new(page->knobs);
    stock_knobs_place(page->knobs, &under_header);
    settings_register();
    MAC(block)->page = (uint32_t)page;
    return page;
}

int mac_page_open(uint8_t *block, uint8_t *view)
{
    struct lfo_page *page = page_made(block);
    uint8_t *gui = GUI;
    if (!page)
        return 0;
    view[M_LIST + W_SHUT] = 1;
    stock_child_add(view, page->knobs);
    gui[GUI_DRAW_STILL] = 1;
    gui[GUI_DRAW_LINES] = 1;
    return 1;
}

/* Out of the view, not only shut: no other page has it to go by, and a finger still on a knob of it tells nobody */
void mac_page_shut(uint8_t *block, uint8_t *view)
{
    stock_child_remove(view, page_of(block)->knobs);
    view[M_LIST + W_SHUT] = 0;
}

void mac_page_show(uint8_t *block, unsigned macro)
{
    struct lfo_page *page = page_of(block);
    const int32_t number = mac_lfo_get(macro);
    struct {                       /* stock's list, as far as stock_knobs_fill reads it */
        uint32_t count, line[MAC_L_N][3];
    } list;
    list.count = 0;
    for (unsigned i = 0; i < MAC_L_N; i++)
        stock_list_add(&list, knob_setting[i], mac_lfo_part(number, i));
    stock_knobs_fill(page->knobs, &list);
    page->shown = number;
}

void mac_page_frame(uint8_t *block, unsigned macro)
{
    if (page_of(block)->shown != mac_lfo_get(macro))
        mac_page_show(block, macro);
}

void mac_page_turn(uint8_t *block, unsigned encoder, int32_t by)
{
    stock_knobs_turn(page_of(block)->knobs, encoder, by);
}

/* A knob turned is the macro's number written: what mac_lfo_set cannot keep, mac_page_frame puts back on the knob. A
   knob chosen stops here too: the MOD page's own Learn would go by it */
int mac_page_message(uint8_t *block, unsigned macro, const uint16_t *message)
{
    if (message[0] == MESSAGE_CHOSEN)
        return 1;
    if (message[0] != MESSAGE_TURNED)
        return 0;
    for (unsigned i = 0; i < MAC_L_N; i++)
        if (message[MESSAGE_SETTING] == knob_setting[i]) {
            const int32_t value = *(const int32_t *)(message + MESSAGE_VALUE);
            const int32_t number = mac_lfo_with(mac_lfo_get(macro), i, value);
            mac_lfo_set(macro, number);
            page_of(block)->shown = number;
        }
    return 1;
}
