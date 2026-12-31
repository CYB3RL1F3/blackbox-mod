/*
 * What a macro moves (2.12): the page behind "List" on its MOD page (macro.h). Original 1010music Blackbox, firmware 3.1.9. Flash
 * bank 2, GUI task: stock at fixed addresses and bank 2 only.
 *
 * THE PAGE is the MOD page's own view, whose list widget gets this file's vtable while it is up: a line for each slot that listens to the
 * macro, pads first (1 .. 16), then the Delay, the Reverb, FX 3, FX 4: the pad's name as the grid has it, the setting's as the MOD page's
 * title writes it (page2.c p2_mod_name, else the registry's label: a setting added later is there by itself), the Amount. Its three
 * header buttons: "MAC1 moves", List, lit, which goes back, and the next macro. Read-only: the encoders and a tap choose the line that is
 * lit, with the list widget's own scroller, as they choose a row of the MOD page.
 *
 * The page of its LFO (2.13, maclfo.c) comes and goes the same way, from the "..." of a row: "MAC1 LFO", LFO, lit, which
 * goes back, and the next macro's. What is said of the list below goes for it too.
 *
 * BACK. Stock leaves the MOD page for the screen before it (app + 0x8ca5). While the list is up that says "the MOD page", so BACK shows
 * this view again, on the picked pad: ml_msg, at that refresh, puts the macro back and the screen before it too.
 *
 * WHAT IT COSTS. Nothing while it is not up: seqpage.c looks at one byte on a MOD page, at a refresh, a click and a frame. Up: four cells
 * read a frame until all twenty have been, then one, and the view drawn again when one of them said something new. The names are kept: a
 * draw only writes the lines in sight.
 */
#include "macro/maclist.h"
#include "pads/page2.h"

#pragma GCC optimize("Os", "no-tree-loop-distribute-patterns")

#define FN(addr) ((addr) | 1u)
typedef void (*vfn)(void);
typedef void (*rect_fn)(uint8_t *w, const int32_t *r);
typedef void (*text_fn)(const char *text, const int32_t *rect, int colour, const void *canvas);
#define fw_label     ((void (*)(uint8_t *, const char *))FN(0x080a3dec))           /* a button's text, */
#define fw_lit       ((void (*)(uint8_t *, int))FN(0x080a3e00))                    /* .. lit or not, */
#define fw_enable    ((void (*)(uint8_t *, int, int))FN(0x080a3f0c))               /* .. to be pressed or not */
#define fw_mod_msg   ((int (*)(uint8_t *, const void *))FN(0x080b7878))            /* the MOD view's message handler */
#define fw_mod_ref   ((void (*)(uint8_t *, const void *))FN(0x080b76a4))           /* its cell */
#define fw_scroll    ((void (*)(uint8_t *, int32_t))FN(0x080b0b74))                /* a scroller turned, */
#define fw_place     ((void (*)(uint8_t *, int32_t))FN(0x080b074c))                /* .. put, */
#define fw_count     ((void (*)(uint8_t *, int32_t))FN(0x080b0984))                /* .. told how many */
#define fw_reg_label ((const char *(*)(unsigned))FN(0x0808e220))                   /* a setting's label in the registry, "Pitch:" */
#define fw_fill      ((void (*)(const int32_t *, int, const void *))FN(0x0808ea22))
#define fw_text8     ((text_fn)FN(0x0808f23c))
#define fw_text16    ((text_fn)FN(0x0808ee54))

#define APP          ((uint8_t *)0x24020088u)
#define APP_PADS     0x1840u                         /* its pads' cells: 0xf0 a row, 0x30 a column */
#define APP_FX       0x2fc0u                         /* the FX's: 0x18 a row */
#define APP_MODDEST  8u                              /* u16: the setting the MOD page was opened for */
#define APP_SCREEN   0x8ca4u
#define APP_BEFORE   0x8ca5u                         /* the screen before it */
#define SCR_MOD      0x13u
#define GUI          (*(uint8_t *const volatile *)0x24002e6cu)
#define GUI_REDRAW   0x2b9u                          /* 1: the lines' layer is drawn in this frame */
#define REF_TAG      0x080eaf38u

