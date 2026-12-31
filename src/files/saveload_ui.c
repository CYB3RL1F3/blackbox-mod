/*
 * .clip and .seq files, and the pages' .clipgrp and .seqgrp (2.10), the screens (saveload.h): the browser on these files,
 * the keyboard for a file's name, SAVE and LOAD in the two pad Mode lists, the messages, the questions, the mark on a
 * sequence that waits. GUI task, flash bank 2: stock at fixed addresses, no memset / memcpy. The other buttons are where
 * their neighbours are built: CLIP in emptypad.c, the Pads page's LOAD and SAVE in grp_ui.c, the Sequence Grid's in
 * seqclip_b2.c, the piano roll's SAVE in euclid.c.
 *
 * THE BROWSER is stock's one view (GUI + 0x13cb8, app screen 8; touchload.c has its map), which lists what the app's
 * filter string asks for (app + 0xe990: "*.wav", or "*.mid" from the MIDI Load). A page's LOAD (slu_pads_browser,
 * slu_seq_browser) writes "*.clip*" / "*.seq*" there, one pad's own (slu_clip_browser) "*.clip": a group there would take
 * the 15 others away. All open the same screen; touchload.c's vtable sends the view's notify and messages here:
 *  - with any other filter both are stock's calls and nothing else, but for one entry: a .clip / .seq name left from the
 *    list before, which Load would take for a sample in the few ms until the WAV list arrives;
 *  - with ours, a show (0xd4) puts this mode's own folder and wanted name where stock keeps the WAV's (view + 0xaca,
 *    + 0xcca) and a hide (0xd3) puts the WAV's back, so the WAV browser opens where it was left. Stock's own show is not
 *    called: it goes to the folder of the pad's sample and refuses a project with no sample slot left, and neither is
 *    asked of these files. The folder starts as \Clips / \Sequences (made by the first save); a folder that lists
 *    nothing on arrival gives way to the card's root. Play is blank and the preview's countdown (+ 0xdcc) never starts,
 *    so nothing here runs once a frame;
 *  - Load on a folder, "^", Delete, the knob and the taps are stock's code. Load on a file is sl_load. "<-" goes to the
 *    screen the browser was opened from (stock's "screen before" is the keyboard after a Rename). File offers Rename and
 *    Delete: stock's menu with its other four entries grey. Rename is ours: stock's gives every file ".wav" and cuts its
 *    name at the first dot.
 * While a file is read, Load, "^" and File do nothing.
 * The same browser is SCRIPT's (2.13, scr_ui.h), with the filter "*.?s": .ts and .js, in \Scripts first. Load has the file
 * loaded by the disk task and the MOD page it was opened from comes back when it has ended, well or not; until then the
 * browser stays, "Loading script" over it past 400 ms, and leaving it chooses nothing.
 *
 * WHERE A LOAD ENDS: a .clip on the screen its LOAD was pressed on, from the empty pad's screen on the pad's Waveform
 * screen, as a WAV; a .seq and the groups on their page; a missing WAV on the screen the LOAD was pressed on. Any other failure
 * leaves the browser as it is, for another choice. Another screen shown meanwhile stays, but the Record page of the pad
 * that got a .clip: its Waveform screen.
 *
 * THE MESSAGES are one widget of ours put in front of the current view's children: drawn in the pass of stock's popups
 * only (the view under it is not drawn again), gone after its time, at the next touch, or with its view.
 *
 * THE QUESTIONS (2.10) are the same widget with two or three of stock's buttons in it. They stay until one is released;
 * any other touch, or another screen, is CANCEL, as in stock's own ("Del x?": a full-screen button behind the box), and so
 * are BACK and a page's key (2.11). The answer is taken in the next frame, not inside the button's own release.
 *   a SAVE whose name is taken: REPLACE (saveload.c: the old file is there until the new one is whole), KEEP BOTH (" 2"
 *   after the name, what 2.8 did without a word), CANCEL. Nothing is written before the answer; what is saved is the pad
 *   or the page as it is then
 *   a .clipgrp over pads that are not all empty, when they could not be kept for UNDO (SL_E_NOUNDO: a full card, ..)
 *   a page's COLOR (2.11): CANCEL, YES on its right, and the swatches of colmenu.c in place of the text
 *   FILE on an FX's page (2.11): SAVE, LOAD, UNDO
 *
 * THE WAITING MARK: the cell's step-dot overlay gets a vtable copy whose draw adds a strip. Set when a .seq (or all 16 of
 * a .seqgrp) starts to wait, back to stock's when it has ended: one full redraw each, nothing in between but one fill in
 * the popups' passes.
 */
#include <stdint.h>
#include "files/saveload.h"
#include "name/name.h"
#include "padcolour/colmenu.h"
#include "fx/fxfile.h"
#include "scripts/scr_ui.h"

#define FN(a) ((a) | 1u)
#define APP ((uint8_t *)0x24020088u)
#define APP_PAD 0x14u              /* u16: the pad selected */
#define APP_PROJECT 0x8ca0u        /* a string object */
#define APP_SCREEN 0x8ca4u
#define APP_FILTER 0xe990u         /* the browser's filter */
#define APP_FILTER_END 0xea8fu
#define SCR_RECORD 4
#define SCR_WAVE 6
#define SCR_BROWSER 8
#define SCR_KB 0x10
#define SCR_GRID 0x2c
#define GUI_PTR (*(uint8_t *const volatile *)0x24002e6cu)
#define GUI_FINGERS 0x214u         /* i16 */
#define GUI_VIEW 0x2b4u            /* the screen holder's current view */
#define GUI_DRAW 0x2b8u            /* ... and what it wants drawn: the view, the popups */
#define GUI_BROWSER 0x13cb8u
#define GUI_KB 0x19de8u
#define GUI_GRID 0x39f90u
#define GUI_RECORD 0x3010u
#define REC_RUNS 0xa24u            /* its view is recording */
#define GUI_WAVE 0xf4d0u
#define GUI_PADEDIT 0x732d8u
#define TAG 0x080cfba4u

/* the browser's view */
#define V_FOLDER 0xacau
#define V_RENAMING 0xac8u          /* stock's Rename / Save As left for the keyboard (2 bytes) */
#define V_OLD 0xbcau               /* the name before a Rename */
#define V_WANT 0xccau              /* the entry to select when the list has come */
#define V_PREVIEW 0xdccu           /* frames until the entry is played, -1: never */
#define V_SEL 0x6e8u
#define V_ROWS 0x3b4u
#define ROW_SIZE 0x58u
#define V_NOSLOT 0x674u            /* "no sample slot left" in place of the list */
#define V_BAR 0x2254u              /* the selection's bar */
#define V_UP 0x844u
#define V_FILE 0x8e4u
#define V_PLAY 0x984u
#define V_LOAD 0xa24u
#define V_MENU 0xdd0u
#define ID_LOAD 0x13
#define ID_UP 0x55
#define ID_BACK 0xc0
#define ID_FILE 0x127
#define ID_DELETE 0x128
#define ID_RENAME 0x129
#define ID_LOADALL 0x13a
#define ENTRIES 6                  /* File's buttons, the popup's first */
#define MSG_DELETE 0x12d           /* the confirm box's yes */

#define W_HIDDEN 0x30u
#define W_DIRTY 0x31u              /* ... + 1: in the popups' pass */
#define W_PARENT 0x2cu
#define W_BOX 0x04u
#define W_ID 0x14u
#define B_INK 0x87u                /* a button's text colour */
#define B_ON 0x96u                 /* a button is on */
#define B_ENABLED 0x9cu
#define NV_TEXT 0x31u

typedef void (*vfn)(void);
typedef int (*msg_fn)(uint8_t *w, const void *msg);
typedef void (*draw_fn)(uint8_t *w, const uint8_t *dc);
typedef void (*flag_fn)(uint8_t *w, int on);
typedef void (*label_fn)(uint8_t *w, const char *text);
typedef void (*child_fn)(uint8_t *parent, uint8_t *w);
typedef void (*rect_fn)(uint8_t *w, const int32_t *rect);
typedef void (*paint_fn)(const int32_t *rect, int colour, void *canvas);
typedef void (*text_fn)(const char *text, const int32_t *rect, int colour, void *canvas);
#define fw_br_notify ((msg_fn)FN(0x080b3194))
#define fw_br_message ((msg_fn)FN(0x080b2e28))
#define fw_br_labels ((void (*)(uint8_t *))FN(0x080b2df0))         /* the path, "^" */
#define fw_list ((void (*)(uint8_t *, const char *))FN(0x08097b98))   /* (app, folder): the list is asked for */
#define LIST ((void *)0x2401f7f4u)
#define LIST_COUNT (*(const volatile uint32_t *)0x2401f7f4u)
#define fw_entry ((int (*)(void *, uint32_t, char *))FN(0x0804290c))  /* entry i's name, at most 255 characters */
#define STR_PLAY ((const char *)0x080ce5c0u)
#define fw_rename ((void (*)(uint8_t *, const char *, const char *))FN(0x080a13c0))   /* the pads' samples, the card */
#define fw_preview_off ((void (*)(uint8_t *))FN(0x08097bac))
#define fw_set_screen ((void (*)(uint8_t *, int, int, int))FN(0x0809eaec))
#define fw_post ((msg_fn)FN(0x080aed14))                           /* a view's message to the app */
#define fw_kb_text ((label_fn)FN(0x080c42ac))
#define fw_kb_ok ((int (*)(uint8_t *, char *))FN(0x080c4758))      /* 1 = Enter; its text (256 bytes) */
#define fw_btn_label ((label_fn)FN(0x080a3dec))
#define fw_btn_on ((flag_fn)FN(0x080a3e00))
#define fw_btn_enable ((void (*)(uint8_t *, int, int))FN(0x080a3f0c))
#define fw_btn_font ((flag_fn)FN(0x080a3ea6))
#define fw_label ((label_fn)FN(0x080c3b98))
#define fw_menu_enable ((void (*)(uint8_t *, int, int))FN(0x080bd566))
#define fw_menu_hide ((flag_fn)FN(0x080bd24c))
#define fw_widget ((void (*)(uint8_t *))FN(0x080aec08))            /* the base widget's constructor */
#define fw_child_add ((child_fn)FN(0x080aec44))
#define fw_child_off ((child_fn)FN(0x080aec62))
#define fw_child_front ((child_fn)FN(0x080aec90))
#define fw_fill ((paint_fn)FN(0x0808ea22))
#define fw_text8 ((text_fn)FN(0x0808f23c))                         /* 6 x 8 */
#define fw_text16 ((text_fn)FN(0x0808ee54))                        /* 12 x 16 */
#define fw_btn_new ((void (*)(uint8_t *))FN(0x080a3d34))           /* a stock button, 0xa0 bytes */
#define fw_btn_over ((flag_fn)FN(0x080a3772))                      /* ... drawn in the popups' pass, as stock's box has its */
#define fw_children ((draw_fn)FN(0x080aeaf8))                      /* a widget's children drawn */
#define fw_tick ((uint32_t (*)(void))FN(0x0807794c))               /* ms */
#define fw_str ((const char *(*)(const void *))FN(0x080460ba))
#define VT(w) (*(const uint32_t *const *)(w))
#define I32(w, o) (*(int32_t *)((w) + (o)))
#define PARENT(w) (*(uint8_t **)((w) + W_PARENT))

