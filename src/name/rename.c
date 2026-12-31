/*
 * Rename pads and sequences, and show the names. Original 1010music Blackbox, firmware 3.1.9.
 * Flash bank 2, leaf code: it calls only stock at fixed addresses and bank 2 (no cave code, no memset / memcpy). The
 * hooks are in bank 1 (rename_thunk.S): each comes here only with bank 2 live and is the stock call it replaced
 * otherwise, so a unit without its bank 2 renames nothing and shows no name - the EDIT menu (pianofold.c), the pad
 * header and its tap, the Pads screen, the status bar, the Sequence Grid and the keyboard all stock's, as JOEBOX 2's.
 * The names stay in the cells' stores all the same (name.c registers them and adds them to the defaults in bank 1), so
 * a project saved there keeps them.
 *
 * WHERE: a sequence from the piano roll's EDIT menu ("Rename", pianofold.c adds it); a pad from its editing screen, by
 * tapping the name at the top (that screen has no action menu; the header is a button stock never gave an id).
 * THE KEYBOARD is stock's own naming keyboard (screen 0x10, the view at GUI + 0x19de8), used exactly as stock's Song
 * view Rename uses it (research topic D, emulated): FUN_080c42ac loads the text (31 characters at most) and clears the
 * OK flag at +0x1814, message 0xd0 sent up from the view makes the app show screen 0x10; Enter / Cancel set the flag and
 * send 0xd1, whose app case shows the previous screen again. Our state (j3.c: what is being renamed, and from which
 * screen) waits in SDRAM, and the keyboard's notify (vtable word 0x080f1814) is wrapped: when the keyboard has just
 * closed back to the screen that opened it, with OK, the text becomes the name (name.c: 12 characters, in the cell's
 * own settings, so it saves with the project). Every other use of the keyboard (Save As, New, Rename of files,
 * Record) passes through untouched: it was never opened from here, so nothing is pending, or it returns elsewhere. The
 * name of a .clip / .seq file (2.8) is asked for the same way by saveload_ui.c, which gets the keyboard's end first.
 * SHOWN: on the Pads screen (the cell's name info, FUN_0809ad74, before stock splits it into its two lines), and
 * wherever else stock shows the pad's sample name through that info (the FX grid, the Mixer, the pad's other screens'
 * headers: patches/padcolour.py NAME_SITES, the same stub); in the Waveform screen's header (its label copies:
 * WAVE_SITES, so stock's own "a new sample came" test there still sees the sample's name); in the pad editing screen's
 * header; on the Sequence Grid (a strip along the top of the cell, over the step dots); in the status bar ("Seq 3" /
 * "Seq 3: A" become the name / "name: A").
 */
#include <stdint.h>
#include "core/j3.h"
#include "name/name.h"
#include "padcolour/padcolour.h"
#include "chop/slicedir.h"
#include "files/saveload.h"
#include "pads/page2.h"

#define FN(addr) ((addr) | 1u)
typedef void (*kb_text_fn)(uint8_t *nv, const char *text);
typedef int (*notify_fn)(uint8_t *view, const void *msg);
typedef void (*label_fn)(uint8_t *btn, const char *text);
typedef void (*info_fn)(uint8_t *app, const void *ref, char *info);
typedef int (*snprintf_fn)(char *buf, unsigned size, const char *fmt, ...);
typedef void (*draw_fn)(uint8_t *view, const uint8_t *dc);
typedef void (*rect_fn)(const int32_t *rect, int colour, void *canvas);
typedef void (*text_fn)(const char *text, const int32_t *rect, int colour, void *canvas);
typedef uint8_t *(*cell_fn)(uint8_t *app, const void *ref);
typedef uint8_t *(*seq_cell_fn)(uint8_t *app, const void *ref, int layer);
typedef void (*set_fn)(void *store, int param, int value);
typedef void (*flag_fn)(uint8_t *w, int on);
typedef char *(*strncpy_fn)(char *dst, const char *src, unsigned n);
#define fw_kb_text     ((kb_text_fn)FN(0x080c42ac))
#define fw_notify_up   ((notify_fn)FN(0x080aed14))     /* a view's message to its parent */
#define fw_kb_notify   ((notify_fn)FN(0x080c4304))     /* the keyboard's notify (vtable word 0x080f1814) */
#define fw_pad_notify  ((notify_fn)FN(0x080b9404))     /* the pad editing view's notify (vtable word 0x080f12b4) */
#define fw_label       ((label_fn)FN(0x080a3dec))
#define fw_cell_info   ((info_fn)FN(0x0809ad74))
#define fw_snprintf    ((snprintf_fn)FN(0x080c89f4))
#define fw_ov_draw     ((draw_fn)FN(0x080c18f2))       /* the Sequence Grid cell's step-dot overlay draw (0x080f169c) */
#define fw_fill        ((rect_fn)FN(0x0808ea22))
#define fw_text        ((text_fn)FN(0x0808f23c))
#define fw_pad_store   ((cell_fn)FN(0x08098d0c))
#define fw_seq_cell    ((seq_cell_fn)FN(0x08097ce8))
#define fw_set         ((set_fn)FN(0x08093ecc))
#define fw_view_msg    ((notify_fn)FN(0x080c0a40))     /* the piano roll view's notify (pianofold.c pf_view_msg's) */
#define fw_menu_hide   ((flag_fn)FN(0x080bd24c))
#define fw_button      ((flag_fn)FN(0x080a3e00))
#define fw_strncpy     ((strncpy_fn)FN(0x080c8b86))

