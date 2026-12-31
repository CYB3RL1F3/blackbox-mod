/*
 * ChopShop: a fifth pad mode in the Mode list that is a Slicer underneath (0x8b = 2) plus the flag P_CHOP, so a project
 * stays a plain Slicer on stock firmware. Original 1010music Blackbox, firmware 3.1.9. research/slicer/MODE_LIST_RE.md.
 *
 * The list (data patch): Sample, Clip, Slicer, ChopShop, Granular, New Rec, New Multi (7 entries; stock has 6). The
 * popups give a POSITION; chop_set maps it to the stored value before stock's set handler sees it (stock sends the raw
 * value to the engine first): 3 -> Slicer + flag, 4.. -> 3.. The two popup highlights map back.
 * Entering ChopShop: Launch Mode Gate (a chop plays while the pad is held), Sync on and Stretch Cyclic (Stock does
 * not stretch a chop at all; Cyclic is the lightest model). Its POS page gets three rows of ours, at the top of the page: Chop (Off, 1/4, 1/2, Beat, 2 Beats, Bar, Find, Random: picking one runs it, chop.c; the same setting is
 * the ChopShop flag), Roll (any turn rolls new Find / Random chops; not stored) and Tempo (1/2, x1, x2 on the
 * detected tempo: kept in P_SEL_BEATS, unused on Slicer pads; a new sample or a mode change resets it). A new sample on a ChopShop pad keeps it ChopShop and chops it again.
 * CPU: none per audio block; UI events only.
 * OSCILLATOR and WAVETABLE (CYBERBOX): two more modes at the list's end, each a Sample pad underneath plus its selector
 * (P_OSC = the Shape, P_WT = the table), so a project stays a plain Sample pad on stock. P_OSC != 0 wins over P_WT,
 * here, in chopmode_b2.c and in the engine (wt_voice.c). Their rows' registration, POS pages and names live in bank 2
 * (chopmode_b2.c), reached only with bank 2 there; the list, the mode switch and the invariants stay here.
 * The list has 9 entries: both Mode popups lay them out 5 to a column (chop_modes_fill, modes_thunk.S), as two columns
 * of 4 would put a third off the screen's left edge (research 12-21, emulated).
 * The switch in and out of the two, with bank 2, is bank 2's (chopmode_b2.c chop_mode_b2): a selector not in use keeps
 * its last value (P_WT 0 or below, the Shape in Width's high bits, P_OSC 0), leaving for Sample
 * is stock's own mode change into Sample, a Multisample made one is dissolved by it, and a finished recording onto one
 * drops the mode (clipsel.c).
 * WITHOUT BANK 2 (BBEXTRA.BIN missing, old or damaged) neither engine is there, so JOEBOX 2's pattern for what lives in
 * bank 2: the list shows "---" for the two (chop_register, b2_present() at the app's build), picking one changes nothing
 * (chop_set, b2_live()), and their rows stay registered so a project's values load and save (chop_register).
 */
#include <stdint.h>
#include "chop/chop.h"
#include "osc/osc.h"
#include "wavetable/wt.h"
#include "fx/hicut.h"

void padcol_register(void *table);
void padcol_defaults(void *store);
void name_register(void *table);

#include "core/stock.h"
typedef int (*setting_fn)(const void *store, int param);
typedef void (*set_fn)(void *store, int param, int value);
typedef uint8_t *(*cell_fn)(uint8_t *app, void *ref);
typedef int (*set_param_fn)(uint8_t *app, void *ref, int id, int value, int extra);
typedef int (*popup_fn)(uint8_t *popup, int pos, int a, int b);
typedef int (*pages_fn)(uint8_t *app, void *ref, void *list, int page);
typedef void (*row_add_fn)(void *list, int id, int value);
typedef void (*register_list_fn)(void *table, int param, const char *label, const char *const *names, int count,
                                 const char *xml);