uint8_t *j3_block_b2(void);
void grp_install(uint8_t *gui);                     /* grp_ui.c */
int pad_empty_b2(const void *name);                 /* emptypad.c */
void *store_for(unsigned id);                       /* rename.c */
void seqov_draw_b2(uint8_t *ov, const uint8_t *dc);
const char *chop_rows_label(const void *store);     /* chopmode_b2.c: an Oscillator's Shape, a Wavetable's Wave, or 0 */
void sc_load_label(uint8_t *gui);                   /* seqclip_b2.c */

/* ---- the state */
#define LINES 9
#define SMALL 52                   /* characters of the small font in a line, 26 of the big one */
#define KEPT 64
struct ui {
    union {
        struct {
            uint8_t run;           /* RUN_*: the request under way */
            uint8_t wait;          /* a .seq waits for its start (1), a .seqgrp (2) */
            uint8_t msg;           /* 1: a message to put up, 2: it is up */
            uint8_t kb;            /* the keyboard is up for a SAVE's name */
        };
        uint32_t any;              /* 0: nothing to do in a frame */
    };
    uint8_t in;                    /* SL_GRID + 1: the browser is shown with one of ours */
    uint8_t first, fell;           /* the list after a show has yet to come; it was empty: the root instead, not chosen
                                      until a file of it is used or a folder opened */
    uint8_t ren;                   /* the keyboard is up for a Rename */
    uint8_t play;                  /* the WAV browser's Play was on */
    uint8_t looked, look[ENTRIES][2]; /* ... and its File entries' colour and state, put aside once ours are grey */
    uint8_t known[2];              /* the mode's folder is dir[], not yet \Clips / \Sequences */
    uint8_t kind, from;            /* the request's kind; the screen the browser was opened from */
    uint16_t id, marks;            /* the request's pad / sequence; the sequences that wait (bit row * 4 + col) */
    uint16_t to;                   /* what the browser loads into */
    uint16_t kid;                  /* the SAVE's */
    uint8_t kkind, kfrom;
    uint8_t tap, lines;            /* the message: no finger has been down since it came; its lines */
    uint32_t since;                /* the request's start */
    uint32_t life, up;             /* the message's time (0: until the request ends), its start */
    uint32_t box[0x34 / 4];        /* its widget */
    uint16_t big;                  /* bit i: line i in the big font */
    char line[LINES][SMALL + 1];
    char sel[2][KEPT];             /* the entry each mode was left on */
    char wav_want[256];
};
_Static_assert(sizeof(struct ui) <= SL_CLIP - SL_UI, "saveload.h gives saveload_ui.c SL_UI .. SL_CLIP");
#define DIR(st, k) ((char *)(st) + SL_UI2 + (k) * 256u)            /* each mode's folder; 2: the WAV's, put aside */
_Static_assert(SL_UI2 + 3u * 256u <= SL_UI3, "... and SL_UI2");
enum { RUN_NONE, RUN_SAVE, RUN_LOAD, RUN_SCRIPT };

/* the questions and the groups (2.10) */
#define STEM_MAX 31u               /* the keyboard's */
enum { ASK_NOTHING, ASK_NAME, ASK_PADS, ASK_COLOR, ASK_FX };
struct ui3 {
    uint8_t ask;                   /* ASK_*: the box is a question */
    uint8_t answer;                /* the button released, + 1 */
    uint8_t kind, _r;              /* what waits for it: SL_K_*, its id */
    uint16_t id, _r2;
    int32_t box[4];                /* the box; its widget takes the whole screen's touches */
    uint32_t of[2];                /* the project group[] belongs to (its name's sum) */
    char group[2][STEM_MAX + 1u];  /* the group last loaded or saved on each page */
    char stem[STEM_MAX + 1u];      /* the name asked for */
    char path[256];                /* the .clipgrp / .seqgrp chosen */
    char was[STEM_MAX + 1u];       /* group[0] before the last .clipgrp: UNDO's */
    struct colmenu col;            /* COLOR's */
    uint32_t keys;                 /* the unit's keys pressed before the box came up (KEY_RING's count) */
};
_Static_assert(sizeof(struct ui3) <= SL_CLIPS - SL_UI3, "... and SL_UI3");
#define UI3(u) ((struct ui3 *)(ST(u) + SL_UI3))
#define BTN_BYTES 0xa0u
#define BTN(u, i) (ST(u) + SL_UI4 + (unsigned)(i) * BTN_BYTES)
_Static_assert(SL_UI4 + 3u * BTN_BYTES <= SL_BYTES, "... and SL_UI4");

static struct ui *ui(int take)
{
    uint8_t *st = sl_state(take);
    return st ? (struct ui *)(st + SL_UI) : 0;
}
#define ST(u) ((uint8_t *)(u) - SL_UI)

static const char ext[SL_KINDS][9] = {".clip", ".seq", ".clipgrp", ".seqgrp", ".fx1"};

/* ---- the browser's modes: SL_GRID's three and SCRIPT's, whose files are read by scr_load.c, not by saveload.c */
#define GRID_FX 2u
#define GRID_SCRIPT 3u
#define KIND_SCRIPT ((int)SL_KINDS)                    /* what a .ts or .js is, beside SL_K_* */
static const char *const first_folder[] = {"\\Clips", "\\Sequences", "\\FX", "\\Scripts"};

static struct fxf *fx_files(struct ui *u)
{
    return (struct fxf *)(ST(u) + SL_FX);
}

static struct script_choice *script_files(struct ui *u)
{
    return (struct script_choice *)(void *)(ST(u) + SL_SCRIPT);
}

/* folder_at() is the one this mode was left in, not yet its first one */
static uint8_t *known(struct ui *u, unsigned grid)
{
    if (grid == GRID_SCRIPT)
        return &script_files(u)->known;
    return grid == GRID_FX ? &fx_files(u)->known : &u->known[grid];
}

/* .. 256 bytes */
static char *folder_at(struct ui *u, unsigned grid)
{
    if (grid == GRID_SCRIPT)
        return script_files(u)->folder;
    return grid == GRID_FX ? fx_files(u)->dir : DIR(ST(u), grid);
}

/* the entry this mode was left on, KEPT bytes; an FX's, 0 .. 3, has its own */
static char *entry_at(struct ui *u, unsigned grid, unsigned id)
{
    if (grid == GRID_SCRIPT)
        return script_files(u)->entry;
    return grid == GRID_FX ? fx_files(u)->sel[id & 3u] : u->sel[grid];
}
_Static_assert(sizeof(((struct script_choice *)0)->entry) == KEPT, "scr_ui.h's as the others");
_Static_assert(SL_SCRIPT + sizeof(struct script_choice) <= SL_SEQS, "saveload.h gives scr_ui.h SL_SCRIPT .. SL_SEQS");

/* ---- strings */
static unsigned len(const char *s)
{
    unsigned n = 0;
    while (s[n])
        n++;
    return n;
}

static unsigned put(char *to, unsigned at, unsigned room, const char *s)
{
    while (*s && at + 1u < room)
        to[at++] = *s++;
    to[at] = 0;
    return at;
}
#define COPY(to, s) put(to, 0, sizeof(to), s)

static int same(const char *a, const char *b)      /* the card's names: capitals or not */
{
    for (;; a++, b++) {
        unsigned x = (uint8_t)*a, y = (uint8_t)*b;
        if (x - 'A' < 26u)
            x += 32u;
        if (y - 'A' < 26u)
            y += 32u;
        if (x != y)
            return 0;
        if (!x)
            return 1;
    }
}

