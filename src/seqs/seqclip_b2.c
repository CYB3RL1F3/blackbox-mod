/*
 * The Sequence Grid's clipboard, the bank-2 half (see seqclip.c). Original 1010music Blackbox, firmware 3.1.9.
 * Leaf code: calls only stock, at fixed addresses (no cave calls, no memset / memcpy). State: struct sc in the J3 block
 * (zeroed every boot), handed in by the bank-1 stubs.
 * The work is stock's own: the store copy FUN_08094bb2 (every setting of a layer, the notes with it), the UNDO snapshot
 * FUN_08098254 and the grid's CLR FUN_0809843c, fresh note ids FUN_08063c58 (as stock's Copy Seq gives its clip), the
 * engine sync per layer FUN_080985a0 (as the UNDO restore does), the GUI's cell refresh 0x66.
 * THE FIRST PAGE (2.8; as it is now: 2.11) is SAVE, LOAD, UNDO, OFF, top to bottom; stock's is a blank button of id 0, UNDO,
 * CLR, OFF. CLR is on the clipboard's page alone. LOAD has the blank one's id, which stock's notify and the app do nothing
 * with; its release opens the browser on the .seq and .seqgrp files for the selected cell (saveload_ui.c slu_seq_browser).
 * SAVE: the grid as one file (slu_grp_save). sc_load_label puts them there for the first showing, before any page turn.
 * THE FOURTH (2.11) is COLOR, the selected sequence's (colmenu.c), at the height the Pads page has it.
 */
#include <stdint.h>
#include "core/j3.h"
#include "wavetable/wt_voice.h"
#include "files/saveload.h"

#define FN(addr) ((addr) | 1u)
#define APP      ((uint8_t *)0x24020088u)

typedef void (*label_fn)(void *widget, const char *text);
typedef void (*select_fn)(void *button, int on);
typedef void (*post_fn)(void *to, void *msg);
typedef int (*child_fn)(uint8_t *view, const uint16_t *msg);
typedef void (*hide_fn)(void *widget, int hidden);
typedef uint8_t *(*cell_fn)(uint8_t *app, const void *ref, unsigned layer);
typedef uint32_t (*get_fn)(const void *store, unsigned id);
typedef void (*set_fn)(void *store, unsigned id, uint32_t value);
typedef void (*app_ref_fn)(uint8_t *app, const void *ref);
typedef void (*copy_fn)(void *dst, const void *src);
typedef void (*sync_fn)(uint8_t *app, const void *ref, unsigned layer);
typedef void (*renum_fn)(void *list, void *counter, int all);
typedef void (*one_fn)(void *obj);
typedef void (*list_init_fn)(void *list, void *pool, int zero);
typedef void (*defaults_fn)(void *store, const uint8_t *type);
typedef void (*alloc_fn)(void *store, unsigned cap);

#define fw_label      ((label_fn)FN(0x080a3dec))
#define fw_select     ((select_fn)FN(0x080a3e00))
#define fw_post       ((post_fn)FN(0x080aed14))       /* view -> parents (-> app dispatch) */
#define fw_grid_child ((child_fn)FN(0x080b4dec))
#define fw_cell       ((cell_fn)FN(0x08097ce8))
#define fw_get        ((get_fn)FN(0x08093e9c))
#define fw_set        ((set_fn)FN(0x08093ecc))
#define fw_snapshot   ((app_ref_fn)FN(0x08098254))    /* 4 layers -> UNDO (app+0xe868), id -> app+0xe91c */
#define fw_grid_clr   ((app_ref_fn)FN(0x0809843c))    /* the grid's CLR (msg 0x26): snapshot, notes of 4 layers, 0x66, dirty */
#define fw_store_copy ((copy_fn)FN(0x08094bb2))
#define fw_sync       ((sync_fn)FN(0x080985a0))
#define fw_renum      ((renum_fn)FN(0x08063c58))
#define fw_gui_post   ((post_fn)FN(0x080b5758))       /* app -> GUI queue (app+0x30) */
#define fw_store_ctor ((one_fn)FN(0x08093e30))
#define fw_list_ctor  ((one_fn)FN(0x08063aec))
#define fw_list_init  ((list_init_fn)FN(0x08063afc))
#define fw_defaults   ((defaults_fn)FN(0x08094a1c))
#define fw_store_alloc ((alloc_fn)FN(0x08093e6a))  /* the store's entries, once: later calls only clear it */
#define fw_list_clear ((one_fn)FN(0x08063cc0))

