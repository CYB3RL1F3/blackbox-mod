/*
 * The MOD page's SEQ rows and the SEQ source's name in preset.xml. Original 1010music Blackbox, firmware 3.1.9.
 * Flash bank 2: everything here runs only with bank 2 live (theme.c's frame hook through wavetable_b2.c, the MOD view's
 * vtable this installs, rename_thunk.S's two stubs); without it the page, the writer and the loader are stock's.
 *
 * THE PAGE (stock's MOD page, screen 0x13, view GUI + 0x83f58, vtable 0x080f0fec: notify + 0x30 FUN_080b76f8, message
 * handler + 0x34 FUN_080b7878). Stock builds a list of two rows a slot, Source (0x53; 0x54 on delay / reverb) and
 * Amount (0x52), with its own list calls (FUN_080a4f9c / FUN_080a5038 / FUN_080b9dc6), and the notify takes a row's slot
 * as row / 2. A slot whose Source is SEQ (code 0x4000 | glide << 5 | seq, stepmod.h) gets two more rows after Source:
 *   Seq:   None, then only the sequences in MOD now (by number, stepmod.h's mask). A saved sequence that is not in MOD
 *          shows None; the code keeps its number (the link returns when it is MOD again).
 *   Glide: 0.00 s .. 1.00 s in 0.05 s, only while Seq is not None.
 * Both are registry list ids (P_MODSEQ / P_MODGLIDE, written here: label, names, count; no settings store entry). The
 * view's vtable is a copy of stock's with both slots ours, put in place by the frame hook (as fxsend.c does the FX
 * grid's). After stock's refresh (0x66 / 0x67) the list is built again with stock's calls, the selected row kept; the
 * frame hook does it as well when the Seq names change (a sequence's mode changed) or a refresh it did not see (fxsend.c
 * calls stock's handler directly) left stock's rows. The notify hands stock the row stock's own list would have had
 * (2 x slot, + 1 for Amount), so Source, Amount and Learn act on the right slot; Seq / Glide write the slot's code and
 * then post stock's own set message (0x71) with an id stock leaves alone, which writes the slot back as it is, tells the
 * engine, refreshes the page and marks the project changed. Picking SEQ again on a SEQ slot keeps its Seq and Glide.
 *
 * LIVE REC (liverec.h, liverec_ui.c). On a pad's page (its parameters and its FX 1-4 sends) the Source list has 18 rows,
 * "LIVE REC" at LR_ROW, right after MOD SEQ (liverec_ui.c points registry list 0x53 at an 18-name copy there); bank 1's
 * rows from LR_ROW on show one row lower. So on such a page a code's row is its index in stock's table, + 1 from LR_ROW
 * on (src_find). Our list is made so. Stock's refresh builds its rows with its own index: it builds them with bank 1's
 * names (src_names), so their texts are right, and src_fix then points them at the 18 names and puts the values
 * above LR_ROW one lower, leaving each row as stock's build with the 18 names would have (no text made twice). A pick
 * of a row above LR_ROW reaches stock's notify one lower (stock_notify). The pick of LR_ROW never reaches stock (stock's
 * index -> code table has 17 entries): the notify writes the slot's code LR_CODE_PEND (LR_CODE_PEND0 with Amount 100 %
 * if it was 0, as 2.6's pick set it) and reserves the slot's lane (liverec_eng.c lr_soft: none in use, no take armed;
 * the REC press binds it in the block the take starts), then posts stock's set message (0x71) as Seq / Glide do. Another
 * Source picked on an LREC slot (the encoder turned on through LIVE REC) lets its lane or reservation go at once
 * (lr_unsoft) and puts back an Amount the LIVE REC pick set from 0 while no take was recorded on it (lr_restore0):
 * nothing is left behind. LIVE REC picked again keeps the slot (its take). preset.xml names a slot still waiting for its
 * REC press src="lv." (liverec_xml.c; 2.6 reads it as an empty take).
 * Under an LREC slot's Source a Take row (a registry list per slot, P_TAKE_IDS): the take's state (Empty / Armed / Rec /
 * 1 loop / 2 loops / a free take's length "12.4 s" / No lane), and "Clear", which empties the take (lr_clear) and shows
 * the state again. The list is
 * built again when a shown slot's state changes. Any other page (a sequence's, where LIVE REC could not play) lists
 * bank 1's 17, in their order. The names and the count go into the registry before each refresh builds the rows
 * (src_count; fxsend.c's own refresh too, whose rows src_fix sets in the same frame): stock's list widget keeps what it
 * saw then. A slot's Take row and its Clear are its own lane's only: a pasted pad's
 * copy of another slot's code (before liverec_eng.c gives it a lane of its own) reads "No lane".
 *
 * The Pad row (2.7, duckpad.h). A slot whose Source is EXP1 / EXP2 / PUMP / LINR gets a "Pad:" row after Source
 * (registry list P_MODPAD, 1 .. 16): the pad whose voice starts trigger that slot's envelope. Pad 1 is stock's own
 * code (0x12 .. 0xf), so a slot from before shows Pad 1; pads 2..16 are the codes duckpad.h gives (seqsrc.c gives each
 * its own envelope). Turning it acts as Seq / Glide do (the slot's code, then stock's set message); Learn on it is the
 * Source row's, as on Seq / Glide; picking another duck shape on Source keeps the pad (the same shape again: nothing).
 * Not on the FX 1-4 sends' pages (a send has no use for EXP: nothing there reads it), nor on delay / reverb (their
 * list has no EXP).
 *
 * PRESET.XML. savexml.c names a slot's source through sx_src_name: a SEQ code is written src="seq<N>g<G>", EXP / PUMP /
 * LINR on pad 2..16 stock's name + "p<N>" (mod4p6: EXP1 on pad 6); every other code stock's name. The loader's two
 * <modsource> readers (0x08095b9a / 0x0809632c) turn a name into a code through sx_src_code: "seq<N>g<G>" (N 0..16,
 * G 0..20) and "mod<k>p<N>" (k 1..4, N 1..16; p1 is stock's own code) back into the code, every other name as stock.
 * A sequence's mode and its steps are settings and events, saved and loaded by stock's own paths.
 */