static int dot_of(const char *s)                    /* the last dot, or the end */
{
    int d = -1, n = 0;
    for (; s[n]; n++)
        if (s[n] == '.')
            d = n;
    return d < 0 ? n : d;
}

static int kind_of(const char *name)                /* SL_K_* or KIND_SCRIPT by its ending, -1: another file */
{
    int k = SL_KINDS - 1;
    char e[6];
    if (scru_is_script(name))
        return KIND_SCRIPT;
    put(e, 0, sizeof e, name + dot_of(name));
    if (e[0] && e[1] && e[2] && e[3] >= '1' && e[3] <= '4')
        e[3] = '1';                                    /* .fx1 .. .fx4 */
    if (same(e, ext[SL_K_FX]))
        return SL_K_FX;
    while (--k >= 0 && !same(name + dot_of(name), ext[k]))
        ;
    return k;
}

static int is_kind(const char *name, unsigned grid)  /* one of the files of a mode */
{
    int k = kind_of(name);
    if (k == KIND_SCRIPT)
        return grid == GRID_SCRIPT;
    return k >= 0 && SL_GRID((unsigned)k) == grid;
}

/* ---- the messages */
static uint8_t *view_now(void)
{
    uint8_t *gui = GUI_PTR;
    return gui ? *(uint8_t **)(gui + GUI_VIEW) : 0;
}

static void box_off(struct ui *u)
{
    uint8_t *w = (uint8_t *)u->box, *at = PARENT(w);
    u->msg = 0;
    cm_close(&UI3(u)->col);
    if (!at)
        return;
    fw_child_off(at, w);
    if (at == view_now())
        GUI_PTR[GUI_DRAW + 1] = 1;
}

static void line(struct ui *u, int big, const char *a, const char *b)
{
    if (u->lines == LINES)
        return;
    char *l = u->line[u->lines];
    unsigned room = (big ? SMALL / 2 : SMALL) + 1u;
    put(l, put(l, 0, room, a), room, b);
    u->big = (uint16_t)((u->big & ~(1u << u->lines)) | (unsigned)big << u->lines);
    u->lines++;
}

/* a name, whole, and what follows it: on one line, on two (cut at a blank when the rest fits then too), or on as many of
   the small font as it takes */
static void name_lines(struct ui *u, const char *name, const char *tail)
{
    char all[256 + 8];
    unsigned n = put(all, put(all, 0, 256, name), sizeof all, tail), big = n <= SMALL, one = big ? SMALL / 2 : SMALL;
    if (big && n > one)
        for (unsigned i = one; i && n - i - 1u <= one; i--)
            if (all[i] == ' ') {
                all[i] = 0;
                line(u, 1, all, "");
                line(u, 1, all + i + 1, "");
                return;
            }
    for (unsigned at = 0; at < n; at += one)
        line(u, (int)big, all + at, "");
}

static void say(struct ui *u, uint32_t life)         /* the lines are there */
{
    box_off(u);
    UI3(u)->ask = ASK_NOTHING;
    u->life = life;
    u->msg = 1;
}

#define SHORT 2000u
#define LONG 5000u

static void say1(struct ui *u, const char *text, uint32_t life)
{
    u->lines = 0;
    line(u, 1, text, "");
    say(u, life);
}

/* stock's own question is up on this view: the file browsers' Delete */
#define QUESTION_VT 0x080f0044u
#define FIRST_CHILD 0x18u
#define NEXT_CHILD 0x20u
static int stock_asks(const uint8_t *view)
{
    const uint8_t *w = view ? *(const uint8_t *const *)(view + FIRST_CHILD) : 0;
    for (; w; w = *(const uint8_t *const *)(w + NEXT_CHILD))
        if (*(const uint32_t *)w == QUESTION_VT && !w[W_HIDDEN])
            return 1;
    return 0;
}

/* scr_ui.c, for a script's error: a message can come up now. Not over another one, a file under way that will have one,
   a question, the keyboard; nor while a project comes, which takes what is on the screen away */
int slu_free(void)
{
    const struct ui *u = ui(0);
    if (u && (u->msg || u->run))
        return 0;
    return APP[APP_SCREEN] != SCR_KB && !sl_big() && !stock_asks(view_now());
}

/* .. a script's error: its file, and in the small font why */
void slu_script_error(const char *file, const char *why)
{
    struct ui *u = ui(1);
    if (!u)
        return;
    u->lines = 0;
    line(u, 1, "Error caught from script", "");
    name_lines(u, file, ".");
    line(u, 1, "Please check.", "");
    line(u, 0, why, "");
    say(u, LONG);
}

int slu_tell(const char *a, const char *b)
{
    struct ui *u = ui(1);
    if (!u || sl_big())                                /* (what is on the screen now goes when the project comes) */
        return 0;
    u->lines = 0;
    line(u, 1, a, "");
    for (;; b++) {                                     /* b: a line, or some with a \n between */
        char l[SMALL / 2 + 1];
        unsigned n = 0;
        for (; *b && *b != '\n'; b++)
            if (n + 1u < sizeof l)
                l[n++] = *b;
        l[n] = 0;
        line(u, 1, l, "");
        if (!*b)
            break;
    }
    say(u, LONG);
    return 1;
}

static const char *base_name(const char *path)
{
    const char *b = path;
    for (; *path; path++)
        if (*path == '\\' || *path == '/')
            b = path + 1;
    return b;
}

static void say_end(struct ui *u, unsigned kind, unsigned op, unsigned status, const struct sl_res *r)
{
    u->lines = 0;
    if ((status == SL_E_WAV || status == SL_SOME) && r) {
        if (status == SL_SOME) {                       /* a .clipgrp: in, and these pads are silent */
            line(u, 1, r->undo == 1 ? "Undone, not found:" : "Loaded, not found:", "");
            name_lines(u, base_name(r->name), "");
        } else {
            line(u, 1, "Impossible to load", "");
            name_lines(u, base_name(r->name), " file:");
            line(u, 1, "file not found on device", "");
        }
        if (r->more) {
            char t[8], *p = t + sizeof t;
            unsigned n = r->more;
            *--p = 0;
            do
                *--p = (char)('0' + n % 10u);
            while (n /= 10u);
            *--p = ' ';
            *--p = '+';
            line(u, 1, p, " more");
        }
        say(u, LONG);
        return;
    }
    if (status == SL_OK) {                             /* a save */
        if (len(r->name) + 7u <= SMALL / 2)
            line(u, 1, "Saved: ", r->name);
        else {
            line(u, 1, "Saved:", "");
            name_lines(u, r->name, "");
        }
        say(u, SHORT);
        return;
    }
    static const char *const text[2][9] = {
        {0, 0, "Busy, try again", "Not enough free memory", "Not saved: card error", "Not saved: card full", "Not saved",
         0, "Not saved"},
        {0, 0, "Busy, try again", "Not enough free memory", "Not loaded: card error", "Not loaded: card error", 0,
         0, "Too many Multisample files"},
    };
    const char *t = status < 9u ? text[op == SL_LOAD][status] : 0;
    if (op == SL_LOAD && status == SL_E_BUSY && SL_GRID(kind) == 1u && u->wait)
        t = u->wait > 1 ? "16 sequences already wait" : "A sequence already waits";
    if (t)
        line(u, 1, t, "");
    else
    {
        char e[9];
        COPY(e, ext[kind]);
        if (kind == SL_K_FX)
            e[3] = (char)('1' + (u->id & 3u));
        line(u, 1, "Not a valid ", e);
    }
    if (op == SL_LOAD && status == SL_E_BAD)
        line(u, 1, "file", "");
    say(u, SHORT);
}

/* the box's text, from the line y down */
static void lines_draw(const struct ui *u, const int32_t *r, int32_t y, int roomy, void *canvas)
{
    for (int i = 0; i < u->lines; i++) {
        int big = u->big >> i & 1;
        int32_t n = (int32_t)len(u->line[i]) * (big ? 12 : 6), h = roomy ? 30 : big ? 20 : 11;
        y -= h;
        int32_t at[4] = {r[0] + (r[2] - n) / 2, y + (h - (big ? 16 : 8)) / 2, n, big ? 16 : 8};
        (big ? fw_text16 : fw_text8)(u->line[i], at, 15, canvas);
    }
}

/* the widget: the box and its lines, in the popups' pass */
#define BOX_X 4
#define BOX_W 312
#define BOX_TOP 126                /* under the header and the Record page's meters */
static void box_draw(uint8_t *w, const uint8_t *dc)
{
    const struct ui *u = (const struct ui *)(w - __builtin_offsetof(struct ui, box));
    if (!dc[1])
        return;
    void *canvas = *(void *const *)(dc + 4);
    const int32_t *r = (const int32_t *)(w + W_BOX);
    int32_t in[4] = {r[0] + 2, r[1] + 2, r[2] - 4, r[3] - 4};
    fw_fill(r, 2, canvas);
    fw_fill(in, 1, canvas);
    int roomy = r[3] == 30 * u->lines;
    lines_draw(u, r, r[1] + r[3] - (roomy ? 0 : 4), roomy, canvas);
}

/* stock's base widget, with its own draw, and a finger on it stays on it */
static const vfn box_vt[14] = {
    (vfn)0x080aeb45, (vfn)box_draw,   (vfn)0x080aeb1d, (vfn)0x080aebab, (vfn)0x080a370d,
    (vfn)0x080a3315, (vfn)0x080a370f, (vfn)0x080a3323, (vfn)0x080a3715, (vfn)0x080a3317,
    (vfn)0x080aeb5f, (vfn)0x080a331b, (vfn)0x080aec05, (vfn)0x080a3321};