#define APP          ((uint8_t *)0x24020088u)
#define APP_SEQ      0x1c        /* u16: the sequence being edited (its id) */
#define APP_SCREEN   0x8ca4
#define APP_PREV     0x8ca5      /* the screen the keyboard returns to */
#define APP_DIRTY    0x8cc4      /* the project has changed */
#define GUI_PTR      (*(uint8_t *const *)0x24002e6cu)
#define WAVE_VIEW    0xf4d0      /* the Waveform screen's view in the GUI object */
#define WAVE_REF     0x298       /* ... its pad's ref (id at + 4) */
#define NV           0x19de8     /* the naming keyboard's view in the GUI object */
#define NV_TEXT      0x31
#define NV_OK        0x1814
#define SCREEN_KB    0x10
#define REF_TAG      0x080eaf38u
#define MSG_TAG      0x080cfba4u
#define PADVIEW_ID   0xd814      /* the pad editing view: its pad's id */
#define PADVIEW_KNOB1 0xa6bc     /* ... the setting of the eight-knob page's first knob */
#define PADVIEW_PAGE 0xf6cc      /* ... the page it shows: 0 Main, 1 Pos, .. */
#define PADVIEW_NAME 0xad0       /* ... and the header button with the pad's name */
#define BTN_ID       0x14
#define ID_RENAME_PAD 0x7e3      /* ids from 0x187 up reach the app's default case, which ignores them */
#define P_COLOR      0x181
#define VIEW_MENU    0xbc10      /* the piano roll view's EDIT menu */
#define VIEW_EDIT    0xb8bc      /* ... and its EDIT button */
#define RN_MAGIC     0x4e4e5233u /* "3RNN" */

uint8_t *j3_block_b2(void);                  /* padshape.c: j3.c's j3_block, as bank 2 finds it */
const char *chop_rows_label(const void *store);   /* chopmode_b2.c: an empty Oscillator / Wavetable pad's label */

/* ---- the name's three words (name.c registers them and adds them to every cell's defaults, in bank 1) ---- */

static const uint16_t name_id[NAME_WORDS] = {0x185, 0x187, 0x18a};   /* name.c's */

/* The name into out (NAME_MAX + 1 bytes); its length, 0 = none. Only ' ' and printable ASCII come back. */
int name_get(const void *store, char *out)
{
    int n = 0;
    for (int k = 0; store && k < NAME_WORDS; k++) {
        uint32_t w = (uint32_t)store_last(store, name_id[k]);   /* the last settings of a pad's or sequence's store */
        for (int b = 0; b < 4; b++, w >>= 8) {
            char c = (char)(w & 0x7fu);
            if (c < ' ' || c > '~')
                goto done;
            out[n++] = c;
        }
    }
done:
    while (n && out[n - 1] == ' ')
        n--;
    out[n] = 0;
    return n;
}

/* Store a name (cut at NAME_MAX); "" clears it. */
void name_set(void *store, const char *text)
{
    for (int k = 0, i = 0; store && k < NAME_WORDS; k++) {
        uint32_t w = 0;
        for (int b = 0; b < 4; b++) {
            char c = text ? text[i] : 0;
            if (!c || c < ' ' || c > '~')
                break;
            w |= (uint32_t)(uint8_t)c << (8 * b);
            i++;
        }
        fw_set(store, name_id[k], (int)w);
        if (!w)
            for (k++; k < NAME_WORDS; k++)
                fw_set(store, name_id[k], 0);
    }
}

/* ---- the keyboard ---- */