#include <stdint.h>
#include "j3.h"
#include "padshape.h"
#include "stepmod.h"
#include "liverec.h"
#include "duckpad.h"
#include "page2.h"
#include "padfx.h"                 /* P_REVERSE */
#include "slicedir.h"

/* the MOD page's two rows: registry list ids, written here (no settings store entry). Free in stock and in ours below
   the registry's 0x1f4 ids (test_param_ids.py); solo.c's buttons use the same numbers, as widget ids only */
#define P_MODSEQ 0x1f2u
#define P_MODGLIDE 0x1f3u
/* the Take rows (LREC), one registry list per slot: free in stock and in ours (test_liverec_ui.py; 0x1c2..0x1c6 are the
   Gate's) */
#define P_TAKE_IDS 0x102u, 0x103u, 0x105u
static const uint16_t take_id[3] = {P_TAKE_IDS};
/* the Pad row (2.7): free in stock and in ours under the Take ids' rule (test_duckpad.py) */
#define P_MODPAD 0x107u
#define SRC_SEQ STEPMOD_SRC
#define SRC_IS_SEQ STEPMOD_IS_SRC
#define SRC_SEQ_N STEPMOD_SRC_SEQ
#define SRC_GLIDE STEPMOD_SRC_GLIDE
#define SRC_PACK STEPMOD_SRC_CODE
#define SM_SEQS STEPMOD_SEQS
#define SM_GLIDE_MAX (STEPMOD_GLIDES - 1u)

#define FN(addr) ((addr) | 1u)
struct msg {
    uint16_t id, _r0;
    uint32_t tag;
    uint16_t pad, _r1;
    int32_t c, d, e;
};
struct slot {
    int32_t amount;
    uint16_t src, dest;
    int16_t slot;
    uint16_t _r;
};
typedef int (*msg_fn)(uint8_t *view, const struct msg *m);
typedef int (*slot_get_fn)(uint8_t *app, const uint8_t *ref, int target, int slot, struct slot *out);
#define fw_notify     ((msg_fn)FN(0x080b76f8))      /* the MOD view's notify */
#define fw_msg        ((msg_fn)FN(0x080b7878))      /* ... and its message handler */
#define fw_post       ((msg_fn)FN(0x080aed14))      /* a widget's post up to its parent */
#define fw_slot_get   ((slot_get_fn)FN(0x0809a518)) /* app, pad ref, target, slot -> the slot's record */
#define fw_cell       ((uint8_t *(*)(uint8_t *, const uint8_t *))FN(0x0809a474))   /* app, pad ref -> its cell */
#define fw_slot_put   ((void (*)(uint8_t *, const struct slot *))FN(0x08094a98))   /* cell, record */
#define fw_list_init  ((void (*)(uint8_t *))FN(0x080a4f9c))
#define fw_list_add   ((void (*)(uint8_t *, int, int))FN(0x080a5038))
#define fw_list_set   ((void (*)(uint8_t *, const uint8_t *))FN(0x080b9dc6))      /* the list widget's rows */
#define fw_row_grey   ((void (*)(uint8_t *, int, int, int))FN(0x080b9d40))        /* id, on, which of that id */
#define fw_learn_upd  ((void (*)(uint8_t *))FN(0x080b76c4))                       /* Learn follows the row */
#define fw_scroll_set ((void (*)(uint8_t *, int))FN(0x080b074c))   /* a scroller's place (FUN_080b08f4's, flag 1) */
#define fw_src_name   ((const char *(*)(uint32_t))FN(0x0808e3d0))
#define fw_src_code   ((uint32_t (*)(const char *))FN(0x0808e3f4))

#define APP ((uint8_t *)0x24020088u)
#define APP_SCREEN 0x8ca4u
#define GUI_PTR (*(uint8_t *volatile *)0x24002e6cu)
#define GUI_VIEW 0x2b4u
#define REGISTRY (*(uint8_t *volatile *)0x2401f4fcu)   /* 0x1f4 entries of 28 bytes (FUN_0808c0a8) */
#define MSG_TAG (*(const uint32_t *)0x080b7874u)     /* the notify's own literal */
#define SCR_MOD 0x13
#define MODV 0x83f58u
#define MOD_VT 0x080f0fecu
#define M_REF 0x9e48u              /* the page's pad ref: tag, pad (u16, + 4) */
#define M_PAD 0x9e4cu
#define M_TARGET 0x9e50u
#define M_LIST 0x5b0u              /* the list widget: */
#define L_COUNT 0x9868u            /*   its row count */
#define L_ROW 0x986cu              /*   the selected row (its scroller's, + 0x9878: + 0xc) */
#define L_SEL 0x9884u
#define LIST_BYTES 0x250u          /* FUN_080a4f9c's list: a count, 48 rows of 12 bytes, 8 more */
#define L_ROWS 0xe8u               /* the widget's rows, 0x328 apart (FUN_080b9d8a / FUN_080b9d40): */
#define L_ROW_N 0x328u
#define R_VAL_W 0x38u              /*   the row's value widget (FUN_080b9918 -> FUN_080b1084): */
#define R_ID 0x324u                /*   the row's id (list w + 0x40c for row 0) */
#define VW_POS 0x34u               /*     400 x value + 200 (FUN_080b08f4, flag 1) */
#define VW_VAL 0x38u               /*     its value */
#define VW_OLD 0x3cu               /*     the value its texts were made for */
#define VW_NAMES 0x158u            /*     its names (FUN_080b0998, from the registry) */
#define VW_SCROLL 0x270u           /*     its scroller (FUN_080b074c) */
/* stock's two source tables as the page reads them (literals 0x080b7b00 / 0x080b7b18; counts: its movne / moveq) */
#define TAB_PAD (*(const uint16_t *const *)0x080b7b00u)
#define TAB_FX (*(const uint16_t *const *)0x080b7b18u)
#define N_PAD (*(const uint8_t *)0x080b7994u)
#define N_FX (*(const uint8_t *)0x080b7996u)
#define R_SRC 0x53
#define R_FXSRC 0x54
#define R_AMOUNT 0x52
#define MSG_SET 0x71               /* app: a modulation slot's row {pad, target << 16 | slot, id << 16 | value} */

