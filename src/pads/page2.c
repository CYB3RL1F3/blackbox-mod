/*
 * The pad editing view's second pages (2.9). Original 1010music Blackbox, firmware 3.1.9. Flash bank 2, GUI task.
 *
 * A press on MAIN while Main is open shows Main+, the pad's second filter and its delay (padfx.h: eight knobs, two
 * blocks); a press on LFO while LFO is open shows LFO+, LFO 2 and 3 (lfo.c). Another press goes back; any other tab closes
 * the second page. The lit tab names what is shown. The page number stays stock's (0 Main, 2 LFO): the encoders, the
 * menus, INFO, BACK, the MOD page's way back and the lit tab all go by it. struct p2 (page2.h) says which page has its
 * second one up; as with stock's page number, it stays through a visit to another screen or another pad.
 *
 *   top      Cutoff  Res     | Sync / Time  Feedback
 *   bottom   Mode    Filter  | Send         Mode
 *            FILTER          | (DELAY MEM FULL)         <- in the 17 px free under the knobs
 *
 * The first of the delay's shows Sync or Time, the one its Mode's setting uses (2.10; as stock's FX delay has its two times
 * on one knob, by its Beat Sync): turning Mode makes the page's rows anew in that frame, that knob's with them (p2_rows). A
 * slot on Mode changes what is heard, not that knob.
 *
 * DELAY MEM FULL is there only while the engine leaves this pad's new sound out of its delay for want of memory (struct pf's
 * `full`); that place is empty the rest of the time.
 *
 * A Granular pad's Gran (2.12, grain.h): stock's six knobs, Freeze and Scan on its two free places (p2_rows adds them to the list stock
 * has just made: no table in flash is changed). A press on GRAN while it is open: Gran+, in the same way.
 *
 *   top      Pitch Rnd  Scale  Level Rnd  Spacing Rnd
 *   bottom   Glide
 *
 * Nothing is written to a pad's settings by looking at the page: a knob whose setting is not in the store shows its
 * default, and the setting goes in when the knob is turned (stock's set path writes only an id that is there).
 *
 * Bank 2 not live: none of this runs, and lfo.c's fourth tab holds LFO 2 and 3 as before. A Granular pad's page 3 is Gran;
 * page 3 on a pad of another kind (Gran was open, then another pad was picked) shows LFO 2 and 3's knobs in 2.8 already:
 * so it does here, under the LFO tab.
 */
#include "pads/page2.h"
#include "padfx/padfx.h"
#include "chop/slicedir.h"

#pragma GCC optimize("Os", "no-tree-loop-distribute-patterns")

#define FN(addr) ((addr) | 1u)
#define APP          ((uint8_t *)0x24020088u)
#define GUI_PTR      (*(uint8_t *const volatile *)0x24002e6cu)
#define GUI_VIEW     0x2b4u          /* the view on screen */
#define GUI_DRAW     0x2b8u          /* 1: the view is to be drawn, whole */
#define GUI_PADEDIT  0x732d8u        /* the pad editing view: */
#define PV_PAGE      0xf6ccu
#define PV_REF       0xd810u         /* its pad's ref; + 4: row << 4 | column */
#define PV_BIG       0xa5e8u         /* the eight-knob page */
#define PV_LIST      0xd50u          /* the page of rows: */
#define PL_COUNT     0x9868u
#define PL_SEL       0x986cu         /* the row the encoders turn */
#define PL_ID        0x40cu          /* row 0's setting, and its "..." box: shown or not */
#define PL_BOX       0x403u
#define PL_ROW       0x328u
#define PL_MAX       48u
#define MODE_SLICER  2
#define HIDDEN       0x30u
#define TAB(b, k)    (0x10138u + 0x3c0u * (b) + 0xa0u * (k))     /* tab bar b, page k's button */
#define TAB_ID0      0x12fu
#define P_MODE       0x8bu
#define MODE_GRAN    3
#define P_MULTISAM   0xeau
#define M_TITLE      0x510u          /* the MOD view's title, */
#define M_REF        0x9e48u         /* ... its cell's ref, */
#define M_TARGET     0x9e50u         /* ... the setting it is for */