/* the MOD view (seqpage.c) */
#define M_PLAY       0x3acu                          /* its header: the button that plays a pad, empty on an FX's page, */
#define M_TITLE      0x510u
#define M_LEARN      0x9e54u
#define M_PAD        0x9e4cu
#define M_TARGET     0x9e50u
#define MSG_LEFT     0xd3u                           /* a message to it: its page is left */
#define L_ROW        0x986cu                         /* its list widget (M_LIST): the row chosen, its scroller: */
#define L_SCROLL     0x9878u
#define L_SEL        0x9884u
#define B_LIT        0x96u
#define ID_LEARN     0x13cu
#define PLAY_VT      0x080eff2cu
#define BTN_VT       0x080efe48u                     /* a plain button's: the text, no picture */

#define CELLS        MAC_CELLS
#define FIRST_PASS   4u                              /* cells read a frame until each has been */
#define WIDE         320u                            /* the surface */
#define ROW_H        12
#define ROWS         15u                             /* the list's 180 pixels */
#define X_NAME       6
#define X_SETTING    164
#define X_END        314                             /* the Amount ends here */
#define INK          3
#define PINK         4
#define BLACK        14                              /* (0 is what the view shows through) */
#define FONT         ((const uint8_t *)0x080ecdc4u)  /* stock's 6 x 8 */

struct mslot {
    int32_t amount;
    uint16_t src, dest;
    int16_t slot;
    uint16_t _r;
};
struct surface {                                     /* 8 bits a pixel, its first row the glass's top one */
    uint8_t *px;
    uint16_t w, h;
    uint8_t format, turn;
};
uint8_t *j3_block_b2(void);                          /* padshape.c */
void pad_info_b2(uint8_t *app, const void *ref, char *info);          /* rename.c: what the grid writes on a pad */

static inline struct mac_list *list_of(uint8_t *j) { return &MAC(j)->list; }
static inline uint32_t u32_at(const uint8_t *p) { return *(const volatile uint32_t *)p; }

/* cell i: 0 .. 15 the pads, then the Delay, the Reverb, FX 3, FX 4 (row 2 is the EQ's, the macros' own) */
static const uint8_t *cell_of(unsigned i)
{
    if (i < 16u)
        return APP + APP_PADS + (i >> 2) * 0xf0u + (i & 3u) * 0x30u;
    i -= 16u;
    return APP + APP_FX + (i + (i > 1u)) * 0x18u;
}

static const struct mslot *slots_of(const uint8_t *cell, unsigned *n)
{
    const struct mslot *s = *(const struct mslot *const *)(cell + 0x10);
    const unsigned c = *(const volatile uint16_t *)(cell + 0x14);
    *n = !s ? 0u : c > 12u ? 12u : c;                /* (stock's own limit) */
    return s;
}

/* the lines are drawn in the second pass, over the view, as stock's rows of the MOD page; the header (its buttons ask for themselves)
   is in the first */
static void redraw(void)
{
    uint8_t *gui = GUI;
    gui[GUI_REDRAW] = 1;
}

/* what cell i has to say; 1: something new */
static int look(struct mac_list *l, unsigned i)
{
    unsigned n, on = 0;
    const struct mslot *s = slots_of(cell_of(i), &n);
    uint32_t sig = 0;
    for (unsigned k = 0; k < n; k++)
        if (s[k].src == MAC_SRC + l->k) {
            on |= 1u << k;
            sig = (sig ^ (uint32_t)s[k].amount ^ (uint32_t)s[k].dest << 16) * 0x01000193u;
        }
    sig ^= sig >> 16;
    int news = on != l->on[i] || (uint16_t)sig != l->sig[i];
    l->on[i] = (uint16_t)on;
    l->sig[i] = (uint16_t)sig;
    if (!on || i >= 16u)
        return news;
    char info[0x60], *to = l->name[i];
    const struct { uint32_t tag; uint16_t cell, _r; } ref = {REF_TAG, (uint16_t)((i >> 2) << 4 | (i & 3u)), 0};
    pad_info_b2(APP, &ref, info);
    char *t = info;                                  /* as the grid: up to the first dot */
    while (*t && *t != '.')
        t++;
    *t = 0;
    if (!info[0] || info[0] == ' ') {                /* it has none: its number */
        const unsigned p = i + 1u;
        t = info;
        *t++ = 'P', *t++ = 'a', *t++ = 'd', *t++ = ' ';
        if (p >= 10u)
            *t++ = '1';
        *t++ = (char)('0' + p % 10u);
        *t = 0;
    }
    for (unsigned k = 0; k < sizeof l->name[0]; k++) {
        const char c = k + 1u < sizeof l->name[0] ? info[k] : 0;
        news |= to[k] != c;
        to[k] = c;
        if (!c)
            break;
    }
    return news;
}