enum { K_SRC, K_AMOUNT, K_SEQ, K_GLIDE, K_TAKE, K_PAD };
_Static_assert(K_PAD < 8, "sqp_notify reads a row's kind with the mask 7");
struct sqp {
    uint16_t mask;                 /* the MOD mask the Seq names were made for */
    uint8_t made, shown;           /* names made; the list on screen is ours */
    uint8_t nrows, _r[3];
    uint8_t rows[12];              /* the list's rows as built: slot << 4 | kind */
    const char *names[SM_SEQS + 1];
    char xml[12];                  /* a SEQ source's name in preset.xml */
    uint32_t takes;                /* the list on screen: slot k's take state + 1 in byte k (0: not LREC) */
    uint16_t lrpad;                /* the page's pad (M_PAD) list 0x53's count was last set for; 0xffff: none yet */
    uint8_t lr;                    /* list 0x53 holds LIVE REC (liverec_ui.c): a pad's page */
    uint8_t fix;                   /* stock's refresh ran without sqp_msg (fxsend.c): src_fix at the next build */
};
int lrui_src_list(uint8_t *j3, int pad);                              /* liverec_ui.c */
int lrui_src_names(uint8_t *j3);                                      /* liverec_ui.c */
const char *const *lrui_take(uint8_t *j3, unsigned k, unsigned st);   /* liverec_ui.c */
void lrui_marks(uint8_t *j3);                                         /* liverec_ui.c */
_Static_assert(sizeof(struct sqp) <= J3_PAGE2 - J3_SQP, "j3.h gives the page J3_SQP_BYTES, its last 4 to page2.c");

static const char num_txt[SM_SEQS + 1][5] = {"None", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12",
                                              "13", "14", "15", "16"};
static const char glide_txt[SM_GLIDE_MAX + 1][7] = {
    "0.00 s", "0.05 s", "0.10 s", "0.15 s", "0.20 s", "0.25 s", "0.30 s", "0.35 s", "0.40 s", "0.45 s", "0.50 s",
    "0.55 s", "0.60 s", "0.65 s", "0.70 s", "0.75 s", "0.80 s", "0.85 s", "0.90 s", "0.95 s", "1.00 s"};
static const char *const glide_names[SM_GLIDE_MAX + 1] = {
    glide_txt[0], glide_txt[1], glide_txt[2], glide_txt[3], glide_txt[4], glide_txt[5], glide_txt[6], glide_txt[7],
    glide_txt[8], glide_txt[9], glide_txt[10], glide_txt[11], glide_txt[12], glide_txt[13], glide_txt[14],
    glide_txt[15], glide_txt[16], glide_txt[17], glide_txt[18], glide_txt[19], glide_txt[20]};
static const char *const pad_names[16] = {                /* the Pad row: 1 .. 16 */
    num_txt[1], num_txt[2], num_txt[3], num_txt[4], num_txt[5], num_txt[6], num_txt[7], num_txt[8], num_txt[9],
    num_txt[10], num_txt[11], num_txt[12], num_txt[13], num_txt[14], num_txt[15], num_txt[16]};

static uint8_t *smod(void)
{
    return j3_block_b2();
}

static uint32_t u32_at(const uint8_t *p) { return *(const volatile uint32_t *)p; }

/* the Seq row's index of a code: 0 = None (no sequence, or one not in MOD), else its place among the MOD ones */
static unsigned seq_index(uint32_t mask, uint32_t code)
{
    uint32_t n = SRC_SEQ_N(code);
    if (!n || n > SM_SEQS || !(mask >> (n - 1) & 1u))
        return 0;
    unsigned i = 1;
    for (uint32_t b = 0; b < n - 1; b++)
        i += mask >> b & 1u;
    return i;
}

static uint32_t seq_of_index(uint32_t mask, unsigned i)
{
    for (uint32_t n = 1; n <= SM_SEQS && i; n++)
        if (mask >> (n - 1) & 1u && !--i)
            return n;
    return 0;
}

static void reg_list(uint32_t id, const char *label, const char *const *names, uint32_t count, const char *xml)
{
    uint8_t *r = REGISTRY;
    if (!r)
        return;
    uint32_t *e = (uint32_t *)(r + id * 28u);
    e[0] = id | 5u << 16;          /* id, type 5: a list */
    e[1] = (uint32_t)label;
    e[2] = (uint32_t)names;
    e[3] = count;
    e[4] = e[5] = 0;
    e[6] = (uint32_t)xml;
}