#define fw_label       ((void (*)(void *, const char *))FN(0x080a3dec))
#define fw_button      ((void (*)(uint8_t *, int))FN(0x080a3e00))      /* lit or not */
#define fw_tabs        ((void (*)(uint8_t *, int))FN(0x080b8724))
#define fw_pad_notify  ((int (*)(void *, const void *))FN(0x080b9404))
#define fw_pad_store   ((uint8_t *(*)(uint8_t *, const void *))FN(0x08098d0c))
#define fw_setting     ((int (*)(const void *, unsigned))FN(0x08093e9c))
#define fw_row_add     ((void (*)(void *, int, int))FN(0x080a5038))
#define fw_row_slot    ((void (*)(void *, unsigned, int, unsigned))FN(0x080a50c6))
#define fw_slot_at     ((int (*)(const void *, unsigned, void *))FN(0x08094a30))
#define fw_slots_show  ((void (*)(uint8_t *, const uint16_t *, int))FN(0x080a8598))
#define fw_notify_up   ((int (*)(uint8_t *, const void *))FN(0x080aed14))
#define fw_text        ((void (*)(const char *, const int32_t *, int, void *))FN(0x0808f23c))

uint8_t *j3_block_b2(void);

/* down each column: top left, bottom left, top right, bottom right; then the other block. K_TIME: Sync, or Time */
static const uint8_t main2[8] = {PF_CUT, PF_MODE, PF_RES, PF_FILT, PF_SYNC, PF_SEND, PF_FB, PF_DMODE};
#define K_TIME 4u
#define K_DMODE 7u
/* a big knob (stock's; ccvis.c): 0x3d0 bytes, the first at + 0x40 */
#define BK(i)        (PV_BIG + 0x40u + 0x3d0u * (i))
#define BK_TURN      0x78u           /* its turn: where it is, */
#define BK_STEP      0x80u           /* ... how much of one is a step: 40, 400 on a list (FUN_080a8cd4) */
#define BK_ID        0x94u
#define BK_VALUE     0x98u
#define BK_LABEL_W   0xacu           /* the width its value's text is centred in: the knob's own, WIDTH */
#define WIDTH        0xcu
#define fw_turn_at   ((void (*)(uint8_t *, int))FN(0x080b074c))
#define P_LFO 0x1a9u                 /* lfo.c: 2 Wave, Rate, Trig, Offset, then LFO 3's */

/* a Granular pad's Gran page (2.12, grain.h): stock's six, Freeze and Scan on its two free knobs; Gran+, its second page */
#define GRAN_FIRST 0x17cu            /* the Grain page's list starts with this one */
static const uint16_t gran_ids[8] = {0x17c, 0x180, 0x17e, 0x5d, 0x5b, 0x17f, 0xa9, 0xaa};
static const uint8_t gran2[5] = {GR_PITCH, GR_MODE, GR_LEVEL, GR_SPACE, GR_GLIDE};
#define P2_GRAN 0x40u                /* in p2.told: a Gran page is up: its grey needles are p2_frame's */

static struct p2 *state(void)
{
    uint8_t *j = j3_block_b2();
    return j ? (struct p2 *)(j + J3_PAGE2) : 0;
}

/* struct p2 has changed: while a byte of it is set p2_frame is to run, and wt_poll_b2 looks at one word for all of 2.9
   (padfx.h): 0 there becomes PF_PAGES, and 0 again once every byte is, never anything else */
static void word(struct p2 *s)
{
    uint32_t to = *(const uint32_t *)s ? PF_PAGES : 0u, was = PF_PAGES - to;
    __atomic_compare_exchange_n((uint32_t *)((uint8_t *)s - J3_PAGE2 + J3_PF), &was, to, 0, __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST);
}

static unsigned page_of(const uint8_t *view)
{
    return *(const uint32_t *)(view + PV_PAGE);
}

/* the page whose second page this view shows (0 or 2), or -1 */
static int second(const struct p2 *s, const uint8_t *view)
{
    unsigned p = page_of(view);
    return s && s->up && s->up == p + 1u ? (int)p : -1;
}

static uint8_t *store_of(uint8_t *view)
{
    return fw_pad_store(APP, view + PV_REF);
}

