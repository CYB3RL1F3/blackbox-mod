/*
 * The empty pad's screen (stock's Record view) and empty Oscillator / Wavetable pads. Original 1010music Blackbox,
 * firmware 3.1.9. Flash bank 2, leaf code: it calls stock only, at fixed addresses. Bank 1 reaches each function here
 * only with bank 2 live (rename_thunk.S: rec_msg, rec_notify, pad_empty), and stock's own call otherwise, so without
 * BBEXTRA.BIN the screen and the four paths below are stock's.
 *
 * THE BUTTONS. The Record view (GUI + 0x3010, constructor FUN_080beaac, vtable 0x080f1558) has a header panel (view +
 * 0x34) with the grid button (+0xa28), the rec-mode button 1x / Multi (+0x82c, id 0xe6) and Load (+0x97c, id 0x5e).
 * On the view's first message with bank 2 live (rec_msg_b2; the screen gets 0x66 each time it opens, before it is
 * drawn), three stock buttons are built: "WT" (Wavetable, id 0x7e5) and "OSC" (Oscillator, id 0x7e4) in the J3 block
 * (j3.h J3_RECBTN), "CLIP" (2.8: a .clip file, id 0x7e8) in saveload.h's state (SL_BTN), all three with stock's
 * constructor, label, font 5 and child add, as Load is. 1x / Multi becomes 64 px wide; after it come WT, OSC, CLIP and
 * Load, 53 px each and Load what is left, 1 px apart (only their rects: stock lays the header out once, in the
 * constructor). saveload.h's state is taken here at the latest; when it cannot be (a file command holds the heap), CLIP's
 * place stays blank until the view's next message. Load reads LOAD, as its new neighbours: stock writes "Load" on it when
 * the screen opens and when a recording ends, and nothing while one runs; only the letters of the text are turned
 * (load_caps: back before stock's handler looks, so stock's compare sees its own text and asks for no redraw).
 * The ids: 0x7e0..0x7e3 are taken (pianofold.c, rename.c), 0x7e6 and 0x7e7 too (fxsend.c).
 * Released (rec_notify_b2; a press is stock's, as Load's): as Load's release does, the grid button goes off and its overlay away; then, unless the
 * view is recording (+0xa24, Load's own test), the pad becomes Oscillator / Wavetable through the Mode list's own
 * message (app 0x6e {pad, 0x8b, list position}: chopmode.c chop_set -> chop_mode_b2, which gives back the pad's kept
 * Shape / table and rows), and then its Waveform screen opens (app screen 6: set_screen posts GUI 0x7e {pad}, the GUI
 * shows the Waveform view, GUI + 0xf4d0, with 0xd4, and wtknob.c puts Wave / Pos or Shape / FM on its bottom knobs)
 * through the Record view's own way there: the message its notify posts for a pad picked from its grid (0x080bf14c:
 * app 0x138 {pad} -> FUN_0809f9e2: set_screen(2), the pad selected (FUN_080978e4), then, the screen having been the
 * Record screen and the pad now playing without a file (pad_empty_b2 @0x0809fa0c), set_screen(6)). The app takes the
 * two in order, so the screen opens on an Oscillator / Wavetable pad. CLIP, the same way, opens the browser on the
 * .clip files (saveload_ui.c slu_clip_browser). Every other message and notify goes to stock's FUN_080bf174 /
 * FUN_080beeb8 unchanged.
 *
 * EMPTY OSCILLATOR / WAVETABLE PADS (pad_empty_b2). Stock opens the Record screen for a pad whose file name is empty
 * (FUN_08046070 on cell + 0x18) in four places: @0x0809f320 (FUN_0809f2e8: Pad Record's note for a pad - empty: the
 * Record screen, armed; else the Pads screen), @0x0809fa0c (FUN_0809f9e2, app 0x138: a pad picked from the grid of the
 * Record screen or of the pad's screen 6: empty: Record, else 6), @0x080a3006 (INFO on the Pads screen: empty: Record,
 * else the pad's screen 6) and @0x080a316c (BACK on the pad's editing pages: the same). An Oscillator or Wavetable pad (a Sample pad
 * with P_OSC != 0 or P_WT > 0: the engine's rule) plays without a file, so there it is answered as a pad with a sample
 * and stock goes where it goes for one. An empty Sample pad (and every other pad) gets stock's answer.
 */
