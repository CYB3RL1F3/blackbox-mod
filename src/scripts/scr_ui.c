/*
 * SCRIPT's screens (2.13, scr_ui.h): the Script row of a MOD page, the way to the scripts' browser and back, the error
 * box. Original 1010music Blackbox, firmware 3.1.9. Flash bank 2, GUI task: stock at fixed addresses and bank 2 only.
 *
 * THE SCRIPT ROW stands under a Source that says SCRIPT. It is a list of one name: a turn of the encoder can not change
 * it, it opens the browser (scru_turned), whose files the same encoder then goes through. Its widget gets a copy of its
 * vtable (row_vtable): after its own draw the warning sign, while its script is in error, and a finger let go on it
 * opens the browser after choosing the row, which is all that a row does otherwise.
 * The widget keeps the copy when another row takes its place: it asks each time whether it shows a Script row.
 *
 * TO THE BROWSER AND BACK. The page is left for stock's file browser with everything it needs to come back as it was
 * (struct script_choice). Its files are loaded by the disk task while the browser is still up; only then, READY or in
 * error, does the page come back with the script on its slot. Whatever leaves the browser earlier has chosen nothing.
 * The way back is stock's own for the screen; the refresh that ends it finds script_rows.home and puts the page right
 * before a row of it is made (seqpage.c), so no frame shows another one.
 *
 * AN ERROR is told once, over any page but one that asks something itself; scr_load.c keeps which were told.
 */
#include "scripts/scr_ui.h"
#include "midi/pgm.h"                   /* EQ_LOOK */
#include "files/saveload.h"

/* ---- stock */
#define STOCK(address) ((address) | 1u)
typedef void (*entry)(void);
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
struct cell_ref {                  /* a cell, as stock names it */
    uint32_t tag;
    uint16_t cell, _r;
};
#define CELL_TAG 0x080eaf38u
struct encoder_place {             /* counts of the encoder, from the first name's lower end; it stops at both ends */
    int64_t at;
    int32_t name_counts;           /* .. as many are one name; it is in the middle of one when the row is made */
};

#define stock_row_draw \
    ((void (*)(uint8_t *row, const struct canvas *, const struct rect *inside))STOCK(0x080b9710))
#define stock_row_let_go   ((void (*)(uint8_t *row, const struct point *, int finger))STOCK(0x080b96d0))
#define stock_under_finger ((int (*)(uint8_t *widget, const struct point *))STOCK(0x080aebaa))
/* a box, as far as it is inside another one */
#define stock_fill_inside \
    ((void (*)(const struct rect *, const struct rect *inside, int colour, const void *surface))STOCK(0x0808ea56))
#define stock_mod_cell     ((void (*)(uint8_t *view, const struct cell_ref *))STOCK(0x080b76a4))
#define stock_list_scroll  ((void (*)(uint8_t *pane, int32_t to))STOCK(0x080c578a))
#define stock_set_screen   ((void (*)(uint8_t *app, int screen, int setting, int))STOCK(0x0809eaec))

#define APP            ((uint8_t *)0x24020088u)
#define APP_MOD_ASKED  8u          /* what the MOD page was last opened with, stock's own two */
#define APP_MOD_ASKED2 0xcu
#define APP_SCREEN     0x8ca4u
#define APP_BEFORE     0x8ca5u     /* the screen before it: a MOD page's BACK */
#define GUI            (*(uint8_t *const volatile *)0x24002e6cu)
#define WIDGET_RECT    4u

/* the MOD page's view, from the GUI object, and what is in it */
#define MOD_VIEW       0x83f58u
#define MOD_CELL       0x9e4cu
#define MOD_TARGET     0x9e50u
#define MOD_LIST       0x5b0u      /* the list widget: */
#define LIST_CHOSEN    0x986cu     /* .. the row chosen, twice */
#define LIST_ENCODER   0x9884u
#define LIST_PANE      0x34u       /* .. what scrolls its rows, */
#define LIST_SCROLLED  0xc0u       /* .. how far */
#define ROW_NAMES      0x190u      /* a row: the names its value is one of, */
#define ROW_ENCODER    0x2a8u      /* .. where the encoder is on them (struct encoder_place) */

#define COLOUR_YELLOW  20
#define COLOUR_BLACK   14