/* ---- drawn */
/* t[0 .. n - 1], its top left pixel p; black on the pink line (`lit`). The surface is only written (macro.c rows() says why); 15 lines
   are up to 700 characters: a glyph's six pixels in two stores, but on the pink one (its empty rows too: the layer is 0 there) */
typedef uint32_t __attribute__((may_alias, aligned(1))) word;
typedef uint16_t __attribute__((may_alias, aligned(1))) half;
#define SIX(n) (uint64_t)(((n) >> 5 & 1u) * INK | ((n) >> 4 & 1u) * (INK << 8) | ((n) >> 3 & 1u) * (INK << 16) | ((n) >> 2 & 1u) * ((uint32_t)INK << 24)) | \
               (uint64_t)(((n) >> 1 & 1u) * INK | ((n) & 1u) * (INK << 8)) << 32
#define SIX4(n) SIX(n), SIX((n) + 1u), SIX((n) + 2u), SIX((n) + 3u)
#define SIX16(n) SIX4(n), SIX4((n) + 4u), SIX4((n) + 8u), SIX4((n) + 12u)
static const uint64_t six[64] = {SIX16(0u), SIX16(16u), SIX16(32u), SIX16(48u)};
static __attribute__((optimize("O2"))) void text(uint8_t *p, const char *t, unsigned n, int lit)
{
    for (; n; n--, t++, p += 6) {
        const unsigned c = (uint8_t)*t - 33u;        /* (a space: nothing) */
        if (c > 0x5eu)
            continue;
        const uint8_t *g = FONT + 8u + c * 8u;
        if (!lit) {                                  /* a row of it: its six pixels, from bit 7 (a '{' has two more) */
            uint32_t rows = ((const word *)g)[0];    /* four rows */
            uint32_t left, right;                    /* (the compiler would load the pair in two) */
#define LINE(r) __asm__("ldrd %0, %1, %2" : "=r"(left), "=r"(right) : "m"(six[rows >> ((r) * 8u % 32u + 2u) & 63u])); \
                *(word *)(p + (r) * WIDE) = left, *(half *)(p + (r) * WIDE + 4) = (uint16_t)right
            LINE(0); LINE(1); LINE(2); LINE(3);
            rows = ((const word *)g)[1];
            LINE(4); LINE(5); LINE(6); LINE(7);
        } else
            for (unsigned r = 0; r < 8u; r++)
                for (uint32_t b = g[r] & 0xfcu; b; b &= b - 1u)
                    p[r * WIDE + 7u - (unsigned)__builtin_ctz(b)] = BLACK;
    }
}

/* a text with macro k's number where `from` has a 1 */
static const char *numbered(char *to, const char *from, unsigned k)
{
    unsigned i = 0;
    do
        to[i] = from[i] == '1' ? (char)('1' + k) : from[i];
    while (from[i++]);
    return to;
}

static unsigned length(const char *t, unsigned most)
{
    unsigned n = 0;
    while (n < most && t[n])
        n++;
    return n;
}

/* a setting's name as the MOD page's title writes it: "MOD: " and our own for ours, else the label but its last character, the colon */
static const char *setting_name(const uint8_t *cell, unsigned id, unsigned *n)
{
    const char *t = p2_mod_name(cell, id);
    if (t) {
        t += 5;
        *n = length(t, 16u);
    } else {
        t = fw_reg_label(id);
        *n = t ? length(t, 17u) : 0u;
        *n -= *n != 0u;
    }
    return t;
}

static unsigned amount(char *t, int32_t v)           /* "+60.0%", as the MOD page's, with its sign */
{
    char d[8];
    unsigned n = 0, k = 0;
    uint32_t a = v < 0 ? (uint32_t)-v : (uint32_t)v;
    if (a > 9999u)
        a = 9999u;
    d[k++] = '%';
    d[k++] = (char)('0' + a % 10u);
    d[k++] = '.';
    for (a /= 10u; k < 4u || a; a /= 10u)
        d[k++] = (char)('0' + a % 10u);
    if (v)
        t[n++] = v < 0 ? '-' : '+';
    while (k)
        t[n++] = d[--k];
    return n;
}