typedef void (*register_num_fn)(void *table, int param, int type, const char *label, int min, int max, const char *xml);
typedef void (*store_add_fn)(void *store, int param, int value);
typedef void (*app_post_fn)(uint8_t *queue, void *msg);
#define fw_setting ((setting_fn)FN(0x08093e9c))
#define fw_set ((set_fn)FN(0x08093ecc))
#define fw_cell ((cell_fn)FN(0x08098d0c))
#define fw_set_param ((set_param_fn)FN(0x0809fa50))
#define fw_popup_value ((popup_fn)FN(0x080bd74e))
#define fw_pages ((pages_fn)FN(0x08098d40))
#define fw_row_add ((row_add_fn)FN(0x080a5038))
#define fw_register_list ((register_list_fn)FN(0x0808c0d8))
#define fw_register_num ((register_num_fn)FN(0x0808c12c))
#define fw_store_add ((store_add_fn)FN(0x08093ef6))
#define fw_app_post ((app_post_fn)FN(0x080b5758))
#define fw_entry ((int (*)(const void *, int, uint16_t *, int32_t *))FN(0x080947ec)) /* store entry i */

#define P_MODE 0x8b
#define P_LAUNCH 0x93 /* Trigger, Gate, Toggle */
#define P_SLICESYNC 0xf4
#define P_STRETCH 0x14c /* stretch.c: Stock, Smooth, Keyframe, Cyclic */
#define STRETCH_CYCLIC 3
#define P_CHOP 0x14d       /* 0 = not ChopShop, 1 = ChopShop with Chop Off, 2.. = the chop type (one store entry: a pad     \
                              store holds 110 since CYBERBOX's Oscillator and a Sample pad is at 110 with the Wavetable's \
                              Unison: full; test_stores.py checks nothing is dropped) */
#define P_CHOP_ROLL 0x161  /* Roll: a row with no store entry (any turn re-rolls; nothing to save) */
#define P_CHOP_TEMPO 0x162 /* Tempo: 1/2, x1, x2 on the detected tempo (10-27: the detector can read a song at half time). \
                              No store entry of its own: kept in P_SEL_BEATS (chop.c), which Slicer pads never read */
#define P_SEL_BEATS 0x15e
int chop_retempo(int q, int old, int new_code); /* chop.c */
/* Wavetable (CYBERBOX, wavetable.c, wt_dsp.c): a Sample pad (0x8b = 0) plus P_WT, so a project stays a plain
   Sample pad on stock. P_WT 1..20 = its table, 0 or below = not Wavetable. Its rows replace the POS page. Free ids (research C:
   registered by no one else, and no engine object acts on them: research 12-21, emulated). */
#define P_WT 0x18b         /* "Wave:" "--" + the 20 tables (the "--" is never stored: the Mode list leaves Wavetable); \
                              0 or below: not Wavetable, -table its kept table (chopmode_b2.c chop_sel_b2) */
#define P_WT_POS 0x192     /* "Position:" 0..1000 (TYPE_PCT): where in the table a note starts */
#define P_WT_SWEEP 0x193   /* "Sweep:" -1000..1000 (TYPE_BIPOLAR): how far it travels over the Decay */
#define P_WT_DECAY 0x163   /* "Decay:" the note's length, 24 steps 0.1 s .. 60 s, then Hold (wt_dsp.c); Oscillator too */
#define P_WT_DETUNE 0x165  /* "Detune:" 0..50 cents: two more oscillators either side, spread left / right; Osc. too */
#define P_WT_UNISON 0x164  /* "Unison:" 3 / 5 / 7 oscillators (0..2; 0 = the sound before the row): Wavetable only */
#define WT_DECAY_DEFAULT 9 /* 4 s */
/* Oscillator (CYBERBOX, src/osc/osc_dsp.c): a Sample pad plus P_OSC, its Shape. Ids registered by no one else (research
   12-21, test_param_ids.py). Like every CYBERBOX setting, given to a pad or a pattern layer only (chop_set). */