/* the Seq row's names for this MOD mask */
static void names_make(struct sqp *s, uint32_t mask)
{
    unsigned k = 0;
    s->names[k++] = num_txt[0];
    for (uint32_t n = 1; n <= SM_SEQS; n++)
        if (mask >> (n - 1) & 1u)
            s->names[k++] = num_txt[n];
    reg_list(P_MODSEQ, "Seq:", s->names, k, "modseq");
    reg_list(P_MODGLIDE, "Glide:", glide_names, SM_GLIDE_MAX + 1, "modglide");
    reg_list(P_MODPAD, "Pad:", pad_names, 16, "modpad");
    s->mask = (uint16_t)mask;
    if (!s->made) {
        s->lrpad = 0xffffu;                        /* list 0x53's count not set by us yet */
        lrui_src_names((uint8_t *)s - J3_SQP);     /* liverec_ui.c: its 18 names, once (no page waits for the copy) */
    }
    s->made = 1;
}

static int is_fx(const uint8_t *v)
{
    return (*(const uint16_t *)(v + M_PAD) >> 8 & 0x1fu) == 3;
}

/* the page is a pad's (its parameters, its sends): row << 4 | col */
static int is_pad(const uint8_t *v)
{
    unsigned p = *(const uint16_t *)(v + M_PAD);
    return p <= 0x33u && (p & 0xfu) <= 3u;
}

/* the page is one of a pad's FX 1-4 sends (fxsend.c / fx34.c's targets P_FX1, P_FX2, P_FX3, P_FX4) */
static int is_send(const uint8_t *v)
{
    unsigned t = *(const uint16_t *)(v + M_TARGET);
    return t - 0xd9u < 2u || t - 0x14eu < 2u;
}

/* the LIVE REC owner of the page's slots (liverec.h LR_OWN_PAD), 0 off a pad's page (no lane is ever a non-pad's) */
static uint32_t lr_owner(const uint8_t *v)
{
    unsigned p = *(const uint16_t *)(v + M_PAD);
    return is_pad(v) ? LR_OWN_PAD((p >> 4) * 4u + (p & 3u)) : 0u;
}

/* a code's row in the Source list, as the page matches it (codes from 0x4000 up: their two top bits): its index in
   stock's table, + 1 from LR_ROW on while the list holds LIVE REC (LR_ROW itself: an LREC code), -1 if none */
static __attribute__((noinline)) int src_scan(const uint16_t *t, unsigned n, uint32_t c)
{
    const uint16_t *p = t;                             /* a leaf of its own: the table walk in registers (n >= 1) */
    do
        if (*p++ == c)
            return (int)(p - t) - 1;
    while (--n);
    return -1;
}

static inline __attribute__((always_inline)) int src_find(const uint16_t *t, unsigned n, int fx, const struct sqp *s,
                                                         uint32_t c)
{
    if (c >= 0x4000u)
        c &= 0xc000u;
    int i = src_scan(t, n, c);
    if (i >= 0)
        return i + (i >= (int)LR_ROW ? s->lr : 0);
    return LR_IS_SRC(c) && !fx && s->lr ? (int)LR_ROW : -1;   /* LREC is no stock code: asked only after the table */
}

/* list 0x53's names, a page listing LIVE REC (the registry counts 18): bank 1's while stock's refresh builds the rows
   (stock: 1; a row's value is then stock's index and its texts right: src_fix finishes the rows), else the 18
   (liverec_ui.c's, at LR_UI_NAMES). Returns the 18 */
#define NAMES_B1 (*(const uint32_t *)0x0808ccc0u)     /* bank 1's: the registration's literal (patches/duck.py) */
static inline __attribute__((always_inline)) const char *const *src_names(const struct sqp *s, int stock)
{
    uint32_t n18 = (uint32_t)((const uint8_t *)s - J3_SQP + J3_LREC + __builtin_offsetof(struct lr_state, ui) + LR_UI_NAMES);
    ((uint32_t *)(REGISTRY + R_SRC * 28u))[2] = stock ? NAMES_B1 : n18;
    return (const char *const *)n18;
}

/* stock's own six rows, just built by stock's refresh on a page listing LIVE REC, with bank 1's names (src_names:
   a row's value is stock's index, so its texts are right): each Source row pointed at the 18 names, and one whose row
   d[k] is above LR_ROW set to it, one lower than stock's index. Each row is left as stock's build
   with the 18 names and d[k] leaves it (FUN_080b1084: FUN_080b0998, then FUN_080b08f4 with flag 1): the names, the
   scroller's place, the value, + 0x34, the value the texts were made for; its texts are already d[k]'s (bank 1's name at
   stock's index is the 18's at d[k]), so stock's text work is not done again */
static void src_fix(uint8_t *v, struct sqp *s, const int8_t *d)
{
    uint8_t *w = v + M_LIST;
    const char *const *n18 = src_names(s, 0);
    if (u32_at(w + L_COUNT) != 6u)
        return;
    for (unsigned k = 0; k < 3; k++) {
        uint8_t *row = w + L_ROWS + 2u * k * L_ROW_N;
        if (*(const uint16_t *)(row + R_ID) != R_SRC)
            continue;                                  /* a code stock does not list: stock's row (list 0x54) */
        uint8_t *vw = row + R_VAL_W;
        *(const char *const **)(vw + VW_NAMES) = n18;
        int x = d[k];
        if (x > (int)LR_ROW && *(const volatile int32_t *)(vw + VW_VAL) == x - 1) {
            fw_scroll_set(vw + VW_SCROLL, x);
            *(volatile int32_t *)(vw + VW_VAL) = x;
            *(volatile int32_t *)(vw + VW_POS) = 400 * x + 200;
            *(volatile int32_t *)(vw + VW_OLD) = x;
        }
    }
}

static int src_index(const uint8_t *v, const struct sqp *s, uint32_t c)
{
    int fx = is_fx(v);
    return src_find(fx ? TAB_FX : TAB_PAD, fx ? N_FX : N_PAD, fx, s, c);
}