struct rn_state {
    uint32_t magic;
    uint16_t id;                 /* pad: row << 4 | col; sequence: 0x100 | row << 4 | col */
    uint8_t origin, pending;
};
_Static_assert(J3_RENAME + sizeof(struct rn_state) <= J3_TOUCH, "the rename state runs into touchload.c's");
_Static_assert(J3_TOUCH < J3_CCVIS, "touchload.c's state is between the rename state and ccvis.c's");

static struct rn_state *state(void)
{
    uint8_t *b = j3_block_b2();
    return b ? (struct rn_state *)(b + J3_RENAME) : 0;
}

/* a pad's cell, a sequence's first layer (saveload_ui.c asks too) */
void *store_for(unsigned id)
{
    struct {
        uint32_t tag;
        uint16_t id, pad;
    } ref = {REF_TAG, (uint16_t)id, 0};
    return id & 0x100u ? (void *)fw_seq_cell(APP, &ref, 0) : (void *)fw_pad_store(APP, &ref);
}

/* Open the keyboard on id's name, from view (the piano roll or the pad editing view: both answer to the GUI holder) */
static void rn_open_b2(uint8_t *view, unsigned id)
{
    struct rn_state *s = state();
    uint8_t *gui = GUI_PTR;
    if (!s || !gui)
        return;
    char now[NAME_MAX + 1];
    name_get(store_for(id), now);
    fw_kb_text(gui + NV, now);
    s->magic = RN_MAGIC;
    s->id = (uint16_t)id;
    s->origin = APP[APP_SCREEN];
    s->pending = 1;
    struct {
        uint16_t type, r0;
        uint32_t tag, a, b, c, d;
    } msg = {0xd0, 0, MSG_TAG, 0, 0, 0, 0};
    fw_notify_up(view, &msg);
}

/* The piano roll's EDIT menu entry (pianofold.c pf_view_msg, for its id): a click closes the menu as Clear Sel does
   and renames the sequence on the roll; a press is taken; any other message with that id is stock's. */
int rn_edit_b2(uint8_t *view, const uint16_t *msg)
{
    if ((unsigned)(msg[0] - 1) > 1)
        return fw_view_msg(view, msg);
    if (msg[0] == 2) {
        fw_menu_hide(view + VIEW_MENU, 1);
        fw_button(view + VIEW_EDIT, 0);
        rn_open_b2(view, 0x100u | (*(const uint16_t *)(APP + APP_SEQ) & 0xffu));   /* the sequence on the roll */
    }
    return 0;
}

/* The keyboard's notify (vtable word 0x080f1814). Stock's own handling first: Enter / Cancel return to the previous
   screen inside it. Then, if this rename is still waiting and the keyboard has closed back where it opened, take the
   text (OK) or drop it (Cancel); a keyboard closed elsewhere (another flow, a hardware button) only clears it. */
int rn_kb_notify_b2(uint8_t *nv, const void *msg)
{
    uint8_t prev = APP[APP_PREV];
    int r = fw_kb_notify(nv, msg);
    struct rn_state *s = state();
    if (APP[APP_SCREEN] != SCREEN_KB && slu_kb_done(nv, nv[NV_OK], prev)) {
        if (s)
            s->pending = 0;          /* a .clip's / .seq's name: not a rename an earlier screen left behind */
    } else if (s && s->magic == RN_MAGIC && s->pending && APP[APP_SCREEN] != SCREEN_KB) {
        if (prev == s->origin && nv[NV_OK]) {
            char text[NAME_MAX + 1];
            int n = 0;
            for (; n < NAME_MAX && nv[NV_TEXT + n]; n++)
                text[n] = (char)nv[NV_TEXT + n];
            text[n] = 0;
            name_set(store_for(s->id), text);
            APP[APP_DIRTY] = 1;
        }
        s->pending = 0;
    }
    return r;
}

/* ---- pads ---- */

/* The pad editing view's header (bl FUN_080a3dec @0x080b89fe): the name, and an id so a tap on it opens the keyboard. The
   knobs are made by then and only the tab bar is left to do: page2.c's second pages finish theirs here */
void pn_header_b2(uint8_t *btn, const char *text)
{
    uint8_t *view = btn - PADVIEW_NAME;
    char name[NAME_MAX + 1];
    fw_label(btn, name_get(store_for(*(uint16_t *)(view + PADVIEW_ID) & 0xffu), name) ? name : text);
    *(uint16_t *)(btn + BTN_ID) = ID_RENAME_PAD;
    p2_built(view);
}

/* The pad editing view's notify (vtable word 0x080f12b4): a click on the header renames the pad; the Direction row's
   edit writes its slice's bits (chopmode_b2.c chop_dir_set); a tab, a selection, and Main+'s knobs: page2.c (they are the ones
   up when the eight-knob page's first is Cutoff). Every message of the pad's pages comes here: the rest goes straight on to stock's */