#define P_OSC 0x13d       /* "Shape:" "--" + Saw, Square, Triangle, Sine, Noise (the "--" never stored); 0: not an \
                             Oscillator (its kept Shape in Width's bits 7..9, chopmode_b2.c) */
#define P_OSC_WIDTH 0x13e /* "Width:" 5..95 (%, type 1): Square's pulse width */
#define P_OSC_SUB 0x13f   /* "Sub:" 0..1000 (TYPE_PCT): a square an octave down */
#define P_OSC_SYNC 0x140  /* "Sync:" Off, 1.0x .. 8.0x: hard sync's ratio */
#define P_OSC_FM 0x141    /* "FM:" 0..1000 (TYPE_PCT): phase modulation 0..5 rad */
#define P_OSC_RATIO 0x142 /* "FM Ratio:" 0.5, 1, 1.41, 2, 3, 3.5, 4, 5, 6, 7, 8 */
#define MODE_SAMPLE 0
#ifndef OSC_OFF
#define POS_OSC 7 /* the list position of Oscillator, then Wavetable: last, so every other position stays */
#else
#define POS_OSC 99 /* OSC=0 ./build.sh: not in the list (a build before its engine is in) */
#endif
#define POS_WT (POS_OSC == 7 ? 8 : 7)
#define P_LOOPMODE 0x8e
#define P_REVERSE 0x6c
#define P_LOOPFADE 0xfa
#define P_START 0x8f
#define P_LENGTH 0x90
#define P_MULTISAM 0xea
#define P_DEFTEMPLATE 0xdf /* an empty pad (cell type 0x4c) still on stock's template */
#define TYPE_PCT 8
#define TYPE_BIPOLAR 9
#define REGISTRY (*(uint32_t *const *)0x2401f4fcu) /* the settings registry (FUN_0808c0a8 writes it): 0x1c bytes an \
                                                      id, the names at + 8 */
int b2_present(void);                              /* cpu.c: app build only (chop_register) */
int j3_setting(uint32_t id);                       /* j3_xml.c: one of CYBERBOX's own settings */
int b2_live(void);                                 /* cpu.c: the cached verdict, any task */
void chop_rows_register(void *table);              /* chopmode_b2.c (bank 2) */
int chop_rows_page(void *list, const void *cell);   /* cell 0: a page other than 1 */
int chop_mode_b2(uint8_t *app, void *ref, uint8_t *cell, int want, int pos, int extra);
void chop_sel_b2(uint8_t *cell, int want);
#define MODE_SLICER 2
#define POS_CHOP 3 /* the list position of ChopShop */

void chop_request(int q, int op, int unit, int want);
void chop_forget(int q);

/* the stock names (pointers read from the table at 0x080ec87c), ChopShop after Slicer, Oscillator and Wavetable last */
#ifndef WT_OFF
__attribute__((used)) const uint8_t wt_mode_on = 1; /* patches/slice.py: the Mode list's count is 7 + one each */
#endif
#ifndef OSC_OFF
__attribute__((used)) const uint8_t osc_mode_on = 1;
#endif
const char *const chop_mode_names[9] = {
    (const char *)0x080ce7ac,
    (const char *)0x080ce7b4,
    (const char *)0x080ce7bc,
    "ChopShop",
    (const char *)0x080ce7c4,
    (const char *)0x080ce7d0,
    (const char *)0x080ce7d8,
#ifndef OSC_OFF
    "Oscillator",
#endif
    "Wavetable",
};
/* Without bank 2 (chop_register): the same list with "---" for Oscillator and Wavetable, followed by the Color row's
   list (padcolour.c) - one table: the Mode list reads its first 9 (or 8), Color the 21 from j3_none + 9. As in
   JOEBOX 2's own lists (Off, Stock, Plate stay named), only what needs bank 2 reads "---": Color's Auto (the stock
   look) keeps its name */
#define D "---"
const char *const j3_none[7 + 2 + 21] = {
    (const char *)0x080ce7ac,
    (const char *)0x080ce7b4,
    (const char *)0x080ce7bc,
    "ChopShop",
    (const char *)0x080ce7c4,
    (const char *)0x080ce7d0,
    (const char *)0x080ce7d8,
    D,
    D,
    "Auto",
    D,
    D,
    D,
    D,
    D,
    D,
    D,
    D,
    D,
    D,
    D,
    D,
    D,
    D,
    D,
    D,
    D,
    D,
    D,
    D,
};
#undef D
static const char *const type_names[9] = {"--", "Off", "1/4", "1/2", "Beat", "2 Beats", "Bar", "Find", "Random"};
static const char *const tempo_names[3] = {"1/2", "x1", "x2"};
/* the Tempo row's list position <-> the stored code (0 x1 so a fresh pad reads x1, 1 half, 2 double) */
static int tempo_pos(int code) { return code == 1 ? 0 : code == 2 ? 2
                                                                  : 1; }
static int tempo_code(int pos) { return pos == 0 ? 1 : pos == 2 ? 2
                                                                : 0; }

static int is_chop(const void *store)
{
    return store && fw_setting(store, P_MODE) == MODE_SLICER && fw_setting(store, P_CHOP);
}

static int sel(const void *store, int id) /* the selector `id` of a Sample pad's store in use, else 0: the
                                             engine's rule (wt_voice.c), any Shape but 0, a table above 0
                                             (a kept table is 0 or below) */
{
    int v = store && fw_setting(store, P_MODE) == MODE_SAMPLE ? fw_setting(store, id) : 0;
    return id == P_WT && v < 0 ? 0 : v;
}

static void chop_off(void *store) /* neither Oscillator nor Wavetable any more: put away (bank 2),
                                     without bank 2 cleared (a kept table stays) */
{
    if (!store)
        return;
    if (b2_live())
    {
        chop_sel_b2(store, 0);
    }
    else
    {
        fw_set(store, P_OSC, 0);
        if (fw_setting(store, P_WT) > 0)
            fw_set(store, P_WT, 0);
    }
}

static int pos_of(const void *store, int mode) /* stored mode -> list position */
{
    if (mode == MODE_SLICER && is_chop(store))
        return POS_CHOP;
    if (mode == MODE_SAMPLE && sel(store, P_OSC))
        return POS_OSC;
    if (mode == MODE_SAMPLE && sel(store, P_WT))
        return POS_WT;
    return mode >= 3 ? mode + 1 : mode;
}

static int pad_q(const void *ref) /* the app's cell ref -> pad 0..15, -1 = not a pad */
{
    uint16_t id = *(const uint16_t *)((const uint8_t *)ref + 4);
    int row = (id >> 4) & 0xf, col = id & 0xf;
    return row < 4 && col < 4 ? row * 4 + col : -1;
}

static void run_type(int q, int chop) /* P_CHOP -> chop.c: 2..6 Beats units, 7 Find, 8 Random */
{
    int type = chop - 1;
    if (q < 0 || type <= 0)
        return;
    if (type <= 5)
        chop_request(q, CHOP_OP_BEATS, type - 1, 0);
    else
        chop_request(q, type == 6 ? CHOP_OP_FIND : CHOP_OP_RANDOM, 0, 64); /* 64 chops (10-27; 32 since 10-25) */
}

/* LFO 1 (ids 8..0xd) on an EMPTY Oscillator / Wavetable pad. Stock gives an empty pad (cell type 0x4c) none - its LFO
   page reads 0 and keeps nothing (stock's set never adds an id) - and so does this mod on every other empty pad. An
   Oscillator or Wavetable pad with no sample is an empty pad, so it is given LFO 1's six settings at stock's own
   Sample-pad values (FUN_08093f20 case 3): Waveform 0, Rate 100, Sync Rate 0, Depth 1000, Beat Sync 0, Trig 0, when it
   becomes one (chopmode_b2.c chop_mode_b2, the same table there) and when a project gives one back (lfo1_entry, here:
   the loader runs without bank 2 too). lfo1_add: 1 = added (an empty Oscillator / Wavetable pad that had none). */
static const int16_t lfo1[6][2] = {{8, 0}, {9, 100}, {0xb, 1000}, {0xd, 0}, {0xc, 0}, {0xa, 0}};

static int lfo1_add(uint8_t *store)
{
    if (!store || store[8] != 0x4c || !(sel(store, P_OSC) || sel(store, P_WT)))
        return 0;
    const uint16_t *en = *(const uint16_t *const *)(store + 4);
    for (unsigned i = *(const uint16_t *)(store + 10); i--;)
        if (en[i * 4] == 8)
            return 0; /* it has them already */
    for (int i = 0; i < 6; i++)
        fw_store_add(store, lfo1[i][0], lfo1[i][1]);
    return 1;
}

/* ... and an empty pad that leaves the mode drops them again (chop_set, before stock's set re-sends the store): an
   ordinary empty pad holds stock's store, whatever it was before (a no-op on every other pad) */
static void lfo1_drop(uint8_t *store)
{
    if (!store || store[8] != 0x4c)
        return;
    uint32_t *en = *(uint32_t *const *)(store + 4); /* 8-byte entries {u16 id, pad, i32 value} */
    unsigned n = *(const uint16_t *)(store + 10), k = 0;
    for (unsigned i = 0; i < n; i++)
        if ((uint16_t)(en[i * 2] - 8u) > 5u)
        { /* not ids 8..0xd */
            en[k * 2] = en[i * 2];
            en[k * 2 + 1] = en[i * 2 + 1];
            k++;
        }
    *(uint16_t *)(store + 10) = (uint16_t)k;
}

/* the cell loader's walk of a store (bl FUN_080947ec @0x08095a40, FUN_08095910: entry i -> id, value, then the
   <params> attribute of that id's name is applied). At the end of an empty pad's store that the file has just made an
   Oscillator / Wavetable pad, LFO 1's entries are added and the walk goes on through them: the file's lfo* attributes
   land there (savexml writes all six for such a pad: j3_xml.c leaves none out), and the defaults where it has none. */
int lfo1_entry(uint8_t *store, int i, uint16_t *id, int32_t *value)
{
    int r = fw_entry(store, i, id, value);
    if (!r && lfo1_add(store))
        r = fw_entry(store, i, id, value);
    return r;
}

/* The app's set handler for message 0x6e (BL @0x080a1be6): the Mode list positions, and our two rows. */
int chop_set(uint8_t *app, void *ref, int id, int value, int extra)
{
    uint16_t cid = *(const uint16_t *)((const uint8_t *)ref + 4);
    if (j3_setting(id) && (((cid >> 4) & 0xf) > 3 || ((cid >> 8) & 0x1f) > 1))
        return 0; /* CYBERBOX's own settings belong to a pad (layer 0) or a pattern
                     layer (1), rows 0..3. Nothing else is given one: stock's set
                     would post the id to the cell's engine object anyway, and the
                     global cell's (0x40 / 0x140: 0x400 / 0x10400, the transport) acts
                     on 0x181 (the song position), 0x185 and 0x187 */
    if (id == P_MODE)
    {
        uint8_t *cell = fw_cell(app, ref);
        int want_ow = value == POS_OSC ? 1 : value == POS_WT ? 2
                                                             : 0;
        if (!b2_live())
        {
            if (want_ow)
                return 0; /* no engine without bank 2: the pad stays as it is, nothing is
                             cleared or sent (the list shows "---" there: chop_register) */
            chop_off(cell);
        }
        else if (chop_mode_b2(app, ref, cell, want_ow, value, extra))
        {
            return 0; /* Oscillator / Wavetable picked: done in bank 2 (chopmode_b2.c) */
        }
        lfo1_drop(cell); /* an empty pad that is neither holds no LFO 1 */
        int was = is_chop(cell), want = value == POS_CHOP;
        if (cell)
            fw_set(cell, P_CHOP, want ? (was ? fw_setting(cell, P_CHOP) : 1) : 0); /* before stock: its re-send and
                                                                                       redraw already see it */
        int v = want ? MODE_SLICER : value > POS_CHOP ? value - 1
                                                      : value;
        if (cell && want != was)
            fw_set(cell, P_SEL_BEATS, 0); /* the Tempo row's code (ChopShop) / the Clip selection's Beats:
                                             each mode's meaning stays its own */
        int r = fw_set_param(app, ref, id, v, extra);
        if (want && !was)
        { /* entering ChopShop: its defaults, through stock's own path */
            fw_set_param(app, ref, P_LAUNCH, 1, extra);
            fw_set_param(app, ref, P_SLICESYNC, 1, extra);
            fw_set_param(app, ref, P_STRETCH, STRETCH_CYCLIC, extra);
        }
        return r;
    }
    if (id == P_CHOP_TEMPO)
    { /* store the code, then chop again at the corrected tempo */
        uint8_t *cell = fw_cell(app, ref);
        int r = fw_set_param(app, ref, id, value, extra);
        if (is_chop(cell))
        {
            int old = fw_setting(cell, P_SEL_BEATS), now = tempo_code(value), chop = fw_setting(cell, P_CHOP);
            fw_set(cell, P_SEL_BEATS, now);
            if (now != old && chop >= 2 && !chop_retempo(pad_q(ref), old, now))
                run_type(pad_q(ref), chop); /* no detection to reuse: detect, which reads the new code */
        }
        return r;
    }
    if ((id == P_CHOP || id == P_WT || id == P_OSC) && value < 1)
        value = 1; /* the Chop / Wave / Shape rows never leave their mode: the Mode
                      list does */
    int r = fw_set_param(app, ref, id, value, extra);
    if (id == P_CHOP || id == P_CHOP_ROLL)
    {
        uint8_t *cell = fw_cell(app, ref);
        if (is_chop(cell))
            run_type(pad_q(ref), fw_setting(cell, P_CHOP));
    }
    return r;
}

/* the Mode popups' highlight: Waveform screen (BL @0x080a5a5a) and the pad view (BL @0x080b8aa2) */
int chop_show_wave(uint8_t *popup, int mode, int a, int b)
{
    return fw_popup_value(popup, pos_of(popup - 0x23fc + 0x2370, mode), a, b);
}

int chop_show_pad(uint8_t *popup, int mode, int a, int b)
{
    return fw_popup_value(popup, pos_of(popup - 0xe3bc + 0x7d8, mode), a, b);
}

/* A row list (FUN_080a5038): u32 count, then 12-byte entries. Move the last k entries to the front, in order. */
static void rows_to_front(uint32_t *list, unsigned k)
{
    unsigned n = list[0];
    if (k == 0 || k >= n)
        return;
    uint32_t *e = list + 1;
    for (unsigned t = 0; t < k; t++)
    { /* k rotations by one entry: k is 2, n <= 47 */
        uint32_t a = e[(n - 1) * 3], b = e[(n - 1) * 3 + 1], c = e[(n - 1) * 3 + 2];
        for (unsigned i = n - 1; i > 0; i--)
        {
            e[i * 3] = e[(i - 1) * 3];
            e[i * 3 + 1] = e[(i - 1) * 3 + 1];
            e[i * 3 + 2] = e[(i - 1) * 3 + 2];
        }
        e[0] = a;
        e[1] = b;
        e[2] = c;
    }
}

/* the pad view's page builder (BL @0x080b8956): ChopShop's POS page gets Chop and Roll, at the TOP. Also the Tools
   view's (BL @0x080c523a, 2.6): its address 0x40 gives fw_cell's dummy cell, which counts as no cell, so without
   bank 2 the page is stock's whatever the dummy holds; with bank 2 chop_rows_page sees every page, a cell only on a
   pad's page 1 (0 elsewhere: the Tools Main page gets Monitoring there, monitor.c) */
int chop_pages(uint8_t *app, void *ref, void *list, int page)
{
    int r = fw_pages(app, ref, list, page);
    uint8_t *cell = fw_cell(app, ref);
    if (page != 1 || ((uint32_t)(cell - app) >> 8) == 0x8cu)
        cell = 0;    /* another page, or fw_cell's dummy (app + 0x8cf8, for an address outside the pads: the Tools
                        view's; the only cell fw_cell gives in app + 0x8c00..0x8cff, a pad starts at app + 0x1840 ..
                        0x1bd0): no cell for chop_rows_page, and is_chop(0) is 0 */
    if (r && b2_live() && chop_rows_page(list, cell))
        return r; /* Oscillator / Wavetable: its own POS page (chopmode_b2.c) */
    if (r && is_chop(cell))
    {
        unsigned before = *(uint32_t *)list;
        fw_row_add(list, P_CHOP, fw_setting(cell, P_CHOP));
        fw_row_add(list, P_CHOP_ROLL, 50); /* mid-range: a 0..99 knob stops re-rolling at its ends, and
                                              every chop's rebuild (0x66) puts it back here */
        fw_row_add(list, P_CHOP_TEMPO, tempo_pos(fw_setting(cell, P_SEL_BEATS)));
        rows_to_front(list, *(uint32_t *)list - before); /* the list is full at 47: then fewer (or none) were added */
    }
    return r;
}

/* The pad view's per-frame tick (its vtable slot 0, 0x080f1284; Waveform's twin is sel_view_tick): on the POS page,
   the Roll row shows chop_roll_text. The text setter only marks the row dirty when the text changes, so this costs a
   row lookup a frame (research 10-26: rows at view + 0xd50, knob widget at row + 0x38, value text at + 0x9c). */
#define fw_row_find ((int (*)(uint8_t *, unsigned, uint8_t **))FN(0x080b9d8a))
#define fw_view_tick ((void (*)(uint8_t *, void *))FN(0x080b9590))
#define fw_text_set ((void (*)(void *, const char *))FN(0x080c3b98))
#define VIEW_ROWS 0xd50
#define VIEW_PAGE 0xf6cc
#define VIEW_REF 0xd810
#define ROW_KNOB 0x38
#define KNOB_TEXT 0x9c

void chop_view_tick(uint8_t *view, void *flags)
{
    uint8_t *row;
    if (*(int32_t *)(view + VIEW_PAGE) == 1 && fw_row_find(view + VIEW_ROWS, P_CHOP_ROLL, &row) && row)
    {
        char buf[16];
        fw_text_set(row + ROW_KNOB + KNOB_TEXT, chop_roll_text(pad_q(view + VIEW_REF), buf));
    }
    fw_view_tick(view, flags);
}

/* a fresh WAV header sets the pad's mode from the file (BL @0x0809dd28): a ChopShop pad stays ChopShop */
void chop_header_mode(void *cell, int id, int mode)
{
    if (sel(cell, P_OSC) || sel(cell, P_WT))
        mode = MODE_SAMPLE; /* a WAV loaded onto an Oscillator / Wavetable pad: it stays one */
    if (fw_setting(cell, P_CHOP))
    {
        if (fw_setting(cell, P_MODE) == MODE_SLICER)
            mode = MODE_SLICER;
        else
            fw_set(cell, P_CHOP, 0); /* a stale flag (the pad was changed without the reset): drop it */
    }
    fw_set(cell, id, mode);
}

/* ... and its closing 0x66 post (BL @0x0809def2): a ChopShop pad with a Chop type chops the new sample */
void chop_header_post(uint8_t *queue, void *msg)
{
    fw_app_post(queue, msg);
    uint16_t id = *(const uint16_t *)((const uint8_t *)msg + 8);
    struct
    {
        uint32_t tag;
        uint16_t pad, r;
    } ref = {0x080eaf38u, id, 0};
    uint8_t *cell = fw_cell((uint8_t *)0x24020088u, &ref);
    if (is_chop(cell) && pad_q(&ref) >= 0)
    {
        chop_forget(pad_q(&ref));
        run_type(pad_q(&ref), fw_setting(cell, P_CHOP));
    }
}

/* clipsel.c sel_reset_cell, after every stock mode reset: the flag only lives on a Slicer */
void chop_invariant(void *store)
{
    if (store && fw_setting(store, P_MODE) != MODE_SLICER)
        fw_set(store, P_CHOP, 0);
    if (store && (fw_setting(store, P_MODE) != MODE_SAMPLE || fw_setting(store, P_MULTISAM)))
        chop_off(store); /* ... and Wavetable / Oscillator only on a plain Sample pad */
}

/* Without bank 2, Wavetable's and Oscillator's rows: registered all the same, so a project's values load and save (the
   loader sets a registered id's value as it is, FUN_08095910 -> fw_set, and savexml writes it; an id with no name is
   dropped by both, which lost them for good before). They are on no page then (chop_pages: b2_live, which cannot say
   yes in a boot that found no bank 2 while the app was built: the card loader resets after it writes one), so they
   are plain numbers labelled "---", over their list's range or their own: no name list of theirs in bank 1.
   {id, type, min, max}, the xml names in order in none_xml (bank 2's, chopmode_b2.c; test_wavetable.py holds the two
   registrations to each other). The reverb's High Cut is the 13th, for the same reason (fx2_room.c hicut_register; off
   its pages without bank 2: munchi_list, fxout_list). */
static const struct
{
    uint16_t id;
    uint8_t type;
    int16_t min, max;
} none_rows[13] = {
    {P_WT, 1, 0, WT_TABLES},
    {P_WT_POS, TYPE_PCT, 0, 1000},
    {P_WT_SWEEP, TYPE_BIPOLAR, -1000, 1000},
    {P_WT_DECAY, 1, 0, WT_DECAY_STEPS},
    {P_WT_DETUNE, 1, 0, 50},
    {P_WT_UNISON, 1, 0, 2},
    {P_OSC, 1, 0, OSC_SHAPES},
    {P_OSC_WIDTH, 1, 5, 95},
    {P_OSC_SUB, TYPE_PCT, 0, 1000},
    {P_OSC_SYNC, 1, 0, OSC_SYNC_STEPS - 1},
    {P_OSC_FM, TYPE_PCT, 0, 1000},
    {P_OSC_RATIO, 1, 0, OSC_FM_RATIOS - 1},
    {P_HICUT, 1, 0, HICUT_OFF},
};
static const char none_xml[] = "wtwave\0wtpos\0wtsweep\0wtdecay\0wtdetune\0wtunison\0oscshape\0oscwidth\0oscsub\0"
                               "oscsync\0oscfm\0oscfmratio\0fxouthicut";

void chop_register(void *table)
{
    fw_register_list(table, P_CHOP, "Chop:", type_names, 9, "chopshop");
    fw_register_num(table, P_CHOP_ROLL, 1, "Roll:", 0, 99, "choproll");
    fw_register_list(table, P_CHOP_TEMPO, "Tempo:", tempo_names, 3, "choptempo");
    if (b2_present())
    {
        chop_rows_register(table); /* Wavetable's and Oscillator's rows: their names are in bank 2
                                      with the engines (chopmode_b2.c) */
    }
    else
    {
        const char *xml = none_xml;
        for (unsigned k = 0; k < 13; k++)
        {
            fw_register_num(table, none_rows[k].id, none_rows[k].type, j3_none[7], none_rows[k].min, none_rows[k].max,
                            xml);
            while (*xml++)
                ;
        }
        uint32_t *reg = REGISTRY; /* the Mode list (stock's registration, before this one): "---"
                                     for Oscillator and Wavetable */
        if (reg)
            reg[P_MODE * 7 + 2] = (uint32_t)j3_none;
    }
    padcol_register(table); /* padcolour.c: "Color:" on pads and sequences */
    name_register(table);   /* name.c: the names' three words */
}

/* Every pad cell's first values (both cell types: a pad with a sample and an empty one). j3_xml.c's table holds the
   same values: test_savexml.py checks the two agree. NEVER change one without writing it explicitly (j3_xml.c). */
static const int16_t defaults[13][2] = {
    {P_CHOP, 0}, /* not ChopShop */
    {P_WT, 0},
    {P_WT_POS, 0},
    {P_WT_SWEEP, 1000}, /* Wavetable off; the table's start, travelling all the way, */
    {P_WT_DECAY, WT_DECAY_DEFAULT},
    {P_WT_DETUNE, 0}, /* a 4 s note, one oscillator (both modes' Decay / Detune) */
    {P_OSC, 0},
    {P_OSC_WIDTH, 50},
    {P_OSC_SUB, 0}, /* Oscillator off; a square, no sub, */
    {P_OSC_SYNC, 0},
    {P_OSC_FM, 0},
    {P_OSC_RATIO, 1}, /* no sync, no FM, its ratio 1 */
    {P_WT_UNISON, 0}, /* Wavetable: 3 oscillators (with Detune) */
};

void chop_defaults(void *store)
{
    for (unsigned i = 0; i < 13; i++)
        fw_store_add(store, defaults[i][0], defaults[i][1]);
    padcol_defaults(store); /* padcolour.c: Color + the name (name.c) */
}