static inline __attribute__((always_inline)) void slot_read(uint8_t *v, unsigned k, struct slot *o)
{
    o->amount = 0;
    o->src = o->dest = 0;
    o->slot = 0;
    o->_r = 0;
    fw_slot_get(APP, v + M_REF, *(const uint16_t *)(v + M_TARGET), (int)k, o);
}

/* stock's list, with Seq (and Glide) after a SEQ slot's Source and LREC's Take row, its rows in LIVE REC's index space
   (src_find). Puts it on screen when `force`, or when stock's rows are showing where ours belong; the list itself is
   made only then, from the rows recorded. B_STOCK in `force`: stock's refresh has just built its own rows (sqp_msg; or
   fxsend.c's own refresh: s->fix), which src_fix finishes on a page listing LIVE REC. 1 = the list on screen is ours */
#define B_STOCK 2
static int build(uint8_t *v, struct sqp *s, int force, uint32_t sel)
{
    int stock = force & B_STOCK;
    force &= 1;
    uint32_t list[LIST_BYTES / 4] __attribute__((aligned(8)));
    uint8_t rows[12];
    uint16_t lid[12];
    int32_t lval[12];
    uint16_t codes[3];
    int8_t d[3];
    unsigned r = 0, seq = 0;
    uint32_t takes = 0;
    int fx = is_fx(v);
    if (s->fix) {                                     /* fxsend.c's refresh of stock's rows (sqp_src_count) */
        s->fix = 0, stock = 1;
        src_names(s, 0);                              /* the 18 names again, for ours */
    }
    const uint16_t *tab = fx ? TAB_FX : TAB_PAD;      /* src_index's, looked up once for the three slots */
    unsigned ntab = fx ? N_FX : N_PAD;
#define ROW(kind, id, val) (rows[r] = (uint8_t)(k << 4 | (kind)), lid[r] = (uint16_t)(id), lval[r++] = (int32_t)(val))
    for (unsigned k = 0; k < 3; k++) {
        struct slot o;
        slot_read(v, k, &o);
        unsigned sl = o.src - LR_SRC < SRC_SEQ + 0x4000u - LR_SRC;   /* SEQ (0x4000..0x7fff) or LREC (0x2000..0x3fff):
                                                                      one compare for stock's codes */
        uint32_t c = o.src;
        int i = sl && c < SRC_SEQ ? (!fx && s->lr ? (int)LR_ROW : -1)   /* LREC: in no table (liverec.h) */
                                  : src_find(tab, ntab, fx, s, c);
        if (i < 0 && DP_IS(c))                        /* a duck shape on pad 2..16 (in no table): its shape's row */
            i = src_find(tab, ntab, fx, s, c = DP_GLOBAL(DP_SHAPE(c)));
        d[k] = (int8_t)i;
        if (i < 0)
            ROW(K_SRC, fx ? R_SRC : R_FXSRC, 0);      /* stock's own pick for a code it does not list */
        else {
            ROW(K_SRC, fx ? R_FXSRC : R_SRC, i);
            if (DP_IS_GLOBAL(c)) {                     /* EXP / PUMP / LINR (listed): its Pad row, not on a send's page */
                if (!is_send(v)) {
                    seq = 1;
                    ROW(K_PAD, P_MODPAD, c != o.src ? DP_PAD(o.src) : 0u);
                }
            } else if (sl) {
                if (o.src >= SRC_SEQ) {
                    unsigned q = seq_index(s->mask, o.src), g = SRC_GLIDE(o.src);
                    seq = 1;
                    ROW(K_SEQ, P_MODSEQ, q);
                    if (q)
                        ROW(K_GLIDE, P_MODGLIDE, g > SM_GLIDE_MAX ? SM_GLIDE_MAX : g);
                } else if (i == (int)LR_ROW) {         /* LREC (listed): its Take row */
                    unsigned st = lr_ui_state(o.src, lr_owner(v), *(const uint16_t *)(v + M_TARGET), k);
                    const char *const *nm = lrui_take((uint8_t *)s - J3_SQP, k, st);
                    seq = 1;
                    takes |= (st + 1u) << (8u * k);
                    if ((s->takes >> (8u * k) & 0xffu) != st + 1u)
                        force = 1;                     /* its state changed: the row's text (a change of source
                                                          comes with stock's refresh, which forces the build) */
                    if (nm) {
                        reg_list(take_id[k], "Take:", nm, 2, "lrtake");
                        ROW(K_TAKE, take_id[k], 0);
                    }
                }
            }
        }
        ROW(K_AMOUNT, R_AMOUNT, o.amount);
        codes[k] = o.src;
    }
#undef ROW
    uint8_t *w = v + M_LIST;
    if (!seq) {
        if (stock && s->lr)
            src_fix(v, s, d);                          /* stock's rows on a page listing LIVE REC */
        return 0;
    }
    if (!force && s->shown && u32_at(w + L_COUNT) == r)
        return 1;
    /* the list, only now that it goes on screen. Of FUN_080a4f9c's init only what is read: the count and the two words
       at + 0x248 (the list setter reads them for rows 0x8f..0x92 only, never in this list); the entries below the count
       are FUN_080a5038's (all five fields), none above it is read (FUN_080a4ff6 / FUN_080a4fc8 stop at the count) */
    list[0] = 0;
    list[0x248 / 4] = list[0x24c / 4] = 0;
    for (unsigned i = 0; i < r; i++)
        fw_list_add((uint8_t *)list, lid[i], lval[i]);
    fw_list_set(w, (const uint8_t *)list);
    if (sel < r)
        *(volatile uint32_t *)(w + L_SEL) = *(volatile uint32_t *)(w + L_ROW) = sel;
    fw_learn_upd(v);
    for (unsigned k = 0; k < 3; k++)                   /* (stock also greys its rows 0x55: this list holds none, and
                                                          FUN_080b9d40 then writes nothing) */
        fw_row_grey(w, R_AMOUNT, codes[k] != 0, (int)k);
    for (unsigned i = 0; i < r; i++)
        s->rows[i] = rows[i];
    s->nrows = (uint8_t)r;
    s->takes = takes;
    uint8_t *gui = GUI_PTR;
    if (gui && *(uint8_t **)(gui + GUI_VIEW) == v)
        gui[0x2b8] = gui[0x2b9] = 1;   /* redraw, as fxsend.c's grid_install */
    return 1;
}