static void row_draw(const struct mac_list *l, unsigned i, const struct mslot *s, uint8_t *p, int lit)
{
    static const char fx[4][8] = {"Delay", "Reverb", "FX 3", "FX 4"};
    const char *t = i < 16u ? l->name[i] : fx[i - 16u];
    char a[12];
    unsigned n;
    text(p + X_NAME, t, length(t, sizeof l->name[0]), lit);
    t = setting_name(cell_of(i), s->dest, &n);
    text(p + X_SETTING, t, n, lit);
    n = amount(a, s->amount);
    text(p + X_END - 6u * n, a, n, lit);
}

static void list_draw(uint8_t *wd, const uint8_t *dc)
{
    uint8_t *j = j3_block_b2();
    const struct surface *s = *(const struct surface *const *)(dc + 4);
    if (!dc[1] || !j || s->format != 5 || s->turn != 1 || s->w != WIDE)
        return;
    const struct mac_list *l = list_of(j);
    if (!l->total) {
        static const int32_t big[4] = {10, 100, 300, 16}, small[4] = {22, 76, 276, 8};
        char t[48];
        if (!l->done)
            return;
        fw_text16("Nothing listens to it yet", big, INK, s);
        fw_text8(numbered(t, "Choose MAC1 as Source in a pad setting's \"...\"", l->k), small, INK, s);
        return;
    }
    const unsigned sel = u32_at(wd + L_SEL);
    unsigned r = 0;
    if (sel - l->first < ROWS) {
        const int32_t bar[4] = {0, 180 - ROW_H * (int32_t)(sel - l->first + 1u), 320, ROW_H};
        fw_fill(bar, PINK, s);
    }
    uint8_t *p = s->px + (s->h - 180u + 2u) * WIDE;
    for (unsigned i = 0; i < CELLS; i++) {
        unsigned n;
        const struct mslot *e = slots_of(cell_of(i), &n);
        for (unsigned on = l->on[i]; on; on &= on - 1u, r++) {
            const unsigned k = (unsigned)__builtin_ctz(on);
            if (r - l->first < ROWS && k < n)
                row_draw(l, i, e + k, p + (r - l->first) * ROW_H * WIDE, r == sel);
        }
    }
    __asm__ volatile("dsb" ::: "memory");            /* (macro.c strip_draw) */
}

/* the line chosen is in sight: moved as little as it takes, as stock's list */
static void in_sight(struct mac_list *l, unsigned sel)
{
    if (sel < l->first)
        l->first = (uint8_t)sel;
    else if (sel >= l->first + ROWS)
        l->first = (uint8_t)(sel - (ROWS - 1u));
    if (l->total <= ROWS)
        l->first = 0;
    else if (l->first > l->total - ROWS)
        l->first = (uint8_t)(l->total - ROWS);
}

static void list_down(uint8_t *wd, const int32_t *pt, int finger)
{
    uint8_t *j = j3_block_b2();
    (void)finger;
    if (!j)
        return;
    struct mac_list *l = list_of(j);
    const unsigned r = l->first + (uint32_t)(179 - pt[1]) / ROW_H;
    if (r >= l->total || r == u32_at(wd + L_SEL))
        return;
    fw_place(wd + L_SCROLL, (int32_t)r);
    redraw();
}

/* the widget under a finger: this one, none of stock's rows, which are still its children */
static int list_at(uint8_t *wd, const int32_t *pt, uint8_t **out)
{
    if ((uint32_t)pt[0] >= 320u || (uint32_t)pt[1] >= 180u)
        return 0;
    *out = wd;
    return 1;
}

/* stock's fourteen entries: the draw and the finger ours, nothing for its rows to do meanwhile */
#define S(x) ((vfn)(x))
#define NOTHING S(0x080a370d)
static const vfn list_vt[14] = {NOTHING, S(list_draw), NOTHING, S(0x080aebab), S(list_down), S(0x080a3315), S(0x080a370f),
    S(0x080a3323), S(0x080b9b81), S(0x080a3317), S(list_at), S(0x080a331b), S(0x080b9c09), S(0x080a3321)};

/* ---- the header, the way in and out */
static void place(uint8_t *w, int32_t x, int32_t width)
{
    const int32_t r[4] = {x, 182, width, 38};
    ((rect_fn)(*(uint32_t *const *)w)[8])(w, r);
}