#define TAG        0x080cfba4u
#define REF_VT     0x080eaf38u
#define STORE_VT   0x080eeaa8u
#define LAYER      0x2c
#define G_VIEW     0x39f90          /* the Sequence Grid's view in the GUI object */
#define G_SEL      0x1a90
#define G_POS      0x1aec
#define G_SHOWN    0x1af8
#define G_PANEL0   0x3d5c
#define G_PANEL1   0x4010
#define ID_CUT     0x1f5
#define ID_COPY    0x1f6
#define ID_PSTE    0x1f7
#define ID_GRIDCLR 0x26
#define ID_GSAVE   0x7ec            /* SAVE and COLOR (as grp_ui.c's), the fourth page's three blank buttons */
#define ID_BLANK   0x7ed
#define ID_COLOR   0x7ee
#define ID_BLANK2  0x7f2            /* (0x7ef .. 0x7f1: saveload_ui.c's) */
#define ID_BLANK3  0x7f3
#define COLOURS    3                /* that page's position */
#define UNDO_MARK  (*(uint32_t *)(APP + 0xe888u))        /* seqfile.h: what stock's UNDO copy holds */
#define MARK_OURS  0x5e910001u
#define MARK_NONE  0x5e910006u     /* ... nothing of this project */
#define SCREEN_GRID 0x2c
#define PERM_LOW   (*(volatile uint32_t *)0x2400008cu)   /* permanent allocator, bump up */
#define HEAP_TOP   (*(volatile uint32_t *)0x24000088u)   /* heap, bump down */
#define BUILD_BYTES 8448u                                /* 4 stores' entries + handles, an upper bound: 7,744 B
                                                            emulated with 96 entries a store (build() below, as every
                                                            layer store: patches/duck.py), 8,192 when they had the pads'
                                                            110 entries (verify-stockclip v7), test_seqclip.py */
#define ROOM_MIN   (BUILD_BYTES + 0x10000u)     /* the allocator must not hang now; the 64 KB margin the Wavetable's
                                                   blocks leave too (file commands get those back before they run) */
#define SEQMODE_TAG (*(volatile uint32_t *)0x388006f4u)  /* seqmode.c S->tag */

struct sc {
    uint8_t st[4][LAYER];      /* the clipboard: 4 layer stores (type 0x47), built on the first COPY / CUT */
    uint8_t built, full;
    uint8_t held, moved;       /* per button of panel 0x3d5c (bit k = tab[k]): pressed and not yet released; and its
                                  label changed (page 0 <-> page 2) while it was held */
    uint16_t src, press;       /* the source cell; the panel id seen on the last press (0 = none), | 0x8000 */
};
_Static_assert(J3_SEQCLIP + sizeof(struct sc) <= J3_GRPBTN, "the clipboard outgrew its room in the J3 block");

struct ref { uint32_t vt; uint16_t id, _r; };
struct msg { uint16_t id, _r0; uint32_t tag; uint16_t cell, _r1; uint32_t a, b, c; };

static void mk(struct msg *m, unsigned id, unsigned cell, unsigned a)
{
    m->id = (uint16_t)id; m->_r0 = 0; m->tag = TAG; m->cell = (uint16_t)cell; m->_r1 = 0;
    m->a = a; m->b = 0; m->c = 0;
}

static int build(struct sc *c)
{
    if (c->built)
        return 1;
    if (HEAP_TOP - PERM_LOW < ROOM_MIN)            /* the allocator never fails: it hangs. Refuse instead. */
        return 0;
    if (*(const volatile uint8_t *)((uint8_t *)c - J3_SEQCLIP + J3_WT + WTA_HEAP))
        return 0;                                  /* a file command that uses the heap is under way (wt_voice.c's
                                                      hold, struct wt_heap's first byte): no permanent memory taken
                                                      while it may still need all of it; the next press does it */
    for (int l = 0; l < 4; l++) {
        uint8_t *s = c->st[l];
        uint8_t type = 0x47;
        fw_store_ctor(s);                            /* as the app ctor @0x08097696..0x080976a6 */
        *(uint32_t *)(s + 0x10) = 0;
        *(uint16_t *)(s + 0x14) = 0;
        *(uint32_t *)s = STORE_VT;
        fw_list_ctor(s + 0x18);
        fw_list_init(s + 0x18, APP + 0xe978, 0);     /* as the app init @0x0809a1ee..0x0809a212, pool shared with UNDO */
        fw_store_alloc(s, 96);                       /* 96 entries, as every layer store (patches/duck.py): a layer
                                                        holds 15, and a store this size is never raw-copied from a pad's */
        fw_defaults(s, &type);                       /* the 0x90 table (FUN_080949e4) + 0x47 defaults */
        fw_list_clear(s + 0x18);
    }
    c->built = 1;
    return 1;
}