static struct sqp *state(void)
{
    uint8_t *m = smod();
    return m ? (struct sqp *)(m + J3_SQP) : 0;
}

/* list 0x53's count for the page v is about to show (liverec_ui.c: 18 on a pad's page, 17 elsewhere). Stock's list
   widget copies the registry's count when it builds a row (0x080b10ea -> 0x080b0998: widget + 0x154; its value setter
   0x080b0904 clamps to it), so this runs before every build of the page's rows: stock's refresh (sqp_msg, and
   fxsend.c's own call of stock's handler) and ours (they follow a refresh) */
static void src_count(uint8_t *v, struct sqp *s)
{
    s->lr = (uint8_t)lrui_src_list((uint8_t *)s - J3_SQP, is_pad(v));
    s->lrpad = *(const uint16_t *)(v + M_PAD);     /* the count set for this pad (the registry keeps it: nothing else
                                                      writes list 0x53's entry) */
}

void sqp_src_count(uint8_t *v)                         /* fxsend.c, before it refreshes the MOD page itself */
{
    struct sqp *s = state();
    if (s) {
        src_count(v, s);
        if (s->lr) {
            src_names(s, 1);                           /* stock builds the rows next, with bank 1's names: src_fix */
            s->fix = 1;                                /* in this frame's sqp_frame (after fxs_frame, wavetable_b2.c) */
        }
    }
}

/* the MOD view's message handler: stock's, then our rows after its refresh */
static int sqp_msg(uint8_t *v, const struct msg *m)
{
    uint32_t sel = u32_at(v + M_LIST + L_ROW);   /* the row the user is on: stock's six rows may not reach it */
    struct sqp *s = state();
    if (m->id - 0x66u < 2u && (*(const uint16_t *)(v + M_TARGET) == P_DIR || *(const uint16_t *)(v + M_TARGET) == P_CREV))
        *(uint16_t *)(v + M_TARGET) = P_REVERSE;   /* a Slicer's Direction, a Clip's own Reverse: their slots are there (revmod.c) */
    if (!s || (m->id != 0x66 && m->id != 0x67))
        return fw_msg(v, m);
    if (*(const uint16_t *)(v + M_PAD) != s->lrpad)
        src_count(v, s);                         /* another pad: list 0x53's count, before stock's rows are built */
    if (s->lr)
        src_names(s, 1);                         /* stock's rows with bank 1's names (src_fix finishes them) */
    int r = fw_msg(v, m);
    p2_mod_title(v);                             /* page2.c: a second Filter's or a pad delay's title */
    if (s->lr)
        src_names(s, 0);                         /* the 18 names again, for ours */
    s->shown = (uint8_t)build(v, s, 1 | B_STOCK, sel);
    return r;
}

/* slot k (read into *o) gets `code`, then stock's set message with registry id `id` (one stock leaves alone: its rows
   are 0x52..0x55, FUN_0809a5ac) writes it back as it is, tells the engine, refreshes the page and marks the project
   changed */
static void code_put(uint8_t *v, unsigned k, struct slot *o, uint32_t code, uint32_t id)
{
    uint8_t *cell = fw_cell(APP, v + M_REF);
    if (!cell)
        return;
    uint16_t target = *(const uint16_t *)(v + M_TARGET);
    o->src = (uint16_t)code;
    o->dest = target;
    o->slot = (int16_t)k;
    fw_slot_put(cell, o);
    struct msg p = {MSG_SET, 0, MSG_TAG, *(const uint16_t *)(v + M_PAD), 0,
                    (int32_t)((uint32_t)target << 16 | k), (int32_t)(id << 16), 0};
    fw_post(v, &p);
}

/* a Seq / Glide / Pad row turned: the slot's new code, then stock's set message writes it back and tells everyone */
static void seq_edit(uint8_t *v, struct sqp *s, unsigned k, unsigned kind, int value)
{
    if (*(const uint16_t *)(v + M_PAD) == 0x40)
        return;
    struct slot o;
    slot_read(v, k, &o);
    if (value < 0)
        return;
    if (kind == K_PAD) {                           /* 2.7: the duck shape kept, on pad value + 1 */
        uint32_t c = DP_IS(o.src) ? DP_GLOBAL(DP_SHAPE(o.src)) : o.src, pad = (unsigned)value > 15u ? 15u : (unsigned)value;
        if (DP_IS_GLOBAL(c))
            code_put(v, k, &o, DP_CODE(DP_GLOBAL(0) - c, pad), P_MODPAD);
        return;
    }
    if (!SRC_IS_SEQ(o.src))
        return;
    uint32_t n = SRC_SEQ_N(o.src), g = SRC_GLIDE(o.src);
    if (kind == K_SEQ)
        n = seq_of_index(s->mask, (unsigned)value);
    else
        g = (unsigned)value > SM_GLIDE_MAX ? SM_GLIDE_MAX : (unsigned)value;
    code_put(v, k, &o, SRC_PACK(n, g), P_MODSEQ);
}