/* the page is a macro's (or is one no more): "List" needs more than the 47 pixels of the button that plays a pad */
void ml_head(uint8_t *j, uint8_t *v, int on)
{
    struct mac_list *l = list_of(j);
    uint8_t *play = v + M_PLAY;
    if (l->head >= HEAD_LIST)
        ml_off(j, v);
    ml_rows(j, v, 0);                                /* (its rows' "..." with it: maclfo.c) */
    l->left = 0;
    l->ask = ASK_NOTHING;
    l->head = on ? HEAD_MOD : HEAD_STOCK;
    if (u32_at(play) != (on ? PLAY_VT : BTN_VT))
        return;
    *(uint32_t *)play = on ? BTN_VT : PLAY_VT;
    place(v + M_TITLE, 0, on ? 174 : 191);
    place(v + M_LEARN, on ? 175 : 192, 80);
    place(play, on ? 256 : 273, on ? 64 : 47);
    fw_label(play, on ? "List" : "");
}

/* the list (the LFO's page) is not up any more: the widget and the buttons are the MOD page's, on the row it was on */
void ml_off(uint8_t *j, uint8_t *v)
{
    struct mac_list *l = list_of(j);
    uint8_t *w = v + M_LIST;
    if (l->head == HEAD_LFO)
        mac_page_shut(j, v);
    l->head = HEAD_MOD;
    *(uint32_t *)w = LIST_VT;
    fw_count(w + L_SCROLL, 48);                      /* (the most its rows can be; the refresh that follows counts them) */
    fw_place(w + L_SCROLL, l->row);
    *(volatile uint32_t *)(w + L_ROW) = l->row;
    fw_label(v + M_LEARN, "Learn");
    fw_lit(v + M_LEARN, 0);
    fw_label(v + M_PLAY, "List");
}

/* the list of macro l->k, from its start, or its LFO's page: whichever is up */
static void show(uint8_t *j, uint8_t *v)
{
    struct mac_list *l = list_of(j);
    const int lfo = l->head == HEAD_LFO;
    char t[12];
    fw_label(v + M_TITLE, numbered(t, lfo ? "MAC1 LFO" : "MAC1 moves", l->k));
    fw_label(v + M_PLAY, numbered(t, "MAC1", (l->k + 1u) & 3u));
    *(uint16_t *)(v + M_TARGET) = (uint16_t)mac_id(l->k);
    if (lfo) {
        mac_page_show(j, l->k);
        return;
    }
    for (unsigned i = 0; i < CELLS; i++)
        l->on[i] = l->sig[i] = 0;
    l->at = l->done = l->total = l->first = 0;
    fw_count(v + M_LIST + L_SCROLL, 1);
    fw_place(v + M_LIST + L_SCROLL, 0);
    redraw();
}

/* the list, or the LFO's page (lfo), comes up in the place of the macro's MOD page, which waits behind it on its row.
   0: it does not, it has no memory */
static int come_up(uint8_t *j, uint8_t *v, int lfo)
{
    struct mac_list *l = list_of(j);
    const int k = mac_index(*(const uint16_t *)(v + M_TARGET));
    if (k < 0)
        return 0;
    if (lfo && !mac_page_open(j, v))
        return 0;
    if (v[M_LEARN + B_LIT]) {                        /* a Learn that waits is off, as when the page is left */
        const struct { uint16_t id, _r; uint32_t w[5]; } hide = {MSG_LEFT, 0, {0, 0, 0, 0, 0}};
        fw_mod_msg(v, &hide);
    }
    l->k = (uint8_t)k;
    l->row = (uint8_t)u32_at(v + M_LIST + L_ROW);
    l->back = APP[APP_BEFORE];
    APP[APP_BEFORE] = SCR_MOD;
    ml_rows(j, v, 0);
    l->head = lfo ? HEAD_LFO : HEAD_LIST;
    if (!lfo)
        *(const vfn **)(v + M_LIST) = list_vt;
    fw_label(v + M_LEARN, lfo ? "LFO" : "List");
    fw_enable(v + M_LEARN, 1, 0);
    fw_lit(v + M_LEARN, 1);
    show(j, v);
    return 1;
}

/* a frame on a macro's page, before it is drawn. 0: its MOD page; 1: the list, or the LFO's page, is up; 2: it was: the
   MOD page has its rows to make */