static __attribute__((noinline)) int pn_click(uint8_t *view, const uint16_t *msg)
{
    if (msg[6] == ID_RENAME_PAD) {
        if (msg[0] == 2)
            rn_open_b2(view, *(uint16_t *)(view + PADVIEW_ID) & 0xffu);
        return 0;
    }
    if (msg[0] == 2)
        p2_click(view, msg[6]);
    return fw_pad_notify(view, msg);
}

/* a row's new value at +0xc: the two messages stock's notify turns into its 0x6e (0x080b9412 .. 0x080b955c) */
static __attribute__((noinline)) int pn_dir(uint8_t *view, const uint16_t *msg)
{
    chop_dir_set(store_for(*(uint16_t *)(view + PADVIEW_ID) & 0xffu), *(const int32_t *)((const uint8_t *)msg + 0xc));
    return fw_pad_notify(view, msg);
}

/* the way there and on: a live edit sends several messages through it, so it costs no more than 2.8's (test_livebench.py) */
__attribute__((naked)) int pn_notify_b2(uint8_t *view __attribute__((unused)), const uint16_t *msg __attribute__((unused)))
{
    __asm__("ldrh r3, [r1]\n"
            "cmp r3, #0x6e\n"                              /* a knob turned */
            "beq 1f\n"
            "bhi 3f\n"
            "sub r2, r3, #0x3c\n"                          /* 0x3c, 0x3d: a row */
            "cmp r2, #1\n"
            "bls 2f\n"
            "subs r3, #1\n"                                /* 1, 2: a touch */
            "cmp r3, #1\n"
            "bls.w %c[click]\n"
            "0: ldr r3, 4f\n"
            "bx r3\n"
            "1: add r2, r0, %[hi]\n"
            "ldrh r2, [r2, %[lo]]\n"
            "tst.w r2, #0x52\n"                            /* the first knob of Main+ (0xeb), Gran (0x17c) or Gran+ (0xaf);
                                                              Main's (4), LFO's (8), LFO+'s (0x1a9) have none of these bits */
            "bne.w %c[knob]\n"
            "b 0b\n"
            "2: ldr r2, [r1, #16]\n"
            "cmp r2, %[dir]\n"
            "beq.w %c[row]\n"
            "b 0b\n"
            "3: cmp.w r3, #0x14e\n"                        /* another knob or row selected: only Main+'s and the Pos page's */
            "bne 0b\n"                                    /* have something of ours to say (page2.c selected) */
            "add r2, r0, %[phi]\n"
            "ldr r3, [r2, %[plo]]\n"
            "cmp r3, #1\n"
            "beq.w %c[select]\n"
            "add r2, r0, %[hi]\n"
            "ldrh r2, [r2, %[lo]]\n"
            "tst.w r2, #0x52\n"
            "bne.w %c[select]\n"
            "b 0b\n"
            ".balign 4\n"
            "4: .word %c[stock]\n"
            :: [hi] "i" (PADVIEW_KNOB1 & ~0xfff), [lo] "i" (PADVIEW_KNOB1 & 0xfff), [knob] "i" (p2_knob), [select] "i" (p2_select),
            [phi] "i" (PADVIEW_PAGE & ~0xfff), [plo] "i" (PADVIEW_PAGE & 0xfff), [dir] "i" (P_DIR),
            [row] "i" (pn_dir), [click] "i" (pn_click), [stock] "i" (0x080b9405));
}

/* What a pad shows in place of stock's text (its sample's name, "   " when empty): its name, or for an empty
   Oscillator / Wavetable pad its shape's / table's name; 0 = stock's text */
static const char *pad_shown(unsigned id, const char *text, char *name)
{
    if (id >= 0x40u || (id & 0xfu) >= 4u)
        return 0;
    void *store = store_for(id);
    return name_get(store, name) ? name : text[0] == ' ' ? chop_rows_label(store) : 0;
}

/* A pad's cell info (bl FUN_0809ad74 @0x080b3f3e, the Pads screen, and NAME_SITES): the name in place of the
   sample's, before the screen cuts or splits it */
void pad_info_b2(uint8_t *app, const uint16_t *ref, char *info)
{
    fw_cell_info(app, ref, info);
    char name[NAME_MAX + 1];
    const char *show = pad_shown(ref[2], info, name);
    for (int i = 0; show && i <= NAME_MAX && (info[i] = show[i]); i++)
        ;
}