/* LREC picked on slot k's Source row (2.7): the slot's code LR_CODE_PEND (LR_CODE_PEND0 and Amount 100 % if it was 0,
   as 2.6's pick; LR_CODE_NOLANE off a pad's page, where LIVE REC is not listed), its lane reserved (lr_soft: the REC
   press binds it in its block), then stock's set message with an id stock leaves alone (as seq_edit). LREC again keeps
   the slot (its take) */
static void lr_src_pick(uint8_t *v, unsigned k)
{
    struct slot o;
    slot_read(v, k, &o);
    int pad_page = is_pad(v);
    if (LR_IS_SRC(o.src))
        return;
    uint8_t *cell = fw_cell(APP, v + M_REF);
    if (!cell)
        return;
    uint16_t target = *(const uint16_t *)(v + M_TARGET), pad = *(const uint16_t *)(v + M_PAD);
    int a0 = !o.amount;
    o.src = (uint16_t)(!pad_page ? LR_CODE_NOLANE : a0 ? LR_CODE_PEND0 : LR_CODE_PEND);
    o.dest = target;
    o.slot = (int16_t)k;
    if (a0)
        o.amount = 1000;
    fw_slot_put(cell, &o);
    if (pad_page)
        lr_soft(lr_owner(v), target, k, a0);   /* before the setup message: its setup binds the reservation */
    struct msg p = {MSG_SET, 0, MSG_TAG, pad, 0, (int32_t)((uint32_t)target << 16 | k), (int32_t)((uint32_t)take_id[k] << 16),
                    0};
    fw_post(v, &p);
}

/* another Source picked on slot k (stock's notify writes it next): an LREC slot's lane or reservation goes now, and an
   Amount its LIVE REC pick set from 0 goes back to 0 if no take was recorded on it (nothing left behind) */
static void lr_src_leave(uint8_t *v, unsigned k)
{
    struct slot o;
    slot_read(v, k, &o);
    if (!LR_IS_SRC(o.src))
        return;
    int r0 = lr_restore0(o.src);
    lr_unsoft(lr_owner(v), *(const uint16_t *)(v + M_TARGET), k);
    uint8_t *cell = r0 ? fw_cell(APP, v + M_REF) : 0;
    if (cell) {
        o.amount = 0;
        fw_slot_put(cell, &o);
    }
}

/* stock's notify, a Source pick in stock's index space: LIVE REC listed, a row above LR_ROW one lower */
static int stock_notify(uint8_t *v, const struct sqp *s, const struct msg *m)
{
    if (s->lr && m->id != 2 && (int16_t)m->d == R_SRC && m->c > (int32_t)LR_ROW) {
        struct msg t;
        t.id = m->id, t._r0 = m->_r0, t.tag = m->tag, t.pad = m->pad, t._r1 = m->_r1;   /* field by field: no memcpy */
        t.c = m->c - 1, t.d = m->d, t.e = m->e;
        return fw_notify(v, &t);
    }
    return fw_notify(v, m);
}

/* the MOD view's notify: our rows ours, stock's rows to stock as its own list would have them; LREC's pick never stock's */
static int sqp_notify(uint8_t *v, const struct msg *m)
{
    struct sqp *s = state();
    uint8_t *w = v + M_LIST;
    unsigned id = m->id;
    int learn = id == 2 && (uint16_t)m->c == 0x13c;
    if (!s || (id != 0x3c && id != 0x3d && !learn))
        return fw_notify(v, m);
    int ours = s->shown && u32_at(w + L_COUNT) == s->nrows;
    uint32_t row = u32_at(w + L_ROW);
    if (!learn && s->lr && (int16_t)m->d == R_SRC && (ours ? row < s->nrows : row < 6u)) {
        unsigned k = ours ? s->rows[row] >> 4 : row / 2u;   /* stock's list: slot row / 2 */
        if (m->c == (int32_t)LR_ROW) {
            lr_src_pick(v, k);
            return 0;
        }
        lr_src_leave(v, k);
    }
    if (!ours || row >= s->nrows)
        return stock_notify(v, s, m);
    unsigned k = s->rows[row] >> 4, kind = s->rows[row] & 7u;   /* (a kind is below 8: the mask in 3 bits keeps this
                                                                  and.w from reading as a cave word, test_bank2) */
    if (!learn && kind == K_TAKE) {
        struct slot o;
        slot_read(v, k, &o);
        if (m->c == 1 && LR_IS_SRC(o.src) &&
            lr_ui_state(o.src, lr_owner(v), *(const uint16_t *)(v + M_TARGET), k) != LR_UI_NOLANE)
            lr_clear(o.src);                       /* "Clear": the take empties from the next block (only the slot's
                                                      own lane: a pasted copy's code still naming the original's is
                                                      left alone) */
        s->shown = (uint8_t)build(v, s, 1, row);   /* the row back to the state */
        return 0;
    }
    if (!learn && kind >= K_SEQ) {
        seq_edit(v, s, k, kind, m->c);
        return 0;
    }
    if (!learn && kind == K_SRC) {
        struct slot o;
        slot_read(v, k, &o);
        if (SRC_IS_SEQ(o.src) && m->c == src_index(v, s, SRC_SEQ))
            return 0;                  /* SEQ again: its Seq and Glide stay */
        if (DP_IS(o.src))              /* a duck shape on pad 2..16: another shape keeps the pad, the same one stays */
            for (unsigned sh = 0; sh < 4; sh++)
                if (m->c == src_index(v, s, DP_GLOBAL(sh))) {
                    if (sh != DP_SHAPE(o.src))
                        code_put(v, k, &o, DP_CODE(sh, DP_PAD(o.src)), P_MODPAD);
                    return 0;
                }
    }
    *(volatile uint32_t *)(w + L_ROW) = 2 * k + (kind == K_AMOUNT);
    int r = stock_notify(v, s, m);
    if (u32_at(w + L_ROW) == 2 * k + (kind == K_AMOUNT))
        *(volatile uint32_t *)(w + L_ROW) = row;
    return r;
}