/* A tab let go. Stock opens its page next, as ever (message 0x12e, the app's set_screen, the view rebuilt) */
void p2_click(uint8_t *view, unsigned id)
{
    unsigned k = id - TAB_ID0;
    struct p2 *s = state();
    if (k > 4u || !s)
        return;
    int again = k == page_of(view) && (k == 0u || k == 2u || k == 3u);
    s->up = (uint8_t)(again && s->up != k + 1u ? k + 1u : 0u);     /* (`up` can name another page than the one open, which
                                                                        was then reached without its tab: no second page
                                                                        is up) */
    word(s);
}

/* a second page's settings (lfo: LFO+'s eight, else Main+'s nine, as pf_ids orders them), in one pass over the pad's store.
   One that is not in there has its default (padfx.h: only what was moved is) */
static void settings(const uint8_t *store, int lfo, int32_t *v)
{
    const unsigned n = lfo ? 8u : PF_N;
    for (unsigned k = 0; k < n; k++)
        v[k] = lfo ? 0 : pf_def[k];
    const uint8_t *e = *(const uint8_t *const *)(store + 4), *end = e + 8u * *(const uint16_t *)(store + 10);
    for (; e < end; e += 8) {
        unsigned id = *(const uint16_t *)e, k = id - P_LFO;
        if (!lfo)
            k = (unsigned)pf_index(id);
        if (k < n)
            v[k] = *(const int32_t *)(e + 4);
    }
}

/* chop_pages' list of a page other than 1: the pad view's Main (Level first) or LFO (Waveform first) while its second page
   is up gets that page's rows instead, and the pad's modulation slots, as stock fills them in (FUN_08098d40) */
int p2_rows(void *list)
{
    uint32_t *l = (uint32_t *)list;
    uint8_t *view = GUI_PTR;
    unsigned first = l[0] ? *(const uint16_t *)(l + 1) : 0u;
    if (!view || (first != 4u && first != 8u && first != GRAN_FIRST))
        return 0;
    view += GUI_PADEDIT;
    if (first == GRAN_FIRST) {
        const uint8_t *st = store_of(view);
        const int more = second(state(), view) == 3;
        if (more)
            l[0] = 0;
        for (unsigned i = 0; i < (more ? 5u : 2u); i++) {
            const unsigned id = more ? gr_ids[gran2[i]] : gran_ids[6u + i];
            fw_row_add(list, (int)id, fw_setting(st, id));
        }
        struct { uint32_t amount; uint16_t src, dest; uint8_t slot, r[3]; } g;
        for (unsigned i = 0; fw_slot_at(st, i, &g); i++)
            fw_row_slot(list, g.dest, g.slot, g.src);
        return 1;
    }
    int p = second(state(), view);
    if (p < 0 || first != (p ? 8u : 4u))
        return 0;
    uint8_t *store = store_of(view);
    int32_t v[PF_N];
    settings(store, p, v);
    l[0] = 0;
    for (unsigned i = 0; i < 8u; i++) {
        unsigned k = p ? i : i == K_TIME && !(dm_bits((unsigned)v[PF_DMODE]) & DM_SYNC) ? PF_TIME : main2[i];
        fw_row_add(list, p ? (int)(P_LFO + k) : pf_ids[k], v[k]);
    }
    struct {
        uint32_t amount;
        uint16_t src, dest;
        uint8_t slot, r[3];
    } s;
    for (unsigned i = 0; fw_slot_at(store, i, &s); i++)
        fw_row_slot(list, s.dest, s.slot, s.src);
    return 1;
}

static unsigned pos_rows(const uint8_t *view)    /* how many rows the Pos page has; 0 on another page */
{
    const unsigned n = page_of(view) == 1u ? *(const uint32_t *)(view + PV_LIST + PL_COUNT) : 0;
    return n < PL_MAX ? n : PL_MAX;
}

/* row i of the Pos page, if it is one stock gives no "..." box: Reverse, a Clip's, a Slicer's Direction (their slots are
   Reverse's: seqpage.c sqp_msg), Texture's Grain Size and Scatter; else 0 */