/* ---- a question: its text over its buttons, each a cell of its own as in stock's box */
#define EDGE 2                     /* the box's edge, and what is between two cells */
#define ASK_BTN_H 40               /* stock's OK */
#define ID_ASK 0x7efu              /* + 0 REPLACE, 1 KEEP BOTH, 2 CANCEL */
enum { REPLACE, KEEP_BOTH, CANCEL, AWAY };  /* AWAY: a touch no button had, or the screen is gone */
enum { M_SAVE, M_LOAD, M_UNDO };   /* an FX's FILE */

static void ask_draw(uint8_t *w, const uint8_t *dc)
{
    const struct ui *u = (const struct ui *)(w - __builtin_offsetof(struct ui, box));
    const int32_t *r = UI3(u)->box;
    if (dc[1]) {
        void *canvas = *(void *const *)(dc + 4);
        const int32_t y = r[1] + ASK_BTN_H + 2 * EDGE, h = r[3] - ASK_BTN_H - 3 * EDGE;
        const int32_t text[4] = {r[0] + EDGE, y, r[2] - 2 * EDGE, h};
        const int roomy = h >= 30 * u->lines;
        fw_fill(r, 2, canvas);
        fw_fill(text, 1, canvas);
        lines_draw(u, r, y + h - (roomy ? (h - 30 * u->lines) / 2 : 4), roomy, canvas);
    }
    fw_children(w, dc);
}

static void ask_up(uint8_t *w, const int32_t *pt, int finger)      /* a touch no button had */
{
    struct ui *u = (struct ui *)(w - __builtin_offsetof(struct ui, box));
    (void)pt;
    (void)finger;
    if (!UI3(u)->answer)
        UI3(u)->answer = AWAY + 1;
}

static int ask_notify(uint8_t *w, const uint16_t *msg)
{
    struct ui *u = (struct ui *)(w - __builtin_offsetof(struct ui, box));
    unsigned k = msg[6] - ID_ASK;
    if (msg[0] == 2 && k <= CANCEL && !UI3(u)->answer)
        UI3(u)->answer = (uint8_t)(k + 1u);
    return 0;
}

static const vfn ask_vt[14] = {
    (vfn)0x080aeb45, (vfn)ask_draw,   (vfn)0x080aeb1d, (vfn)0x080aebab, (vfn)0x080a370d,
    (vfn)0x080a3315, (vfn)ask_up,     (vfn)0x080a3323, (vfn)0x080a3715, (vfn)0x080a3317,
    (vfn)0x080aeb5f, (vfn)0x080a331b, (vfn)ask_notify, (vfn)0x080a3321};

/* COLOR's: the same, a finger on the swatches */
static void col_draw(uint8_t *w, const uint8_t *dc)
{
    const struct ui *u = (const struct ui *)(w - __builtin_offsetof(struct ui, box));
    if (dc[1])
        cm_draw(&UI3(u)->col, UI3(u)->box, u->line[0], *(void *const *)(dc + 4));
    fw_children(w, dc);
}

static void popups_again(uint8_t *w)
{
    w[W_DIRTY + 1] = 1;
    GUI_PTR[GUI_DRAW + 1] = 1;
}

static void col_down(uint8_t *w, const int32_t *pt, int finger)
{
    struct ui3 *q = UI3((struct ui *)(w - __builtin_offsetof(struct ui, box)));
    (void)finger;
    if (cm_touch(&q->col, q->box, pt, 1))
        popups_again(w);
}

static void col_move(uint8_t *w, const int32_t *pt, int finger)
{
    struct ui3 *q = UI3((struct ui *)(w - __builtin_offsetof(struct ui, box)));
    (void)finger;
    if (cm_touch(&q->col, q->box, pt, 0))
        popups_again(w);
}

static void col_up(uint8_t *w, const int32_t *pt, int finger)
{
    if (UI3((struct ui *)(w - __builtin_offsetof(struct ui, box)))->col.out)
        ask_up(w, pt, finger);
}

static const vfn col_vt[14] = {
    (vfn)0x080aeb45, (vfn)col_draw,   (vfn)0x080aeb1d, (vfn)0x080aebab, (vfn)col_down,
    (vfn)col_move,   (vfn)col_up,     (vfn)0x080a3323, (vfn)0x080a3715, (vfn)0x080a3317,
    (vfn)0x080aeb5f, (vfn)0x080a331b, (vfn)ask_notify, (vfn)0x080a3321};

/* BACK or a page's key since the box is up: on a page of the grid neither changes the screen, or shows the same one again.
   Stock's ring of key events (FUN_080437d4 fills it, the app's loop FUN_08043a84 takes them; an event stays there after) */
#define KEY_RING 0x240021bcu
#define KEY_COUNT (*(const volatile uint32_t *)(KEY_RING + 0x604u))
#define KEY(i) (*(const volatile uint16_t *)(KEY_RING + ((i) & 63u) * 0x18u))
static int left_by_key(struct ui3 *q)
{
    int left = 0;
    for (uint32_t n = KEY_COUNT; q->keys != n; q->keys++)
        left |= KEY(q->keys) == 7u || KEY(q->keys) == 0xf9u;
    return left;
}

/* the buttons in, or (a message) out. h: the text's height */
static void ask_make(struct ui *u, uint8_t *w, int32_t h)
{
    static const char *const text[3] = {"REPLACE", "KEEP BOTH", "CANCEL"};
    static const char *const file[3] = {"SAVE", "LOAD", "UNDO"};
    /* x and width, by ASK_NAME, _PADS, _COLOR (CANCEL on the left, YES on the right), _FX (0: none) */
    static const int16_t place[4][3][2] = {{{0, 96}, {98, 124}, {224, 84}}, {{0, 153}, {0, 0}, {155, 153}},
                                           {{155, 153}, {0, 0}, {0, 153}}, {{0, 101}, {103, 102}, {207, 101}}};
    struct ui3 *q = UI3(u);
    h += ASK_BTN_H + 3 * EDGE;
    q->box[0] = BOX_X;
    q->box[1] = h < BOX_TOP ? BOX_TOP - h : 0;
    q->box[2] = BOX_W;
    q->box[3] = h;
    for (unsigned i = 0; i < 3; i++) {
        uint8_t *b = BTN(u, i);
        const int16_t *x = place[q->ask - ASK_NAME][i];
        if (!x[1])
            continue;
        const int32_t r[4] = {BOX_X + EDGE + x[0], q->box[1] + EDGE, x[1], ASK_BTN_H};
        fw_btn_new(b);
        fw_btn_over(b, 1);
        fw_btn_label(b, i == REPLACE && q->ask == ASK_COLOR ? "YES" : (q->ask == ASK_FX ? file : text)[i]);
        I32(b, W_ID) = (int32_t)(ID_ASK + i);
        fw_btn_font(b, 5);
        ((rect_fn)VT(b)[0x20 / 4])(b, r);
        if (q->ask == ASK_FX && i == M_UNDO && !fx_can_undo(q->id))
            fw_btn_enable(b, 0, 0);
        fw_child_add(w, b);
    }
    q->answer = 0;
    q->keys = KEY_COUNT;
}

static void ask_frame(struct ui *u, uint8_t *now);

static void box_frame(struct ui *u)
{
    uint8_t *gui = GUI_PTR, *now = view_now(), *w = (uint8_t *)u->box;
    if (!now)
        return;
    int fingers = *(const int16_t *)(gui + GUI_FINGERS);
    if (u->msg == 1) {
        unsigned scr = APP[APP_SCREEN];
        /* the app has left the keyboard or the browser, the GUI not yet: the message is for the screen that comes */
        if ((now == gui + GUI_KB && scr != SCR_KB) || (now == gui + GUI_BROWSER && scr != SCR_BROWSER))
            return;
        unsigned ask = UI3(u)->ask;
        if (ask == ASK_COLOR && now != UI3(u)->col.view) {   /* its page is gone already */
            box_off(u);
            return;
        }
        fw_widget(w);                                  /* (new each time: no buttons in it) */
        *(const vfn **)w = ask == ASK_COLOR ? col_vt : ask ? ask_vt : box_vt;
        int32_t h = 0;
        unsigned roomy = u->lines <= (ask ? 2 : 4) && !((u->big + 1u) & ((1u << u->lines) - 1u));
        for (int i = 0; i < u->lines; i++)
            h += roomy ? 30 : u->big >> i & 1 ? 20 : 11;
        h += roomy ? 0 : 8;
        if (ask == ASK_COLOR) {
            h = CM_HEIGHT;
            cm_hold(&UI3(u)->col);
        }
        if (ask)
            ask_make(u, w, h);
        I32(w, W_BOX) = ask ? 0 : BOX_X;
        I32(w, W_BOX + 4) = ask || h >= BOX_TOP ? 0 : BOX_TOP - h; /* (134 with the longest name: a fill below 0 is not cut) */
        I32(w, W_BOX + 8) = ask ? 320 : BOX_W;
        I32(w, W_BOX + 12) = ask ? 240 : h;
        fw_child_add(now, w);
        fw_child_front(now, w);
        w[W_DIRTY + 1] = 1;
        gui[GUI_DRAW + 1] = 1;                         /* the browser and the Pads ask for no popups' pass of their own */
        u->up = fw_tick();
        u->tap = 0;
        u->msg = 2;
        return;
    }
    if (UI3(u)->ask) {
        ask_frame(u, now);
        return;
    }
    if (!fingers)
        u->tap = 1;
    if (PARENT(w) != now || (u->life && ((fingers && u->tap) || fw_tick() - u->up >= u->life)))
        box_off(u);
}