#include <stdint.h>
#include "core/j3.h"
#include "files/saveload.h"

#define FN(addr) ((addr) | 1u)
typedef int (*msg_fn)(uint8_t *view, const void *msg);
typedef int (*empty_fn)(const void *name);
typedef int (*setting_fn)(const void *store, int param);
typedef void (*btn_fn)(uint8_t *btn);
typedef void (*label_fn)(uint8_t *btn, const char *text);
typedef void (*font_fn)(uint8_t *btn, int font);
typedef void (*child_fn)(uint8_t *panel, uint8_t *child);
typedef void (*rect_fn)(uint8_t *w, const int32_t *rect);
typedef void (*flag_fn)(uint8_t *w, int on);
#define fw_rec_msg    ((msg_fn)FN(0x080bf174))     /* the Record view's message handler (vtable word 0x080f158c) */
#define fw_rec_notify ((msg_fn)FN(0x080beeb8))     /* ... and its notify (vtable word 0x080f1588) */
#define fw_post       ((msg_fn)FN(0x080aed14))     /* a widget's post up to its parent */
#define fw_empty      ((empty_fn)FN(0x08046070))   /* a string object: 1 = empty */
#define fw_setting    ((setting_fn)FN(0x08093e9c))
#define fw_btn_new    ((btn_fn)FN(0x080a3d34))     /* stock's button constructor (0xa0 bytes) */
#define fw_btn_label  ((label_fn)FN(0x080a3dec))
#define fw_btn_font   ((font_fn)FN(0x080a3ea6))
#define fw_child_add  ((child_fn)FN(0x080aec44))
#define fw_btn_on     ((flag_fn)FN(0x080a3e00))    /* Load's release: the grid button off ... */
#define fw_show       ((flag_fn)FN(0x080ae586))    /* ... and its overlay (view + 0xadc) */

uint8_t *j3_block_b2(void);                        /* padshape.c */

#define V_PANEL   0x34u         /* the header panel */
#define V_GRID    0xa28u
#define V_MODE    0x82cu        /* 1x / Multi */
#define V_LOAD    0x97cu
#define V_OVERLAY 0xadcu
#define V_PAD     0xa20u        /* the pad on screen: row << 4 | col */
#define V_REC     0xa24u        /* recording */
#define W_RECT    0x04u         /* a widget's rect: x, y, w, h */
#define W_ID      0x14u
#define VT_RECT   0x20u
#define ID_OSC    0x7e4u
#define ID_WT     0x7e5u
#define ID_CLIP   0x7e8u
#define B_TEXT    0x65u         /* a button's text */
#define BTN_BYTES 0xa0u
#define MSG_PARAM 0x6e
#define MSG_PICK  0x138         /* FUN_0809f9e2: a pad picked from the Record screen's grid -> its screen 6 */
#define MSG_TAG   0x080cfba4u
#define P_MODE    0x8b
#define P_OSC     0x13d
#define P_WT      0x18b
#ifndef OSC_OFF
#define POS_OSC 7               /* chopmode.c: the Mode list's positions of Oscillator and Wavetable */
#define POS_WT  8
#else
#define POS_WT  7
#endif

struct msg {
    uint16_t id, _r0;
    uint32_t tag;
    uint16_t pad, _r1;
    int32_t a, b;
    uint32_t c;
};

static void set_rect(uint8_t *w, int32_t x, int32_t y, int32_t width, int32_t h)
{
    const int32_t r[4] = {x, y, width, h};
    ((rect_fn)(*(uint32_t *const *)w)[VT_RECT / 4])(w, r);
}

#define BTN_W     53            /* WT, OSC, CLIP; 1x / Multi 64, Load to the end of the row */

static void button(uint8_t *view, uint8_t *btn, const char *name, uint32_t id, int32_t x, int32_t w)
{
    const int32_t *m = (const int32_t *)(view + V_MODE + W_RECT);
    fw_btn_new(btn);
    fw_btn_label(btn, name);
    *(uint32_t *)(btn + W_ID) = id;
    fw_btn_font(btn, 5);
    set_rect(btn, x, m[1], w, m[3]);
    fw_child_add(view + V_PANEL, btn);
}