uint8_t *j3_block_b2(void);        /* padshape.c */

/* A view's 16 and 32 bits */
static uint16_t *half_at(uint8_t *view, uint32_t offset)
{
    return (uint16_t *)(void *)(view + offset);
}

static volatile int32_t *word_at(uint8_t *view, uint32_t offset)
{
    return (volatile int32_t *)(void *)(view + offset);
}

/* ---- the Script row */
/* The slot whose Script row this widget shows, -1: it shows another row */
static int slot_of(const uint8_t *row, const struct script_rows *rows)
{
    const uint32_t names = *(const uint32_t *)(const void *)(row + ROW_NAMES);
    for (unsigned slot = 0; slot < MOD_SLOTS; slot++)
        if (names == (uint32_t)&rows->name[slot])
            return (int)slot;
    return -1;
}

/* The warning sign: a triangle 17 x 15, with an exclamation mark in it */
static void sign_draw(const struct rect *row, const struct rect *inside, const void *surface)
{
    enum { MIDDLE = 305, UP = 5, HEIGHT = 15, HALF = 8 };
    enum { MARK = 3, MARK_UP = 5, MARK_HEIGHT = 6, DOT_UP = 2, DOT_HEIGHT = 2 };
    const int32_t middle = row->left + MIDDLE, foot = row->bottom + UP;
    struct rect step = {middle, foot + HEIGHT - 1, 1, 1};
    stock_fill_inside(&step, inside, COLOUR_YELLOW, surface);
    step.height = 2;
    for (int half = 2; half <= HALF; half++) {         /* two lines of each width */
        step.left = middle - half;
        step.width = 2 * half + 1;
        step.bottom -= step.height;
        stock_fill_inside(&step, inside, COLOUR_YELLOW, surface);
    }
    const struct rect mark = {middle - MARK / 2, foot + MARK_UP, MARK, MARK_HEIGHT};
    const struct rect dot = {mark.left, foot + DOT_UP, MARK, DOT_HEIGHT};
    stock_fill_inside(&mark, inside, COLOUR_BLACK, surface);
    stock_fill_inside(&dot, inside, COLOUR_BLACK, surface);
}

/* The row drawn, as far as it is inside the list: stock's, then the sign */
static void row_draw(uint8_t *row, const struct canvas *canvas, const struct rect *inside)
{
    stock_row_draw(row, canvas, inside);
    const struct script_rows *rows = script_rows(j3_block_b2());
    const int slot = canvas->lines ? slot_of(row, rows) : -1;
    if (slot >= 0 && rows->state[slot] == SCR_ERROR)
        sign_draw((const struct rect *)(const void *)(row + WIDGET_RECT), inside, canvas->surface);
}

/* The browser for this row: everything that is needed to come back is put aside first */
static void open_browser(uint8_t *block, unsigned slot)
{
    uint8_t *view = GUI + MOD_VIEW, *list = view + MOD_LIST, *state = sl_state(1);
    if (!state || sl_big())
        return;                                        /* no memory for it; or another project comes */
    struct script_choice *choice = (struct script_choice *)(void *)(state + SL_SCRIPT);
    choice->cell = *half_at(view, MOD_CELL);
    choice->target = *half_at(view, MOD_TARGET);
    choice->slot = (uint8_t)slot;
    choice->row = (uint8_t)*word_at(list, LIST_CHOSEN);
    choice->scrolled = *word_at(list, LIST_SCROLLED);
    choice->screen = APP[APP_SCREEN];
    choice->before = APP[APP_BEFORE];
    choice->number = -1;
    script_rows(block)->home = 0;
    slu_script_browser();
}

/* A finger let go: stock's row is chosen, and a Script row it is still on opens the browser */
static void row_let_go(uint8_t *row, const struct point *at, int finger)
{
    stock_row_let_go(row, at, finger);
    uint8_t *block = j3_block_b2();
    const int slot = slot_of(row, script_rows(block));
    if (slot >= 0 && stock_under_finger(row, at))
        open_browser(block, (unsigned)slot);
}

/* The encoder that changes a row's value has turned on this row, and stock has counted it. On a Script row it opens the
   browser when it would have come to another name, were there one: after as much of a turn as on every other list */