/* ---- the mark on the Sequence Grid's cell that waits */
#define OV_VT 0x080f1698u
/* over the middle of the dots, clear of the name above them and of the progress bar and the pattern's letter under them,
   which stock draws in the popups' pass. From 13 above the overlay's rect 12 rows are whole rows of dots, the named cell's
   (4 above it, a row every 3) as the others' (6, every 4). The dots that light up as the sequence plays are of the popups'
   pass too: it leaves the strip's place empty */
#define OV_STRIP_Y 13
#define OV_STRIP 12
static void wait_draw(uint8_t *ov, const uint8_t *dc)
{
    seqov_draw_b2(ov, dc);
    const int32_t *r = (const int32_t *)(ov + W_BOX);
    void *canvas = *(void *const *)(dc + 4);
    int32_t strip[4] = {r[0] + 3, r[1] + OV_STRIP_Y, r[2] - 6, OV_STRIP};
    int32_t at[4] = {r[0] + (r[2] - 7 * 6) / 2, r[1] + OV_STRIP_Y + (OV_STRIP - 8) / 2, 7 * 6, 8};
    if (dc[1])
        fw_fill(strip, 0, canvas);
    if (!dc[0])
        return;
    fw_fill(strip, 5, canvas);
    fw_text8("WAITING", at, 2, canvas);
}

/* stock's 0x080f1698 (its draw word is rename.c's seqov_draw_b2 with bank 2 live) */
static const vfn wait_vt[14] = {
    (vfn)0x080c18cd, (vfn)wait_draw,  (vfn)0x080aeb1d, (vfn)0x080aebab, (vfn)0x080a370d,
    (vfn)0x080a3315, (vfn)0x080a370f, (vfn)0x080a3711, (vfn)0x080c1861, (vfn)0x080a3317,
    (vfn)0x080aeb5f, (vfn)0x080a331b, (vfn)0x080c18ed, (vfn)0x080c18f1};

static void wait_mark(unsigned marks, int on)
{
    uint8_t *gui = GUI_PTR;
    unsigned done = 0;
    for (unsigned i = 0; gui && marks >> i; i++) {
        const void **vt = (const void **)(gui + GUI_GRID + 0x1b08u + (i >> 2) * 0x610u + (i & 3u) * 0x184u);
        if (!(marks >> i & 1u) || *vt != (on ? (const void *)OV_VT : (const void *)wait_vt))
            continue;
        *vt = on ? (const void *)wait_vt : (const void *)OV_VT;
        done = 1;
    }
    if (done && view_now() == gui + GUI_GRID)
        gui[GUI_DRAW] = gui[GUI_DRAW + 1] = 1;
}

/* the sequences of a request that wait for their start: bit row * 4 + col */
static unsigned waiting(unsigned kind, unsigned id)
{
    unsigned marks = 0;
    for (unsigned i = 0; SL_GRID(kind) == 1u && i < 16u; i++) {
        unsigned c = 0x100u | (i >> 2) << 4 | (i & 3u);
        if ((SL_GROUP(kind) || c == id) && sl_waiting(SL_K_SEQ, c))
            marks |= 1u << i;
    }
    return marks;
}

/* ---- a request's end */
static void land(struct ui *u, int ok)
{
    /* "<-" while it was read, and the pad's Record page is up (not recording): the pad is no longer empty */
    unsigned pad = *(const uint16_t *)(APP + APP_PAD), grid = SL_GRID(u->kind), all = SL_GROUP(u->kind);
    if (ok && !grid && APP[APP_SCREEN] == SCR_RECORD && !GUI_PTR[GUI_RECORD + REC_RUNS]
        && (all ? pad < 0x40u && !pad_empty_b2((const uint8_t *)store_for(pad) + 0x18) : pad == u->id)) {
        fw_set_screen(APP, SCR_WAVE, 0, 0);
        return;
    }
    if (APP[APP_SCREEN] != SCR_BROWSER || u->in != grid + 1 || (!all && u->to != u->id))
        return;                                        /* the browser was left meanwhile */
    unsigned scr = grid == 1u ? SCR_GRID : ok && u->from == SCR_RECORD ? SCR_WAVE : u->from;
    fw_set_screen(APP, (int)scr, 0, 0);
}

static void loading_off(struct ui *u)
{
    u->run = RUN_NONE;
    if (u->msg && !u->life)
        box_off(u);
}

/* the browser is left: a script that still loads is not chosen */
static void script_off(struct ui *u)
{
    if (u->run != RUN_SCRIPT)
        return;
    loading_off(u);
    scru_drop();
}

static const char *folder_of(struct ui *u, unsigned grid)
{
    return *known(u, grid) ? folder_at(u, grid) : first_folder[grid];
}

static const char *project(void)                    /* its folder's name */
{
    return base_name(fw_str(APP + APP_PROJECT));
}

static uint32_t sum(const char *s)
{
    uint32_t h = 2166136261u;
    while (*s)
        h = (h ^ (uint8_t)*s++) * 16777619u;
    return h;
}

/* the name the page's SAVE proposes next, while this project is open */
static void group_is(struct ui *u, unsigned grid, const char *file)
{
    unsigned n = (unsigned)dot_of(file);
    put(UI3(u)->group[grid], 0, n < STEM_MAX ? n + 1u : STEM_MAX + 1u, file);
    UI3(u)->of[grid] = sum(project());
}

static void loaded(struct ui *u, const struct sl_res *r)
{
    char *g = UI3(u)->group[0], *was = UI3(u)->was;
    if (r->undo == 1) {                                /* (of a .clip's: the name was not touched) */
        if (*was)
            put(g, 0, STEM_MAX + 1u, *was == 1 ? "" : was);
        *was = 0;
    } else if (SL_GROUP(r->kind)) {
        if (!SL_GRID(r->kind))
            put(was, 0, STEM_MAX + 1u, *g && UI3(u)->of[0] == sum(project()) ? g : "\1");
        group_is(u, SL_GRID(r->kind), base_name(UI3(u)->path));
    } else if (r->kind == SL_K_CLIP)
        *was = 0;
    if (r->status == SL_SOME)
        say_end(u, r->kind, SL_LOAD, SL_SOME, r);
    else if (r->undo == 2 && r->kind == SL_K_CLIP)       /* (a .clipgrp: it was asked, or there was nothing to keep) */
        say1(u, "Loaded, no UNDO: card", LONG);          /* (full, or it did not write) */
}

static void ask(struct ui *u, unsigned what, unsigned kind, unsigned id, const char *name, unsigned why)
{
    struct ui3 *q = UI3(u);
    u->lines = 0;
    name_lines(u, name, "");
    if (what == ASK_PADS)
        line(u, 1, "No UNDO: ", why == SL_E_FULL ? "card full" : why == SL_E_ROOM ? "memory full" : "card error");
    line(u, 1, what == ASK_NAME ? "exists already" : "Replace all 16 pads?", "");
    say(u, 0);
    q->kind = (uint8_t)kind;
    q->id = (uint16_t)id;
    q->ask = (uint8_t)what;
}

static void ended(struct ui *u, const struct sl_res *r)
{
    unsigned k = SL_GRID(r->kind), group = SL_GROUP(r->kind);
    if (u->run && r->kind == u->kind && r->id == u->id && r->op == (u->run == RUN_LOAD ? SL_LOAD : SL_SAVE)) {
        loading_off(u);
        if (r->op == SL_LOAD && (r->status == SL_OK || r->status == SL_SOME)) {
            if (r->undo != 1)
                land(u, 1);
            loaded(u, r);
            return;
        }
        if (r->status == SL_E_EXISTS) {
            ask(u, ASK_NAME, r->kind, r->id, r->name, 0);
            return;
        }
        if (r->status == SL_E_NOUNDO) {
            ask(u, ASK_PADS, r->kind, r->id, base_name(UI3(u)->path), r->more);
            return;
        }
        if (r->status == SL_OK) {                    /* saved: LOAD opens on it */
            if (!*known(u, k))
                put(folder_at(u, k), 0, 256, folder_of(u, k));
            *known(u, k) = 1;
            put(entry_at(u, k, r->id), 0, KEPT, r->name);
            if (group)
                group_is(u, k, r->name);
        } else if (r->status == SL_E_WAV)
            land(u, 0);
        say_end(u, r->kind, r->op, r->status, r);
        return;
    }
    /* a .seq that waited: started, or taken away by a project load (nothing to tell), or it failed at the last */
    if (k == 1u) {
        u->wait = 0;
        wait_mark(u->marks, 0);
    }
    if (r->status == SL_OK || r->status == SL_SOME)
        loaded(u, r);
    else if (r->status != SL_E_BUSY)
        say_end(u, r->kind, r->op, r->status, r);
}

/* the file of ours that is read takes more than a blink */
#define BLINK 400u
static void say_under_way(struct ui *u, const char *text)
{
    if (!u->msg && fw_tick() - u->since > BLINK)
        say1(u, text, 0);
}

/* a script chosen in the browser: the MOD page comes back once it has ended, well or not (scr_ui.c tells the error there) */
static void script_result(struct ui *u)
{
    const unsigned state = scru_loads();
    if (state == SCRIPT_LOADS) {
        say_under_way(u, "Loading script");
        return;
    }
    loading_off(u);
    if (state == SCRIPT_THERE)
        scru_home();
}