/* 1x / Multi, WT, OSC, (CLIP), Load. b: J3_RECBTN, Osc's button then Wavetable's */
static void build(uint8_t *view, uint8_t *b)
{
    const int32_t *m = (const int32_t *)(view + V_MODE + W_RECT), *l = (const int32_t *)(view + V_LOAD + W_RECT);
    int32_t x = m[0] + 65, y = m[1], h = m[3], end = l[0] + l[2], load = x + 3 * (BTN_W + 1);
    set_rect(view + V_MODE, m[0], y, 64, h);
    set_rect(view + V_LOAD, load, y, end - load, h);
#ifndef OSC_OFF
    button(view, b + BTN_BYTES, "WT", ID_WT, x, BTN_W);
    button(view, b, "OSC", ID_OSC, x + BTN_W + 1, BTN_W);
#else
    button(view, b + BTN_BYTES, "WT", ID_WT, x, 2 * BTN_W + 1);   /* no Oscillator in this build */
#endif
}

/* Load's text, stock's "Load" (0) or "LOAD" (0x20 off its last three letters); the blank of a recording stays */
static void load_caps(uint8_t *view, unsigned off)
{
    uint8_t *t = view + V_LOAD + B_TEXT;
    if (t[0] == 'L')
        for (int i = 1; i < 4; i++)
            t[i] = (uint8_t)((t[i] | 0x20u) - off);
}

int rec_msg_b2(uint8_t *view, const void *msg)
{
    uint8_t *j3 = j3_block_b2();
    if (!j3)
        return fw_rec_msg(view, msg);
    if (!*(uint32_t *)(j3 + J3_RECBTN + BTN_BYTES))   /* Wavetable's vtable word: 0 until built (zeroed at boot) */
        build(view, j3 + J3_RECBTN);
    uint8_t *st = sl_state(1);
    if (st && !*(uint32_t *)(st + SL_BTN))            /* CLIP's, the same */
        button(view, st + SL_BTN, "CLIP", ID_CLIP, *(const int32_t *)(view + V_LOAD + W_RECT) - (BTN_W + 1), BTN_W);
    if (!((const struct msg *)msg)->id)
        return fw_rec_msg(view, msg);                 /* the empty message: stock looks at no text */
    load_caps(view, 0);
    int r = fw_rec_msg(view, msg);
    load_caps(view, 0x20u);
    return r;
}

int rec_notify_b2(uint8_t *view, const void *msg)
{
    const struct msg *n = msg;
    if (n->id != 2 || (n->a != ID_OSC && n->a != ID_WT && n->a != ID_CLIP))
        return fw_rec_notify(view, msg);             /* their press too: stock's answer to it, as for Load's */
    fw_btn_on(view + V_GRID, 0);
    fw_show(view + V_OVERLAY, 1);
    if (view[V_REC])
        return 0;
    uint16_t pad = *(const uint16_t *)(view + V_PAD);
    if (n->a == ID_CLIP) {
        slu_clip_browser(view, pad);
        return 0;
    }
#ifdef OSC_OFF
    int pos = POS_WT;
#else
    int pos = n->a == ID_OSC ? POS_OSC : POS_WT;
#endif
    struct msg m = {MSG_PARAM, 0, MSG_TAG, pad, 0, P_MODE, pos, 0};
    fw_post(view, &m);
    struct msg t = {MSG_PICK, 0, MSG_TAG, pad, 0, 0, 0, 0};
    fw_post(view, &t);
    return 0;
}

int pad_empty_b2(const void *name)
{
    int r = fw_empty(name);
    const uint8_t *cell = (const uint8_t *)name - 0x18;
    if (r && (uint32_t)name >= 0x20000000u && fw_setting(cell, P_MODE) == 0
        && (fw_setting(cell, P_OSC) != 0 || fw_setting(cell, P_WT) > 0))
        return 0;                                    /* an Oscillator / Wavetable pad: plays without a file */
    return r;
}