int ml_frame(uint8_t *j, uint8_t *v)
{
    struct mac_list *l = list_of(j);
    const unsigned ask = l->ask;
    l->ask = ASK_NOTHING;
    EQ_LOOK(j) = 1;                                  /* a slot may come here */
    if (l->head == HEAD_MOD && (ask == ASK_OPEN || ask == ASK_LFO))
        return come_up(j, v, ask == ASK_LFO);        /* (this frame draws the view, the next the list's first lines) */
    if (l->head < HEAD_LIST)
        return 0;
    if (ask == ASK_CLOSE) {
        ml_off(j, v);
        APP[APP_BEFORE] = l->back;
        redraw();
        return 2;
    }
    if (ask == ASK_NEXT) {
        l->k = (l->k + 1u) & 3u;
        show(j, v);
        return 1;
    }
    if (l->head == HEAD_LFO) {
        mac_page_frame(j, l->k);
        return 1;
    }
    int news = 0;
    for (unsigned n = l->done ? 1u : FIRST_PASS; n; n--) {
        news |= look(l, l->at);
        if (++l->at == CELLS) {
            l->at = 0;
            news |= !l->done;
            l->done = 1;
            break;
        }
    }
    if (news) {
        unsigned total = 0;
        for (unsigned i = 0; i < CELLS; i++)
            for (unsigned on = l->on[i]; on; on &= on - 1u)
                total++;
        l->total = (uint8_t)total;
        fw_count(v + M_LIST + L_SCROLL, total ? (int32_t)total : 1);
        in_sight(l, u32_at(v + M_LIST + L_SEL));
        redraw();
    }
    return 1;
}

/* a message to the view of a macro's page. 1: it goes no further */
int ml_msg(uint8_t *j, uint8_t *v, const uint16_t *msg)
{
    struct mac_list *l = list_of(j);
    if (msg[0] - 0x66u < 2u) {                       /* the page's rows are to be made */
        if (l->left) {                               /* BACK from the list: the macro's again (this file's head) */
            const struct { uint32_t tag; uint16_t cell, _r; } ref = {REF_TAG, MAC_CELL, 0};
            l->left = 0;
            fw_mod_ref(v, &ref);
            *(uint16_t *)(v + M_TARGET) = *(uint16_t *)(APP + APP_MODDEST) = (uint16_t)mac_id(l->k);
            APP[APP_BEFORE] = l->back;
        }
        /* (the rows are not in sight: ml_frame's 2 makes them) */
        return l->head >= HEAD_LIST && *(const uint16_t *)(v + M_PAD) == MAC_CELL;
    }
    if (msg[0] == MSG_LEFT && l->head == HEAD_MOD)
        MAC(j)->dots = 0;                            /* the page is left: so is a finger on a "..." */
    if (l->head < HEAD_LIST)
        return 0;
    if (msg[0] == 0x32) {                            /* an encoder */
        if (l->head == HEAD_LFO) {
            mac_page_turn(j, msg[6], (int16_t)msg[8]);
            return 1;
        }
        uint8_t *w = v + M_LIST;
        const uint32_t was = u32_at(w + L_SEL);
        if (l->total > 1u)
            fw_scroll(w + L_SCROLL, (int16_t)msg[8]);
        if (u32_at(w + L_SEL) != was) {
            in_sight(l, u32_at(w + L_SEL));
            redraw();
        }
        return 1;
    }
    if (msg[0] == MSG_LEFT) {                            /* the page is left; the same screen comes next: by BACK */
        ml_off(j, v);
        l->left = APP[APP_SCREEN] == SCR_MOD;
    }
    return msg[0] == 0x151;                          /* (a Learn is over: List stays lit) */
}

/* a header button of a macro's page, a knob of its LFO's. 1: it goes no further */
int ml_click(uint8_t *j, const uint16_t *msg)
{
    struct mac_list *l = list_of(j);
    const unsigned id = msg[6], up = l->head >= HEAD_LIST;
    if (l->head == HEAD_LFO && mac_page_message(j, l->k, msg))
        return 1;
    if (msg[0] - 1u > 1u || !l->head || (id && !(up && id == ID_LEARN)))
        return 0;
    if (msg[0] == 2)
        l->ask = !up ? ASK_OPEN : id ? ASK_CLOSE : ASK_NEXT;
    return 1;
}