static uint8_t *turned_row(uint8_t *view, unsigned i)
{
    uint8_t *r = view + PV_LIST + i * PL_ROW;
    if (i >= pos_rows(view))
        return 0;
    const unsigned id = *(const uint16_t *)(r + PL_ID);
    return id == P_REVERSE || id == P_CREV || id == P_DIR || txm_index(id) >= 0 ? r : 0;
}

/* (its Mode first: it is near the start of a pad's list, and most pads have another; 160 instructions of Main's dearest frame) */
static int is_gran(const uint8_t *store)
{
    return fw_setting(store, P_MODE) == MODE_GRAN && !fw_setting(store, P_MULTISAM);
}

/* the page up is a Granular pad's Gran or Gran+ */
static int gran_up(uint8_t *view)
{
    const uint8_t *st = page_of(view) == 3u ? store_of(view) : 0;
    return st && is_gran(st);
}

/* INFO opens the MOD page on the selected knob if the last 0x152 said it has one: stock's (FUN_080b8898) knows only its own
   28 parameters. Main+'s have one, and the rows above; LFO+'s, as in 2.8, none */
static void selected(uint8_t *view)
{
    if (second(state(), view) && !gran_up(view) && !turned_row(view, *(const uint32_t *)(view + PV_LIST + PL_SEL)))
        return;
    struct {
        uint16_t type, r0;
        uint32_t tag;
        uint16_t id, r1;
        int32_t a, b, c;
    } msg = {0x152, 0, 0x080cfba4u, *(const uint16_t *)(view + PV_REF + 4u), 0, 1, 0, 0};
    fw_notify_up(view, &msg);
}

/* The delay's Mode is being turned, or was less than PF_REST ms ago: the audio task is told how many blocks are left, so that
   repeats don't take the time of the Modes that go by (padfx_dsp.c turned). Every turn of the encoder counts, also those
   that are not a step yet: a slow hand is a turn too. (The ring: stock's, for the knob's speed, FUN_080b0cc4) */
#define PF_REST      250u
#define BK_RING      0x34u           /* its last 8 turns: how much, when; + 0x40: how many there were */
#define CLOCK_MS     (*(const volatile uint32_t *)0x2402eee0u)     /* this pass of the GUI's loop (FUN_0808b044) */
static void turning(const uint8_t *j, const uint8_t *view)
{
    const uint8_t *ring = view + BK(K_DMODE) + BK_RING;
    const uint32_t at = (*(const uint32_t *)(ring + 0x40) - 1u) & 7u, ago = CLOCK_MS - *(const uint32_t *)(ring + 8u * at + 4u);
    struct pf *f = pf_state(j);
    const unsigned id = *(const uint16_t *)(view + PV_REF + 4u);
    if (ago < PF_REST && f)
        *(volatile uint8_t *)&f->snd.st[(id >> 4 & 3u) * 4u + (id & 3u)].turn = (uint8_t)((PF_REST - ago) * 3u / 8u + 1u);
}

int p2_knob(uint8_t *view, const uint16_t *msg)
{
    uint32_t id = *(const uint32_t *)((const uint8_t *)msg + 0xc);
    if (msg[0] == 0x6e && (pf_index(id) >= 0 || gr_ours(id))) {
        pf_ensure(store_of(view), id);
        const struct p2 *s = state();
        if (id == pf_ids[PF_DMODE] && s)
            turning((const uint8_t *)s - J3_PAGE2, view);    /* before the app has it */
    }
    return fw_pad_notify(view, msg);
}

/* another knob or row is the selected one */
int p2_select(uint8_t *view, const uint16_t *msg)
{
    int r = fw_pad_notify(view, msg);
    selected(view);
    return r;
}

/* The one value too long for its place, the delay's Mode PingPong: centred in 10 px less, its text is 5 px further left, clear
   of the knob's "..." boxes. Every other value of every other setting is where stock has it */
void p2_fit(uint8_t *k)
{
    int ping = *(const uint16_t *)(k + BK_ID) == pf_ids[PF_DMODE] && *(const int32_t *)(k + BK_VALUE) == (int32_t)DM_PINGPONG;
    *(int32_t *)(k + BK_LABEL_W) = *(const int32_t *)(k + WIDTH) - (ping ? 10 : 0);
}