static __attribute__((noinline)) void results(struct ui *u)
{
    struct sl_res r;
    if (sl_result(&r)) {
        ended(u, &r);
        return;
    }
    if (!u->run)
        return;
    if (u->run == RUN_SCRIPT) {
        script_result(u);
        return;
    }
    if (!sl_busy()) {
        if (u->run == RUN_SAVE) {
            loading_off(u);
            return;
        }
        unsigned marks = waiting(u->kind, u->id);
        if (marks) {
            loading_off(u);                            /* read, and it waits for the loop's start, the group for the bar */
            u->wait = SL_GROUP(u->kind) ? 2 : 1;
            wait_mark(u->marks = (uint16_t)marks, 1);
            land(u, 1);
            return;
        }                                              /* (read, and going in: a .seq in the next block, a clip once its
                                                          pad has faded out. sl_result tells: no other screen before) */
    }
    say_under_way(u, u->run == RUN_LOAD ? "Loading..." : "Saving...");
}

static __attribute__((noinline)) void ui_frame(struct ui *u)
{
    if (u->kb && APP[APP_SCREEN] != SCR_KB)
        u->kb = 0;                                     /* left by a key of the unit: no SAVE */
    if (u->run | u->wait)
        results(u);
    if (u->msg)
        box_frame(u);
}

void slu_frame(uint8_t *st)
{
    struct ui *u = (struct ui *)(st + SL_UI);
    if (u->any)
        ui_frame(u);
}

static void started(struct ui *u, unsigned run, unsigned kind, unsigned id, int r)
{
    if (r == SL_WAIT) {
        u->run = (uint8_t)run;
        u->kind = (uint8_t)kind;
        u->id = (uint16_t)id;
        u->since = fw_tick();
    } else if (r != SL_OK)
        say_end(u, kind, run == RUN_LOAD ? SL_LOAD : SL_SAVE, (unsigned)r, 0);
}

static void fx_answer(uint8_t *view, unsigned slot, unsigned a);
/* the question is up: an answer, or its screen is gone (nothing is done then) */
static void ask_frame(struct ui *u, uint8_t *now)
{
    struct ui3 *q = UI3(u);
    uint8_t *w = (uint8_t *)u->box;
    unsigned a = q->answer, what = q->ask;
    if (left_by_key(q) || PARENT(w) != now || (what == ASK_COLOR && sl_big()))
        a = AWAY + 1;
    if (!a) {
        /* a button went down or up: the popups' pass, which not every view asks for (box_frame) */
        for (unsigned i = 0; i < 3; i++)
            if (BTN(u, i)[W_DIRTY + 1])
                GUI_PTR[GUI_DRAW + 1] = 1;
        if (what == ASK_COLOR && cm_frame(&q->col))
            popups_again(w);
        return;
    }
    box_off(u);
    q->ask = ASK_NOTHING;
    if (a == AWAY + 1 || (a == CANCEL + 1 && what != ASK_FX))
        return;
    if (what == ASK_FX) {
        fx_answer(now, q->id, a - 1u);
        return;
    }
    if (what == ASK_COLOR) {
        cm_apply(&q->col);
        return;
    }
    if (what == ASK_PADS)
        started(u, RUN_LOAD, q->kind, q->id, sl_load_over(q->path));
    else
        started(u, RUN_SAVE, q->kind, q->id, sl_save(q->kind, q->id, folder_of(u, SL_GRID(q->kind)), q->stem,
                                                     a == REPLACE + 1 ? SL_REPLACE : SL_KEEP));
}

/* ---- SAVE: the keyboard on a proposed name, then the file */
static void keyboard(uint8_t *view, const char *text)
{
    uint8_t *gui = GUI_PTR;
    /* a WAV's Rename / Save As whose keyboard was left by a key of the unit: stock would take this text for its own */
    gui[GUI_BROWSER + V_RENAMING] = gui[GUI_BROWSER + V_RENAMING + 1] = 0;
    fw_kb_text(gui + GUI_KB, text);
    struct {
        uint16_t type, r0;
        uint32_t tag, a, b, c, d;
    } m = {0xd0, 0, TAG, 0, 0, 0, 0};
    fw_post(view, &m);
}

/* the thing's own name, else its sample's, else its Shape's / table's, else its number */
static void propose(char out[32], unsigned kind, unsigned id)
{
    if (kind == SL_K_FX) {
        put(out, 0, 32, fx_kind(id));
        return;
    }
    const uint8_t *store = store_for(id);
    char name[NAME_MAX + 1];
    unsigned n = 0;
    if (name_get(store, name))
        n = put(out, 0, 32, name);
    else if (kind == SL_K_CLIP) {
        const char *file = base_name(fw_str(store + 0x18)), *shape = chop_rows_label(store);
        unsigned end = same(file + dot_of(file), ".wav") ? (unsigned)dot_of(file) : len(file);
        for (; n < end && n < 31u; n++)
            out[n] = file[n] == '.' ? ' ' : file[n];
        out[n] = 0;
        if (!n && shape)
            n = put(out, 0, 32, shape);
    }
    if (!n) {
        unsigned k = (id & 0xfu) + (id >> 4 & 0xfu) * 4u + 1u;
        char num[3] = {(char)(k > 9u ? '1' : '0' + k), k > 9u ? (char)('0' + k - 10u) : 0, 0};
        put(out, put(out, 0, 32, kind == SL_K_SEQ ? "Seq " : "Pad "), 32, num);
    }
}

static void save_as(uint8_t *view, struct ui *u, unsigned kind, unsigned id, const char *text)
{
    u->kkind = (uint8_t)kind;
    u->kid = (uint16_t)id;
    u->kfrom = APP[APP_SCREEN];
    u->ren = 0;
    keyboard(view, text);
    u->kb = 1;
}

void slu_save(uint8_t *view, unsigned kind, unsigned id)
{
    struct ui *u = ui(1);
    if (!u)
        return;
    if (u->run || sl_busy()) {
        say_end(u, kind, SL_SAVE, SL_E_BUSY, 0);
        return;
    }
    char text[32];
    propose(text, kind, id);
    save_as(view, u, kind, id, text);
}

void slu_undo(void)
{
    struct ui *u = ui(0);
    if (u && sl_undo_is())
        started(u, RUN_LOAD, SL_K_CLIPS, 0, u->run ? SL_E_BUSY : sl_undo());
}

/* a page: the group last loaded or saved there with this project open, else the project's name */
void slu_grp_save(uint8_t *view, unsigned grid)
{
    struct ui *u = ui(1);
    if (!u)
        return;
    unsigned kind = grid ? SL_K_SEQS : SL_K_CLIPS;
    if (u->run || sl_busy()) {
        say_end(u, kind, SL_SAVE, SL_E_BUSY, 0);
        return;
    }
    const char *was = UI3(u)->group[grid], *name = project();
    char text[32];
    COPY(text, *was && UI3(u)->of[grid] == sum(name) ? was : *name ? name : grid ? "Sequences" : "Pads");
    save_as(view, u, kind, grid << 8, text);
}

/* a page's COLOR: the menu on its next frame */
void slu_color(uint8_t *view, unsigned id)
{
    struct ui *u = ui(1);
    if (!u)
        return;
    unsigned kind = id & 0x100u ? SL_K_SEQ : SL_K_CLIP;
    if (u->run || sl_busy()) {                         /* (what it says when it ends would take the menu's place) */
        say_end(u, kind, SL_SAVE, SL_E_BUSY, 0);
        return;
    }
    char name[32];
    propose(name, kind, id);
    say1(u, name, 0);
    cm_open(&UI3(u)->col, view, id);
    UI3(u)->ask = ASK_COLOR;
}

/* rename.c, the keyboard closed: 1 = it was up for a SAVE */
int slu_kb_done(uint8_t *nv, int ok, unsigned origin)
{
    struct ui *u = ui(0);
    if (!u || !u->kb)
        return 0;
    u->kb = 0;
    char *stem = UI3(u)->stem;
    if (ok && origin == u->kfrom) {
        put(stem, 0, STEM_MAX + 1u, (const char *)nv + NV_TEXT);
        started(u, RUN_SAVE, u->kkind, u->kid, sl_save(u->kkind, u->kid, folder_of(u, SL_GRID(u->kkind)), stem, SL_ASK));
    }
    return 1;
}

/* ---- the browser */
static int filter_grid(void)                          /* SL_GRID, or -1: stock's */
{
    char c = (char)APP[APP_FILTER + 2];
    if (c == '?')
        return GRID_SCRIPT;
    return c == 'c' ? 0 : c == 's' ? 1 : c == 'f' ? 2 : -1;
}

static int groups_too(void)                           /* the filter ends in '*': the page's own LOAD */
{
    const char *f = (const char *)APP + APP_FILTER;
    return f[len(f) - 1u] == '*';
}

/* the filter is there: the browser opens on its files, for `id`; sequences: stock's words for a sequence's */
static void browser_open(struct ui *u, unsigned id, int sequences)
{
    APP[APP_FILTER_END] = 0;
    u->to = (uint16_t)id;
    u->from = APP[APP_SCREEN];
    u->ren = 0;
    fw_set_screen(APP, SCR_BROWSER, sequences, 0);
}

static void browse(unsigned kind, unsigned id, int groups)
{
    struct ui *u = ui(1);
    if (!u)
        return;
    if (SL_GRID(kind) == 1u && u->wait) {
        say_end(u, kind, SL_LOAD, SL_E_BUSY, 0);
        return;
    }
    char *f = (char *)APP + APP_FILTER;
    put(f, put(f, put(f, 0, 8, "*"), 8, ext[kind]), 8, groups ? "*" : "");
    if (kind == SL_K_FX)
        f[4] = (char)('1' + (id & 3u));                /* "*.fx1": this FX's own */
    browser_open(u, id, kind == SL_K_SEQ);
}