void scru_turned(uint8_t *row)
{
    uint8_t *block = j3_block_b2();
    const int slot = slot_of(row, script_rows(block));
    if (slot < 0)
        return;
    struct encoder_place *place = (struct encoder_place *)(void *)(row + ROW_ENCODER);
    if (place->at > 0 && place->at < place->name_counts - 1)
        return;
    place->at = place->name_counts / 2;
    open_browser(block, (unsigned)slot);
}

/* A row's vtable: stock's, the draw and the finger let go ours */
enum { ROW_FRAME, ROW_DRAW, ROW_DRAW_INSIDE, ROW_UNDER_FINGER, ROW_FINGER_DOWN, ROW_FINGER_MOVED, ROW_FINGER_UP,
       ROW_ANSWER, ROW_PLACE, ROW_NUMBER, ROW_AT, ROW_SHUT, ROW_NOTIFY, ROW_MESSAGE, ROW_ENTRIES };
static const entry row_vtable[ROW_ENTRIES] = {
    [ROW_FRAME] = (entry)STOCK(0x080b9f76),
    [ROW_DRAW] = (entry)STOCK(0x080aeaf8),
    [ROW_DRAW_INSIDE] = (entry)row_draw,
    [ROW_UNDER_FINGER] = (entry)STOCK(0x080aebaa),
    [ROW_FINGER_DOWN] = (entry)STOCK(0x080b9690),
    [ROW_FINGER_MOVED] = (entry)STOCK(0x080a3314),
    [ROW_FINGER_UP] = (entry)row_let_go,
    [ROW_ANSWER] = (entry)STOCK(0x080b95f0),
    [ROW_PLACE] = (entry)STOCK(0x080b961a),
    [ROW_NUMBER] = (entry)STOCK(0x080a3316),
    [ROW_AT] = (entry)STOCK(0x080aeb5e),
    [ROW_SHUT] = (entry)STOCK(0x080a331a),
    [ROW_NOTIFY] = (entry)STOCK(0x080aec04),
    [ROW_MESSAGE] = (entry)STOCK(0x080a3320),
};

/* This row widget shows a Script row */
void scru_dress(uint8_t *row)
{
    *(const entry **)(void *)row = row_vtable;
}

/* What slot k's Script row says for this code: the script's name, cut to what the row has room for; "none" before a
   file is chosen. The row's sign goes with it */
const char *const *scru_name(uint8_t *block, unsigned slot, uint32_t code)
{
    struct script_rows *rows = script_rows(block);
    const char *name = SCR_IS_SRC(code) ? scr_name(SCR_NUM(code)) : "";
    if (!*name)
        name = "none";
    unsigned length = 0;
    for (; name[length] && length < SCRIPT_NAME; length++)
        rows->text[slot][length] = name[length];
    rows->text[slot][length] = 0;
    rows->name[slot] = rows->text[slot];
    rows->state[slot] = (uint8_t)(SCR_IS_SRC(code) ? scr_state(SCR_NUM(code)) : SCR_NONE);
    return &rows->name[slot];
}

/* ---- the browser's list */
#define NAME_BYTES 256u
/* Stock's list of a folder, filled by the disk task: sorted when it is next read, if it has changed since */
struct folder_list {
    volatile uint32_t count;
    uint32_t most;
    char (*names)[NAME_BYTES];     /* as they came; a folder's begins with a backslash */
    char **sorted;
    volatile uint8_t changed;
};
#define FOLDER_LIST ((struct folder_list *)0x2401f7f4u)
#define critical_enter ((void (*)(void))STOCK(0x08087fd8))
#define critical_leave ((void (*)(void))STOCK(0x08088024))

int scru_is_script(const char *file)
{
    unsigned length = 0;
    while (file[length])
        length++;
    if (length < 3u || file[length - 3u] != '.' || (file[length - 1u] | 0x20) != 's')
        return 0;
    const int first = file[length - 2u] | 0x20;
    if (first == 'j')
        return 1;
    const int only_types = length > 4u && file[length - 5u] == '.' && (file[length - 4u] | 0x20) == 'd';
    return first == 't' && !only_types;
}

/* "*.?s" has let more than .ts and .js in. The last name takes the place of one that goes; a change at a time, as the
   disk task may be at another folder already */