/* p2_built for a Granular pad's Gran and Gran+ (a function of its own: no other page pays for it) */
static __attribute__((noinline)) void gran_built(struct p2 *s, uint8_t *view, int p)
{
    const uint8_t now = s->up | P2_GRAN;
    if (s->told != now) {
        *(uint32_t *)((uint8_t *)s - J3_PAGE2 + J3_CCVIS) ^= 0x5bd1e995u;     /* as below */
        s->told = now;
    }
    s->tabs = p == 3 ? 2 : 0;           /* 2: Gran+ (lfo.c lfo_tabs, the rebuild's last call, writes Gran) */
    p2_fit(view + BK(K_DMODE));         /* (this knob may come from Main+'s PingPong) */
    word(s);
    fw_label(view + TAB(1, 0), "Main");
    fw_label(view + TAB(1, 2), "LFO");
    s->warned = 0;
    fw_slots_show(view + PV_BIG, p == 3 ? &gr_ids[GR_OWN] : gran_ids, p == 3 ? GR_N - GR_OWN : 8);
    selected(view);
}

/* the view was rebuilt: its header is what stock makes last but for the tab bar */
void p2_built(uint8_t *view)
{
    struct p2 *s = state();
    if (!s)
        return;
    const uint8_t *store = store_of(view);
    int p = second(s, view), gran = is_gran(store);
    s->tabs = !gran;
    if (gran && page_of(view) == 3u) {
        gran_built(s, view, p);
        return;
    }
    uint8_t *time = view + BK(K_TIME);
    int free = !p && *(const uint16_t *)(time + BK_ID) == pf_ids[PF_TIME];
    uint8_t now = free ? s->up | P2_FREE : s->up;
    if (s->told != now) {
        *(uint32_t *)((uint8_t *)s - J3_PAGE2 + J3_CCVIS) ^= 0x5bd1e995u;     /* struct ccv's first word, the signature it
                                                                                 knows a page by: this one is new to it */
        s->told = now;
    }
    /* Time is a list for its text; it has as many steps as a knob in percent and turns at that speed (a knob that keeps its
       setting keeps this too, and where its turn is between two steps) */
    if (free && *(const uint32_t *)(time + BK_STEP) != 40u) {
        *(uint32_t *)(time + BK_STEP) = 40u;
        fw_turn_at(time + BK_TURN, *(const int32_t *)(time + BK_VALUE));
    }
    p2_fit(view + BK(K_DMODE));
    word(s);
    fw_label(view + TAB(gran, 0), p ? "Main" : "Main+");
    fw_label(view + TAB(gran, 2), p == 2 || (!gran && page_of(view) == 3u) ? "LFO+" : "LFO");
    if (p) {
        s->warned = 0;
        const unsigned n = pos_rows(view);
        for (unsigned i = 0; i < n; i++) {          /* the rows of ours with a "..." box (stock has just set its own) */
            uint8_t *r = turned_row(view, i);
            if (r)
                r[PL_BOX] = 1;
        }
        if (n)
            selected(view);
        return;
    }
    fw_slots_show(view + PV_BIG, pf_ids, PF_N);     /* the "..." boxes: stock shows its own 28 parameters' */
    selected(view);
}

/* The MOD page's title is "MOD: " and the setting's name: ours, there, get names that are not also Main's (Filter, Res) or
   an FX cell's. The knobs keep their short ones. And a slot on one of ours may come now: struct pf is asked for. The page's
   setting is written in one place for a pad (0x0808b654's case 0xb7), its refresh (0x66) sent in the same breath, and its
   rows are made by that refresh: this runs before anything on the page can be touched */
const char *p2_mod_name(const uint8_t *cell, unsigned id)
{
    static const char *const name[PF_N] = {
        [PF_CUT] = "MOD: Cutoff 2", [PF_RES] = "MOD: Res 2", [PF_MODE] = "MOD: Mode 2", [PF_FILT] = "MOD: Filter 2",
        [PF_SYNC] = "MOD: Delay Sync", [PF_FB] = "MOD: Delay Fdbk", [PF_SEND] = "MOD: Delay Send",
        [PF_DMODE] = "MOD: Delay Mode", [PF_TIME] = "MOD: Delay Time"};
    static const char *const grain[GR_N] = {"MOD: Grain Size", "MOD: Density", "MOD: Scatter", "MOD: Window", "MOD: Grain Pan", "MOD: Freeze",
                                            "MOD: Scan", "MOD: Pitch Rnd", "MOD: Level Rnd", "MOD: Spacing", "MOD: Scan Glide", "MOD: Pitch Mode"};
    int k = pf_index(id), g = gr_index(id);
    if (g >= 0)
        return grain[g];
    if (k >= 0)
        return name[k];                              /* (Reverse: revmod.c; stock's name is Reverse) */
    return id == P_REVERSE && cell && fw_setting(cell, P_MODE) == MODE_SLICER ? "MOD: Direction" : 0;
}