/* scr_ui.c, a Script row pressed: .ts and .js (FatFs has "?" for any one letter: scru_sift takes the others out) */
void slu_script_browser(void)
{
    struct ui *u = ui(1);
    if (!u)
        return;
    put((char *)APP + APP_FILTER, 0, 8, "*.?s");
    browser_open(u, 0, 0);
}

/* ---- FILE, on the pages of FX 1 .. 4: "FX 1: Delay" over SAVE, LOAD, UNDO. The knobs show what LOAD and UNDO did */
void slu_fx_menu(const uint8_t *view)
{
    static const uint8_t slot_of[8] = {0, 1, 0xff, 2, 3, 0xff, 0xff, 0xff};      /* FX cell rows */
    unsigned cell = *(const uint16_t *)(view + 0x367c), slot = slot_of[cell >> 4 & 7u];
    struct ui *u = (cell & 0xff8fu) == 0x300u && slot < 4u ? ui(1) : 0;
    if (!u || (u->msg && !u->life))                    /* (a load or a save says it is under way) */
        return;
    char t[8] = {'F', 'X', ' ', (char)('1' + slot), ':', ' ', 0};
    u->lines = 0;
    line(u, 1, t, fx_kind(slot));
    say(u, 0);
    UI3(u)->id = (uint16_t)slot;
    UI3(u)->ask = ASK_FX;
}

int slu_fx_asks(void)
{
    struct ui *u = ui(0);
    return u && u->msg && UI3(u)->ask == ASK_FX;
}

static void fx_answer(uint8_t *view, unsigned slot, unsigned a)
{
    if (a == M_LOAD)
        browse(SL_K_FX, 0x200u | slot, 0);
    else if (a == M_SAVE)
        slu_save(view, SL_K_FX, 0x200u | slot);
    else
        fx_undo(slot);
}

void slu_clip_browser(uint8_t *view, unsigned pad)
{
    (void)view;
    browse(SL_K_CLIP, pad & 0xffu, 0);
}

void slu_pads_browser(uint8_t *view, unsigned pad)
{
    (void)view;
    browse(SL_K_CLIP, pad & 0xffu, 1);
}

void slu_seq_browser(uint8_t *view, unsigned seq)
{
    (void)view;
    browse(SL_K_SEQ, 0x100u | (seq & 0xffu), 1);
}

static void rows_blank(uint8_t *v)                    /* the other list's names are not this one's */
{
    for (int i = 0; i < 7; i++)
        fw_label(v + V_ROWS + (unsigned)i * ROW_SIZE, 0);
}

static void hide(uint8_t *w, int hidden)
{
    ((flag_fn)VT(w)[0x2c / 4])(w, hidden);
}

/* File's entries as stock left them, before the first of ours goes grey: a button that is enabled again gets another
   colour than the one it was made with */
static void entries_back(struct ui *u, uint8_t *v)
{
    for (unsigned i = 0; u->looked && i < ENTRIES; i++) {
        uint8_t *b = v + V_MENU + 0x34u + i * 0xa0u;
        b[B_INK] = u->look[i][0];
        b[B_ENABLED] = u->look[i][1];
    }
}

static void entries_keep(struct ui *u, const uint8_t *v)
{
    for (unsigned i = 0; !u->looked && i < ENTRIES; i++) {
        const uint8_t *b = v + V_MENU + 0x34u + i * 0xa0u;
        u->look[i][0] = b[B_INK];
        u->look[i][1] = b[B_ENABLED];
    }
    u->looked = 1;
}

static void list_again(uint8_t *v)
{
    fw_list(APP, (const char *)v + V_FOLDER);
    fw_br_labels(v);
}

/* folder\name, as FatFs takes it */
static void path_of(char out[256], const uint8_t *v, const char *name)
{
    unsigned n = put(out, 0, 256, (const char *)v + V_FOLDER);
    if (n && out[n - 1u] != '\\')
        n = put(out, n, 256, "\\");
    put(out, n, 256, name);
}

/* The keyboard is back from a Rename: the text with the file's own ending, as sl_save makes a name of it (saveload.c file_name); a
   name of the list gets " 2", " 3" .. after it. Unchanged: nothing. The card's f_rename never replaces a file */
static __attribute__((noinline)) void rename_done(uint8_t *v)
{
    char text[256], name[STEM_MAX + sizeof ext[0]], e[256];
    const char *old = (const char *)v + V_OLD, *t = text;
    int k = kind_of(old);
    if (!fw_kb_ok(GUI_PTR + GUI_KB, text) || k < 0)
        return;
    unsigned stem = (unsigned)dot_of(old), n = 0;
    while (*t == ' ')
        t++;
    for (; t[n] && n < STEM_MAX; n++) {
        char c = t[n];
        for (const char *b = "\"*/:<>?\\|\x7f"; *b; b++)
            if (c == *b)
                c = '_';
        text[n] = c;
    }
    while (n && text[n - 1u] == ' ')
        n--;
    text[n] = 0;
    unsigned i = 0;
    while (i < n && text[i] == old[i])
        i++;
    if (!n || (i == n && (n == stem || (n >= STEM_MAX - 1u && n < stem))))
        return;                    /* (a name longer than the keyboard, as it was shown there) */
    for (unsigned c = 1; c < 100u; c++) {
        char num[4] = {' ', (char)(c > 9u ? '0' + c / 10u : '0' + c), c > 9u ? (char)('0' + c % 10u) : 0, 0};
        unsigned m = c > 1u ? len(num) : 0, at = n + m > STEM_MAX ? STEM_MAX - m : n;
        put(name, 0, at + 1u, text);
        if (m)
            at = put(name, at, sizeof name, num);
        put(name, at, sizeof name, k == SL_K_FX || k == KIND_SCRIPT ? old + stem : ext[k]);
        int taken = 0;
        for (uint32_t j = 0; !taken && fw_entry(LIST, j, e); j++)
            taken = same(e, name) && !same(e, old);
        if (taken)
            continue;
        path_of(text, v, name);
        path_of(e, v, old);
        fw_rename(APP, e, text);
        put((char *)v + V_WANT, 0, 256, name);
        return;
    }
}

static void show(struct ui *u, uint8_t *v, unsigned k)
{
    int was = u->in;
    if (!was) {
        put(DIR(ST(u), 2), 0, 256, (const char *)v + V_FOLDER);
        put(u->wav_want, 0, 256, (const char *)v + V_WANT);
    }
    u->in = (uint8_t)(k + 1u);
    put((char *)v + V_FOLDER, 0, 256, folder_of(u, k));
    put((char *)v + V_WANT, 0, 256, entry_at(u, k, u->to));
    if (u->ren) {
        u->ren = 0;
        rename_done(v);
    }
    u->first = 1;
    u->fell = 0;
    rows_blank(v);
    for (int i = 0; i < 7; i++)
        hide(v + V_ROWS + (unsigned)i * ROW_SIZE, 0);
    v[V_NOSLOT + W_HIDDEN] = 1;
    v[V_BAR] = 1;
    fw_btn_enable(v + V_LOAD, 1, 0);
    fw_btn_enable(v + V_FILE, 1, 0);
    fw_btn_enable(v + V_UP, 1, 0);
    if (!was)
        u->play = v[V_PLAY + B_ON];                    /* the WAV browser's, which outlives its screen */
    fw_btn_on(v + V_PLAY, 0);
    fw_btn_label(v + V_PLAY, "");
    fw_btn_enable(v + V_PLAY, 0, 0);
    list_again(v);
}

static void leave(struct ui *u, uint8_t *v)
{
    unsigned k = u->in - 1u;
    char e[256];
    script_off(u);
    if (!u->fell) {
        put(folder_at(u, k), 0, 256, (const char *)v + V_FOLDER);
        *known(u, k) = u->first ? *known(u, k) : 1;
    }
    if (fw_entry(LIST, (uint32_t)I32(v, V_SEL), e) && !u->first)
        put(entry_at(u, k, u->to), 0, KEPT, e);
    u->in = 0;
    put((char *)v + V_FOLDER, 0, 256, DIR(ST(u), 2));
    put((char *)v + V_WANT, 0, 256, u->wav_want);
    rows_blank(v);
    fw_btn_label(v + V_PLAY, STR_PLAY);                /* (stock's show enables it, or not) */
    fw_btn_on(v + V_PLAY, u->play);
    entries_back(u, v);
    u->looked = 0;
}

/* the view's messages (its vtable's last slot) */
int slb_message(uint8_t *v, const uint16_t *msg)
{
    struct ui *u = ui(0);
    if (!u)
        return fw_br_message(v, msg);
    unsigned type = msg[0];
    if (type == 0xd4 && filter_grid() >= 0) {
        show(u, v, (unsigned)filter_grid());
        return 0;
    }
    if (type == 0x69 && u->in == GRID_SCRIPT + 1u)
        scru_sift();
    int r = fw_br_message(v, msg);
    if (!u->in)
        return r;
    if (type == 0xd3)
        leave(u, v);
    else if (type == 0x69 && u->first) {
        u->first = 0;
        if (!LIST_COUNT && v[V_FOLDER]) {
            u->fell = 1;                               /* no such folder, or nothing in it */
            v[V_FOLDER] = v[V_WANT] = 0;
            list_again(v);
        }
    }
    I32(v, V_PREVIEW) = -1;
    return r;
}