static void copy(struct sc *c, const struct ref *r)
{
    if (!build(c))
        return;
    for (unsigned l = 0; l < 4; l++)
        fw_store_copy(c->st[l], fw_cell(APP, r, l));
    c->src = r->id;
    c->full = 1;
}

static void paste(struct sc *c, const struct ref *r)
{
    if (!c->full)
        return;
    uint8_t *l0 = fw_cell(APP, r, 0);
    uint32_t playing = fw_get(l0, 0xbe);             /* the destination keeps its own play state */
    fw_snapshot(APP, r);                             /* UNDO -> the destination's previous content */
    for (unsigned l = 0; l < 4; l++) {
        uint8_t *d = fw_cell(APP, r, l);
        fw_store_copy(d, c->st[l]);
        fw_renum(d + 0x18, APP + 0xe808, 1);         /* fresh note ids, as stock Copy Seq gives its clip */
    }
    fw_set(l0, 0xbe, playing);
    for (unsigned l = 0; l < 4; l++)
        fw_sync(APP, r, l);                          /* as the UNDO restore FUN_080988d4 */
    struct msg m;
    mk(&m, 0x66, r->id, 0);
    fw_gui_post(APP + 0x30, &m);
    APP[0x8cc4] = 1;                                 /* project changed */
    *(volatile uint32_t *)(void *)(APP + 0xeaa0) = 10u;   /* the song's sections last as long as their longest pattern: stock works
                                                        them out anew ten frames from here (seqfile.h SONG_LATER) */
    SEQMODE_TAG = 0;                                 /* the UNDO buffer no longer holds what a mode switch cleared */
}

static void cut(struct sc *c, const struct ref *r)
{
    copy(c, r);
    if (!c->full || c->src != r->id)
        return;
    fw_grid_clr(APP, r);                             /* snapshot (UNDO -> the source), notes of 4 patterns, 0x66, dirty */
    uint8_t *l0 = fw_cell(APP, r, 0);
    static const uint16_t ident[4] = {0x181, 0x185, 0x187, 0x18a};   /* colour Auto, name none: they moved */
    for (unsigned k = 0; k < 4; k++)
        fw_set(l0, ident[k], 0);
}

static void light(uint8_t *view, const struct sc *c)
{
    fw_select(view + G_PANEL0 + 0x174, view[G_SHOWN] == 2 && c->full);
}

/* per button, top to bottom: offset in panel 0x3d5c, then the text and the id on page 0, 2 and 3 (stock's strings
   0x080cxxxx; below 4: ours) */
static const uint16_t tab[4][7] = {
    {0x214, 1, ID_GSAVE, 0xf71c, ID_CUT, 2, ID_BLANK},
    {0x0d4, 0, 0, 0xf720, ID_COPY, 2, ID_BLANK2},
    {0x174, 0xf734, 0x11e, 0xf728, ID_PSTE, 2, ID_BLANK3},
    {0x034, 0xf600, 0x11f, 0xf730, ID_GRIDCLR, 3, ID_COLOR},
};

static const char *const ours[4] = {"LOAD", "SAVE", "", "COLOR"};

/* the page shown is already stored (view+0x1af8); stock's show / hide runs after this */
void sc_relabel_b2(uint8_t *view, uint8_t *clip)
{
    struct sc *c = (struct sc *)clip;
    int pos = view[G_SHOWN];
    uint8_t *p0 = view + G_PANEL0;
    if (pos != 1)
        for (int k = 0; k < 4; k++) {
            const uint16_t *t = tab[k] + (pos ? pos * 2 - 1 : 1);
            uint32_t *id = (uint32_t *)(p0 + tab[k][0] + 0x14);
            if (*id != t[1] && (c->held & (1u << k)))
                c->moved |= (uint8_t)(1u << k);       /* held through a relabel: its release is not what it shows */
            fw_label(p0 + tab[k][0], t[0] > 3u ? (const char *)(0x080c0000u + t[0]) : ours[t[0]]);
            *id = t[1];
        }
    light(view, c);
}

uint8_t *j3_block_b2(void);                          /* padshape.c */

/* the first page as the grid first shows it (saveload_ui.c slu_install, once, the J3 block there): stock made its own */
void sc_load_label(uint8_t *gui)
{
    sc_relabel_b2(gui + G_VIEW, j3_block_b2() + J3_SEQCLIP);
    if (UNDO_MARK < MARK_OURS)
        UNDO_MARK = MARK_NONE;                       /* stock's boot leaves an empty sequence 1 there */
}