typedef void (*vfn)(void);
/* stock's fourteen entries and the two words after them, the notify and the message handler ours */
static const vfn mod_vt[16] = {
    (vfn)0x080b7c81, (vfn)0x080aeaf9, (vfn)0x080aeb1d, (vfn)0x080aebab, (vfn)0x080a370d, (vfn)0x080a3315,
    (vfn)0x080a370f, (vfn)0x080a3711, (vfn)0x080a3715, (vfn)0x080a3317, (vfn)0x080aeb5f, (vfn)0x080a331b,
    (vfn)sqp_notify, (vfn)sqp_msg, 0, 0};

/* theme.c's frame hook (wavetable_b2.c wt_poll_b2), before every frame is composed */
void sqp_frame(uint8_t *m)                             /* m: the J3 block (wavetable_b2.c wt_poll_b2, j3_block_b2's) */
{
    uint8_t *gui = GUI_PTR;
    if (!gui || !m)
        return;
    struct sqp *s = (struct sqp *)(m + J3_SQP);
    uint8_t *v = gui + MODV;
    const struct lr_state *lr = (const struct lr_state *)(m + J3_LREC);
    if (lr->used || lr->ui[0])
        lrui_marks(m);                                 /* liverec_ui.c: the pad view's LREC boxes (ui[0]: one is marked) */
    if (u32_at(v) == MOD_VT)
        *(const vfn **)v = mod_vt;
    uint32_t mask = ((const volatile struct stepmod *)(m + J3_STEPMOD))->mask & 0xffffu;
    int force = 0;
    if (!s->made || mask != s->mask) {
        names_make(s, mask);
        force = 1;
    }
    if (APP[APP_SCREEN] == SCR_MOD && *(uint8_t **)(gui + GUI_VIEW) == v)
        s->shown = (uint8_t)build(v, s, force, u32_at(v + M_LIST + L_ROW));   /* list 0x53's count: src_count, at the
                                                                                 page's refresh */
}

/* savexml.c: a slot's source code -> its name in preset.xml */
const char *sx_src_name_b2(uint32_t code)
{
    if (LR_IS_SRC(code))
        return LR_IS_PEND(code) ? "lv." : lr_xml_name(code);   /* liverec_xml.c: LREC's src="lv..."; a slot
                                                                    waiting for its REC press "lv." (no take) */
    struct sqp *s = state();
    if (DP_IS(code) && DP_PAD(code) && s) {       /* 2.7: EXP / PUMP / LINR on pad 2..16: stock's name + "p<pad>" */
        char *p = s->xml;
        unsigned n = DP_PAD(code) + 1u;
        *p++ = 'm', *p++ = 'o', *p++ = 'd', *p++ = (char)('4' - DP_SHAPE(code)), *p++ = 'p';
        if (n >= 10)
            *p++ = '1';
        *p++ = (char)('0' + n % 10);
        *p = 0;
        return s->xml;
    }
    if (!SRC_IS_SEQ(code) || !s)
        return fw_src_name(DP_IS(code) ? DP_GLOBAL(DP_SHAPE(code)) : code);   /* (a pad-1 per-pad code: stock's own) */
    char *p = s->xml;
    uint32_t v[2] = {SRC_SEQ_N(code), SRC_GLIDE(code)};
    *p++ = 's', *p++ = 'e', *p++ = 'q';
    for (unsigned i = 0; i < 2; i++) {
        if (i)
            *p++ = 'g';
        if (v[i] >= 10)
            *p++ = (char)('0' + v[i] / 10);
        *p++ = (char)('0' + v[i] % 10);
    }
    *p = 0;
    return s->xml;
}

/* the loader: a <modsource>'s src name -> its code */
uint32_t sx_src_code_b2(const char *name)
{
    if (name && name[0] == 'l' && name[1] == 'v')
        return lr_xml_code(name);                 /* liverec_xml.c: src="lv..." back into an LREC code ("lv.": a slot
                                                     waiting for its REC press, its lane reserved after the load) */
    const char *p = name;
    if (p && p[0] == 'm' && p[1] == 'o' && p[2] == 'd' && p[3] >= '1' && p[3] <= '4' && p[4] == 'p') {   /* 2.7: mod<k>p<N> */
        unsigned n = 0, d = 0;
        for (p += 5; *p >= '0' && *p <= '9' && d < 2; p++, d++)
            n = n * 10u + (unsigned)(*p - '0');
        if (d && !*p && n >= 1u && n <= 16u)
            return DP_CODE(4u - (unsigned)(name[3] - '0'), n - 1u);   /* mod4p1: stock's own 0x12 */
        return fw_src_code(name);
    }
    if (p && p[0] == 's' && p[1] == 'e' && p[2] == 'q') {
        uint32_t v[2] = {0, 0};
        p += 3;
        for (unsigned i = 0; i < 2; i++) {
            if (i && *p++ != 'g')
                break;
            unsigned d = 0;
            while (*p >= '0' && *p <= '9' && d < 2)
                v[i] = v[i] * 10 + (uint32_t)(*p++ - '0'), d++;
            if (!d)
                break;
            if (i && !*p && v[0] <= SM_SEQS && v[1] <= SM_GLIDE_MAX)
                return SRC_PACK(v[0], v[1]);
        }
    }
    return fw_src_code(name);
}