/* The Waveform screen's header (FUN_080a54a0, the view at GUI + 0xf4d0: its one instance, FUN_080a5b90 @0x0808be70).
   Stock keeps the cell info's text there and compares it with the last one (view + 0x46c4) to see that a new sample
   came, which refreshes the wave and its Str / Len / loop: so that text stays the sample's, and only the header's two
   label copies (strncpy, 12 or 9 characters: WAVE_SITES) take what the Pads screen shows */
char *wave_name_b2(char *dst, const char *src, unsigned n)
{
    char name[NAME_MAX + 1];
    const char *show = pad_shown(*(const uint16_t *)(GUI_PTR + WAVE_VIEW + WAVE_REF + 4), src, name);
    return fw_strncpy(dst, show ? show : src, n);
}

/* ---- sequences ---- */

/* The status bar's titles (bl FUN_080c89f4 @0x0809c0da "Seq %d", @0x0809c0ca "Seq %d: %c"): the current sequence's
   name, when it has one and it is the one the title counts (n = col + row x 4 + 1 of app + 0x1c, as stock works it) */
static int seq_name_now(int n, char *name)
{
    unsigned id = *(const uint16_t *)(APP + APP_SEQ);
    if ((int)((id & 0xfu) + ((id & 0xffu) >> 4) * 4u + 1u) != n)
        return 0;
    return name_get(store_for(0x100u | (id & 0xffu)), name);
}

int seq_title_b2(char *buf, unsigned size, const char *fmt, int n)
{
    char name[NAME_MAX + 1];
    return seq_name_now(n, name) ? fw_snprintf(buf, size, "%s", name) : fw_snprintf(buf, size, fmt, n);
}

int seq_title_roll_b2(char *buf, unsigned size, const char *fmt, int n, int letter)
{
    char name[NAME_MAX + 1];
    return seq_name_now(n, name) ? fw_snprintf(buf, size, "%s: %c", name, letter) : fw_snprintf(buf, size, fmt, n, letter);
}

/* The Sequence Grid cell's step-dot overlay (vtable word 0x080f169c): stock's dots, then on the full pass a strip along
   the top of the cell (y runs up) with the name, in the sequence's colour when it has one.
   THE DOTS STAY WHOLE (12-21, rendered under Unicorn with the firmware's own drawing): stock's overlay setRect
   (FUN_080c1860, run once by the view's constructor) derives the dot grid from the overlay's rect - row pitch
   (h - 3) / 9 at +0x170, dot height pitch - 1 at +0x16c, the first row at rect y + 6 at +0x160 - and only stock's draw
   FUN_080c18f2 reads them. A named sequence's 9 rows would run under an 11-row strip, so on every full pass these three
   words are set before stock draws: named, pitch 3 and 2-pixel dots from rect y + 4, all 9 rows below the strip;
   unnamed, stock's own values (pixel for pixel stock). Partial passes keep what the last full pass set. setRect itself
   is not re-run: it would ask for a full redraw every frame. The strip is 9 rows tall and 3 pixels clear of the cell's
   edge, so the playing outline (on the edge) and the pink selection double frame (1 and 2 pixels in) stay whole round
   it; 9 characters of a name show. */
#define OV_BASE 0x1b08
#define OV_ROW  0x610
#define OV_COL  0x184
void seqov_draw_b2(uint8_t *ov, const uint8_t *dc)
{
    const uint8_t *view = *(uint8_t *const *)(ov + 0x2c);
    const int32_t *r = (const int32_t *)(ov + 4);
    void *store = 0;
    char name[NAME_MAX + 1];
    int named = 0;
    if (dc[0] && view) {
        uint32_t k = (uint32_t)(ov - (view + OV_BASE)), row = k / OV_ROW, col = (k % OV_ROW) / OV_COL;
        if (row <= 3 && col <= 3) {
            store = store_for(0x100u | row << 4 | col);
            named = name_get(store, name);
        }
        int32_t pitch = named ? 3 : (r[3] - 3) / 9;
        *(int32_t *)(ov + 0x170) = pitch;
        *(int32_t *)(ov + 0x16c) = pitch - 1;
        *(int32_t *)(ov + 0x160) = r[1] + (named ? 4 : 6);
    }
    fw_ov_draw(ov, dc);
    if (!named)
        return;
    int32_t strip[4] = {r[0] + 3, r[1] + r[3] - 12, r[2] - 6, 9}, at[4] = {r[0] + 4, r[1] + r[3] - 11, r[2] - 8, 9};
    unsigned c = padcol_of(store);
    void *canvas = *(void *const *)(dc + 4);
    fw_fill(strip, c ? padcol_index(c, 0) : 2, canvas);
    fw_text(name, at, c ? padcol_label(c, 0) : 15, canvas);
}