static int panel_id(unsigned id)
{
    return id == 0 || id == 0x11e || id == 0x11f || id == ID_GRIDCLR || (id >= ID_CUT && id <= ID_PSTE)
           || (id >= ID_GSAVE && id <= ID_BLANK3);
}

/* the bit of the panel-0x3d5c button that now carries this id (each page's four ids differ), 0 if none does */
static unsigned slot_bit(const uint8_t *view, unsigned id)
{
    for (int k = 0; k < 4; k++)
        if (*(const uint32_t *)(view + G_PANEL0 + tab[k][0] + 0x14) == id)
            return 1u << k;
    return 0;
}

/*
 * The panel's buttons. Stock's ids (LOAD 0, UNDO 0x11e, OFF 0x11f, CLR 0x26) go to stock's child notify on press and
 * on release, as on JOEBOX 2 and stock, whatever the order of the touches (two at once, a release with no press of its
 * own). The press / release pairing applies only to the clipboard's ids (0x1f5..0x1f7), to SAVE and to a button whose
 * label changed while it was held (a knob turn between pages 0, 2 and 3): its release acts only if it is the release of the
 * last press, as that same id; else it does nothing (a CLR held while turning to page 0 is not an OFF on release).
 * LOAD goes to stock as ever (its id is nobody's there); what it does here asks for the same pairing.
 */
int sc_child_b2(uint8_t *view, const uint16_t *msg, uint8_t *clip)
{
    struct sc *c = (struct sc *)clip;
    unsigned type = msg[0], id = msg[6];
    if (type == 3 && view[G_SHOWN] >= 2) {           /* pages 2, 3: a tap selects, it does not start / stop */
        struct msg m;
        mk(&m, 0xfc, (msg[4] & ~0x1f00u) | 0x100, 0);
        fw_post(view, &m);
        return 0;
    }
    if ((type != 1 && type != 2) || !panel_id(id))
        return fw_grid_child(view, msg);
    unsigned bit = slot_bit(view, id);
    if (type == 1) {                                 /* remember what was pressed: a page turn while held relabels it */
        c->held |= (uint8_t)bit;
        c->moved &= (uint8_t)~bit;
        c->press = (uint16_t)(id | 0x8000);
        return id >= ID_CUT ? 0 : fw_grid_child(view, msg);
    }
    int same = c->press == (id | 0x8000), moved = c->moved & bit;
    c->press = 0;
    c->held &= (uint8_t)~bit;
    c->moved &= (uint8_t)~bit;
    if (id == 0x11e && (!moved || same) && (UNDO_MARK == MARK_NONE || sg_undo() || sf_undo()))
        return 0;                                    /* UNDO of a .seqgrp, of a .seq load: seqgrp.c, seqfile.c */
    unsigned sel = (*(uint16_t *)(view + G_SEL) & ~0x1f00u) | 0x100;
    int one = (sel >> 4 & 0xf) < 4 && (sel & 0xf) < 4;
    if (id < ID_CUT && !moved) {
        int r = fw_grid_child(view, msg);            /* a stock button as it was pressed: stock's release */
        if (!id && bit && same && !view[G_SHOWN] && one && APP[0x8ca4] == SCREEN_GRID)
            slu_seq_browser(view, sel);
        return r;
    }
    if (!same)
        return 0;                                    /* released as another button than pressed: nothing */
    if (id < ID_CUT)
        return fw_grid_child(view, msg);
    if (id >= ID_GSAVE) {                            /* (the page turned to A - D hides them as they are) */
        if (id == ID_GSAVE && !view[G_SHOWN] && APP[0x8ca4] == SCREEN_GRID)
            slu_grp_save(view, SL_GRID(SL_K_SEQS));
        else if (id == ID_COLOR && view[G_SHOWN] == COLOURS && one && APP[0x8ca4] == SCREEN_GRID)
            slu_color(view, sel);
        return 0;
    }
    if (((sel >> 4) & 0xf) > 3 || (sel & 0xf) > 4 || APP[0x8ca4] != SCREEN_GRID)
        return 0;                                    /* never a cell the stock getter maps to its dummy store */
    struct ref r = {REF_VT, (uint16_t)sel, 0};
    if (id == ID_COPY)
        copy(c, &r);
    else if (id == ID_CUT)
        cut(c, &r);
    else
        paste(c, &r);
    light(view, c);
    return 0;
}