void p2_mod_title(uint8_t *mod)
{
    const unsigned id = *(const uint16_t *)(mod + M_TARGET);
    const char *t = p2_mod_name(id == P_REVERSE ? fw_pad_store(APP, mod + M_REF) : 0, id);
    if (t)
        fw_label(mod + M_TITLE, t);
    if (t || id == P_REVERSE || txm_index(id) >= 0)      /* (txmod.c; stock's names are Grain Size and Scatter) */
        pf_ask();
}

/* 1: the pad on Main+ is out of delay memory, says the audio task. No struct pf (no pad has used the nine settings yet, or
   it is on its way): 0 */
static unsigned delay_full(const uint8_t *j, const uint8_t *view)
{
    const struct pf *f = pf_state(j);
    unsigned id = *(const uint16_t *)(view + PV_REF + 4u);
    return f ? *(const volatile uint16_t *)&f->full >> ((id >> 4 & 3u) * 4u + (id & 3u)) & 1u : 0u;
}

/* Once a GUI frame before it is drawn, while a byte of struct p2 is set.
   - After a rebuild: LFO+ is no tab any more, so stock's own four-tab bar (Main Pos LFO Conf) comes back on every pad but a
     Granular one, which keeps its five, with Gran (the rebuild's last call, lfo.c lfo_tabs, has put the five up). A
     Multisample pad keeps the Pos tab the mod gave it (stock's bar 2 has none).
   - Main+ up: its grey needles, where the text of the delay's Mode goes; and the warning, come or gone, gets the view drawn,
     once. */
void p2_frame(uint8_t *j)
{
    uint8_t *gui = GUI_PTR;
    if (!gui)
        return;
    struct p2 *s = (struct p2 *)(j + J3_PAGE2);
    uint8_t *view = gui + GUI_PADEDIT;
    if (s->tabs) {
        if (s->tabs == 2u)
            fw_label(view + TAB(1, 3), "Gran+");
        else {
            fw_tabs(view, 0);
            if (page_of(view) == 3u)
                fw_button(view + TAB(0, 2), 1);
        }
        s->tabs = 0;
        word(s);
    }
    if (*(uint8_t *const *)(gui + GUI_VIEW) != view)
        return;
    if (second(s, view)) {
        if (s->told & P2_GRAN)
            ccv_pf(view);               /* Gran+'s grey needles */
        return;
    }
    turning(j, view);
    ccv_pf(view);
    p2_fit(view + BK(K_DMODE));
    if (!view[PV_BIG + HIDDEN] && delay_full(j, view) != s->warned) {
        s->warned = 0;                  /* (p2_draw, later in this frame, says if it is there; the audio task can change its
                                           mind between the two: the next frame sees to it) */
        gui[GUI_DRAW] = 1;
    }
}

/* the words under the knobs, with the whole view (dc[0]: the layer under the needles, the menus and the messages) */
void p2_draw(uint8_t *view, const uint8_t *dc)
{
    struct p2 *s;
    if (!dc[0] || !(s = state()) || second(s, view) || view[PV_BIG + HIDDEN])
        return;
    static const int32_t at[2][4] = {{5, 46, 84, 9}, {166, 46, 84, 9}};     /* 166: the outline of Send, when it is the knob
                                                                                selected, falls between two letters */
    void *canvas = *(void *const *)(dc + 4);
    fw_text("FILTER", at[0], 15, canvas);
    if (delay_full((const uint8_t *)s - J3_PAGE2, view)) {
        fw_text("DELAY MEM FULL", at[1], 15, canvas);
        s->warned = 1;
    }
}