/* a script is chosen: it loads, or what is in the way is said. Its path is always from the card's root, as a project
   has it */
static void script_take(struct ui *u, const char *file)
{
    char path[256];
    put(path, put(path, 0, sizeof path, file[0] == '\\' ? "" : "\\"), sizeof path, file);
    const char *why = u->run ? "Busy, try again" : scru_choose(path);
    if (why) {
        say1(u, why, SHORT);
        return;
    }
    u->run = RUN_SCRIPT;
    u->since = fw_tick();
}

/* Load on the entry selected. 1 = stock's: a folder */
static __attribute__((noinline)) int take(struct ui *u, uint8_t *v)
{
    char name[256], path[256], *p = path;
    unsigned grid = u->in - 1u;
    if (!fw_entry(LIST, (uint32_t)I32(v, V_SEL), name))
        return 0;
    if (name[0] == '\\')
        return 1;
    int k = kind_of(name);
    if (!is_kind(name, grid) || (SL_GROUP((unsigned)k) && !groups_too()))
        return 0;                                      /* the list before this one (or "x.clip.bak") */
    u->first = u->fell = 0;
    unsigned id = u->to;
    if (SL_GROUP((unsigned)k)) {
        id = grid << 8;
        p = UI3(u)->path;                              /* kept: the question's, and the name that is proposed next */
    }
    path_of(p, v, name);
    if (grid == GRID_SCRIPT) {
        script_take(u, path);
        return 0;
    }
    started(u, RUN_LOAD, (unsigned)k, id, sl_load((unsigned)k, id, p));
    return 0;
}

static __attribute__((noinline)) void rename_ask(struct ui *u, uint8_t *v)
{
    char *old = (char *)v + V_OLD;
    if (!fw_entry(LIST, (uint32_t)I32(v, V_SEL), old) || !is_kind(old, u->in - 1u))
        return;
    u->first = u->fell = 0;
    char text[STEM_MAX + 1u];
    unsigned stem = (unsigned)dot_of(old);
    put(text, 0, stem < STEM_MAX ? stem + 1u : STEM_MAX + 1u, old);
    keyboard(v, text);
    u->ren = 1;
}

static __attribute__((noinline)) int stale(const uint8_t *v)
{
    char name[256];
    return fw_entry(LIST, (uint32_t)I32((uint8_t *)v, V_SEL), name) && name[0] != '\\'
           && kind_of(name) >= 0;
}

/* the view's notify */
int slb_notify(uint8_t *v, const uint16_t *msg)
{
    struct ui *u = ui(0);
    unsigned id = msg[6];
    if (!u || (msg[0] != 2 && msg[0] != MSG_DELETE))
        return fw_br_notify(v, msg);
    if (!u->in)
        return id == ID_LOAD && msg[0] == 2 && stale(v) ? 0 : fw_br_notify(v, msg);
    if (msg[0] == 2 && id == ID_BACK) {
        if (u->in == GRID_SCRIPT + 1u) {
            script_off(u);
            scru_home();
        } else
            fw_set_screen(APP, u->from, 0, 0);
        return 0;
    }
    if (msg[0] == 2 && (u->run >= RUN_LOAD || (u->msg && UI3(u)->ask)) && (id == ID_LOAD || id == ID_UP || id == ID_FILE))
        return 0;
    if (msg[0] == 2 && id == ID_LOAD && !take(u, v))
        return 0;
    if (msg[0] == 2 && id == ID_RENAME) {
        rename_ask(u, v);
        return 0;
    }
    if (msg[0] == 2 && id == ID_FILE) {
        entries_back(u, v);
        entries_keep(u, v);
    }
    unsigned was = len((const char *)v + V_FOLDER);
    int r = fw_br_notify(v, msg);
    if (len((const char *)v + V_FOLDER) != was) {      /* a folder opened, or "^" */
        u->fell = u->first && !v[V_FOLDER];            /* (up from one whose list has not come: as if it had none) */
        u->first = 0;
    }
    if (msg[0] == 2 && id == ID_FILE) {
        static const uint16_t grey[4] = {ID_LOADALL, 0x122, 0x123, 0x124};   /* Load All, Save As, Save, Trim */
        for (int i = 0; i < 4; i++)
            fw_menu_enable(v + V_MENU, grey[i], 0);
        char name[256];
        if (!fw_entry(LIST, (uint32_t)I32(v, V_SEL), name) || !is_kind(name, u->in - 1u))
            fw_menu_enable(v + V_MENU, ID_RENAME, 0);
    }
    I32(v, V_PREVIEW) = -1;
    return r;
}

/* ---- the two pad Mode lists (GUI + 0x118cc on the Waveform screen, GUI + 0x81694 on the pad's editing pages): stock
   fills the popup from the registry each time the view is refreshed (FUN_080bd398: nine names in two columns), which
   takes out every button but the nine. SAVE and LOAD, two halves under the ninth, come back when the popup is drawn or
   touched next, made as stock's fill makes each of its own; the list's count stays nine, so what it highlights and
   posts is what it was */
#define POPUP_VT 0x080f1458u
#define P_MODE 0x8bu
#define POP_BTN(p, i) ((p) + 0x34u + (unsigned)(i) * 0xa0u)
#define POP_COUNT 0x12f4u
#define MODES 9
#define ID_CSAVE 0x7e9
#define ID_CLOAD 0x7ea
#define HALF_GAP 2
#define fw_pop_draw ((draw_fn)FN(0x080bd7b4))
#define fw_pop_notify ((msg_fn)FN(0x080bd25c))
#define fw_find ((int (*)(uint8_t *, const int32_t *, uint8_t **))FN(0x080aeb5e))

static void halves(uint8_t *p)
{
    if (I32(p, POP_COUNT) != MODES || *(const uint32_t *)(p + W_ID) != P_MODE || PARENT(POP_BTN(p, MODES)))
        return;
    const int32_t *a = (const int32_t *)(POP_BTN(p, MODES - 2) + W_BOX), *b = (const int32_t *)(POP_BTN(p, MODES - 1) + W_BOX);
    int32_t w = (b[2] - HALF_GAP) / 2;
    for (int k = 0; k < 2; k++) {
        uint8_t *h = POP_BTN(p, MODES + k);
        const int32_t r[4] = {b[0] + k * (w + HALF_GAP), 2 * b[1] - a[1], w, b[3]};
        ((rect_fn)VT(h)[0x20 / 4])(h, r);
        fw_btn_label(h, k ? "LOAD" : "SAVE");
        ((flag_fn)VT(h)[0x24 / 4])(h, k ? ID_CLOAD : ID_CSAVE);
        ((flag_fn)VT(h)[0x38 / 4])(h, 1);
        fw_btn_font(h, 5);
        fw_btn_enable(h, 1, 0);
        fw_child_add(p, h);
        h[W_DIRTY] = h[W_DIRTY + 1] = 0;              /* drawn now, with the others: not once more */
    }
}

static void pop_draw(uint8_t *p, const uint8_t *dc)
{
    if (dc[1])
        halves(p);
    fw_pop_draw(p, dc);
}

static int pop_find(uint8_t *p, const int32_t *pt, uint8_t **out)
{
    if (!p[W_HIDDEN])
        halves(p);
    return fw_find(p, pt, out);
}

static int pop_notify(uint8_t *p, const uint16_t *msg)
{
    unsigned id = msg[6];
    if (msg[0] != 2 || (id != ID_CSAVE && id != ID_CLOAD))
        return fw_pop_notify(p, msg);
    uint8_t *gui = GUI_PTR;
    int wave = p == gui + GUI_WAVE + 0x23fcu;
    uint8_t *v = gui + (wave ? GUI_WAVE : GUI_PADEDIT);
    if (!ui(1)) {                                      /* no room for the state now: said where the finger is */
        fw_btn_label(POP_BTN(p, MODES + (id == ID_CLOAD)), "BUSY");
        return 0;
    }
    fw_menu_hide(p, 1);                                /* as a pick: the list away, the header's buttons off */
    fw_btn_on(v + (wave ? 0x1a48u : 0x808u), 0);
    fw_btn_on(v + (wave ? 0x1af8u : 0x8b8u), 0);
    unsigned pad = *(const uint16_t *)(v + (wave ? 0x29cu : 0xd814u)) & 0xffu;
    if (id == ID_CSAVE)
        slu_save(v, SL_K_CLIP, pad);
    else
        slu_clip_browser(v, pad);
    return 0;
}

static const vfn pop_vt[14] = {
    (vfn)0x080bd783, (vfn)pop_draw,   (vfn)0x080aeb1d, (vfn)0x080aebab, (vfn)0x080a370d,
    (vfn)0x080a3315, (vfn)0x080a370f, (vfn)0x080bd249, (vfn)0x080a3715, (vfn)0x080a3317,
    (vfn)pop_find,   (vfn)0x080bd24d, (vfn)pop_notify, (vfn)0x080a3321};

/* touchload.c, once, the first frame with bank 2 live */
void slu_install(uint8_t *gui)
{
    if (!j3_block_b2())
        return;
    static const uint32_t at[2] = {GUI_WAVE + 0x23fcu, GUI_PADEDIT + 0xe3bcu};
    for (int i = 0; i < 2; i++)
        if (*(const uint32_t *)(gui + at[i]) == POPUP_VT)
            *(const vfn **)(gui + at[i]) = pop_vt;
    sc_load_label(gui);
    grp_install(gui);
}