void scru_sift(void)
{
    struct folder_list *list = FOLDER_LIST;
    for (uint32_t at = list->count; at--;) {
        critical_enter();
        const uint32_t count = list->count;
        char *name = list->names[at];
        if (at < count && *name != '\\' && !scru_is_script(name)) {
            for (unsigned i = 0; i < NAME_BYTES; i++)
                name[i] = list->names[count - 1u][i];
            list->count = count - 1u;
            list->changed = 1;
        }
        critical_leave();
    }
}

/* ---- the choice */
/* What the browser is up for. Only while it is: saveload.h's block is there */
static struct script_choice *the_choice(void)
{
    return (struct script_choice *)(void *)(sl_state(0) + SL_SCRIPT);
}

/* The scripts that are read now, a bit each */
static uint32_t under_way(void)
{
    uint32_t some = 0;
    for (unsigned number = 0; number < SCR_MAX; number++) {
        const unsigned state = scr_state(number);
        if (state == SCR_WAIT || state == SCR_LOADING)
            some |= 1u << number;
    }
    return some;
}

/* All the numbers are taken */
static int all_in_use(void)
{
    for (unsigned number = 0; number < SCR_MAX; number++)
        if (scr_state(number) == SCR_NONE)
            return 0;
    return 1;
}

/* Why there was no number for a file */
static const char *no_number(void)
{
    if (all_in_use())
        return "16 scripts at most";
    return scr_block(j3_block_b2()) ? "Busy, try again" : "Not enough free memory";     /* (a Save waits; no block) */
}

/* This file is chosen: its loading is asked for. 0, or the words why it can not be */
const char *scru_choose(const char *path)
{
    unsigned length = 0;
    while (path[length])
        length++;
    if (length >= SC_PATH)
        return "Name too long";
    const uint32_t before = under_way();
    const int number = scr_use(path);
    if (number < 0)
        return no_number();
    EQ_LOOK(j3_block_b2()) = 1;                        /* wavetable_b2.c looks at the scripts from now on */
    struct script_choice *choice = the_choice();
    choice->number = (int8_t)number;
    choice->under_way = before >> number & 1u;
    return 0;
}

/* .. does it still load? Another project that comes takes the slot away it was for */
unsigned scru_loads(void)
{
    const struct script_choice *choice = the_choice();
    if (sl_big()) {
        scru_drop();
        return SCRIPT_GONE;
    }
    const unsigned state = scr_state((unsigned)choice->number);
    return state == SCR_WAIT || state == SCR_LOADING ? SCRIPT_LOADS : SCRIPT_THERE;
}

/* The browser is left while it loads. A script that another slot waits for goes on */
void scru_drop(void)
{
    struct script_choice *choice = the_choice();
    if (choice->number >= 0 && !choice->under_way)
        scr_cancel((unsigned)choice->number);
    choice->number = -1;
}

/* Back to the MOD page, with what was chosen on it */
void scru_home(void)
{
    script_rows(j3_block_b2())->home = 1;
    stock_set_screen(APP, the_choice()->screen, (int16_t)*half_at(APP, APP_MOD_ASKED), *word_at(APP, APP_MOD_ASKED2));
}

/* .. it is there, and its rows are about to be made: the cell, the setting, the row and the place of its list are again
   those it was left with (stock's own are the pad's or the effect's that is up) */
const struct script_choice *scru_arrive(uint8_t *block, uint8_t *view)
{
    const struct script_choice *choice = the_choice();
    uint8_t *list = view + MOD_LIST;
    const struct cell_ref cell = {CELL_TAG, choice->cell, 0};
    script_rows(block)->home = 0;
    stock_mod_cell(view, &cell);
    *half_at(view, MOD_TARGET) = choice->target;
    *word_at(list, LIST_CHOSEN) = choice->row;
    *word_at(list, LIST_ENCODER) = choice->row;
    stock_list_scroll(list + LIST_PANE, choice->scrolled);
    APP[APP_BEFORE] = choice->before;
    return choice;
}

/* ---- the error box */
/* A script that has gone wrong and was not told yet, one at a time */
void scru_frame(void)
{
    if (!slu_free())
        return;
    const int number = scr_told();
    if (number >= 0)
        slu_script_error(scr_file_name(scr_path((unsigned)number)), scr_error((unsigned)number));
}
