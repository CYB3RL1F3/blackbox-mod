/*
 * Waveform screen, bottom knobs of a pad with a shape. Original 1010music Blackbox, firmware 3.1.9. Flash bank 2, leaf
 * code: it calls only stock at fixed addresses and bank 2.
 *
 *   Wavetable pad   bottom-left  "Wave:"   the table (param 0x18b, 1..20; the Pos page's Wave row)
 *                   bottom-right "Pos:"    its Position (0x192, 0..1000 per mille; the Pos page's Position row)
 *                   top-left     "Sweep:"  its Sweep (0x193, -1000..1000; the Pos page's Sweep row)
 *                   top-right    "Decay:"  its Decay (0x163, the list 0.1s .. 60s, Hold; the Pos page's Decay row;
 *                                          Detune stays on the Pos page)
 *   Oscillator pad  bottom-left  "Shape:"  the Shape (0x13d, 1..5; the Pos page's Shape row)
 *                   bottom-right "FM:"     its FM amount (0x141, 0..1000 per mille; the Pos page's FM row)
 *                   top-left     "Width:"  its pulse Width (0x13e, 5..95; the Pos page's Width row)
 *                   top-right    "Sub:"    its Sub (0x13f, 0..1000 per mille; the Pos page's Sub row)
 * Every other pad (Sample, Clip, Slicer, ChopShop, Granular, Multisample, empty, a ref that is not a pad): as it was.
 * (Stock gives the top two Start / Length, 0x8f / 0x90 "Str:" / "Len:", which such a pad cannot hear either.)
 *
 * Stock: the Waveform view's setup (FUN_080a54a0, run for message 0xd4 = the screen opened for a pad, and 0x66 = the
 * pad's settings changed) binds a Sample pad's bottom knobs to Loop Start / Loop End (0x91 / 0x92, "LpStr" / "LpEnd")
 * when the pad or its mode changes, and on every run re-ranges and re-values them from its copy of the pad's store
 * (view + 0x2370); a zoom change (FUN_080a52c4) does the same. An Oscillator or Wavetable pad is a Sample pad underneath
 * (chopmode.c), so stock gives it those two loop knobs, which do nothing it can hear.
 *
 * This: the view's message handler (its vtable + 0x34, word 0x080f0038 -> wtknob_thunk.S wtk_view_msg: here with bank 2
 * live, stock's otherwise) runs stock's, then, after a 0xd4 or a 0x66, binds the two knobs of a pad with a shape to the
 * rows above with STOCK'S OWN BIND (FUN_080a7ee0: the label, type, range, step and value the registry gives the Pos
 * page's row; Position's label shortened to "Pos:"), from the view's store copy - so the knobs read the store exactly
 * when stock's own do, and a turn posts what the row's knob posts: the view's knob-change post (0x3c / 0x3d -> 0x6e
 * {pad, id, value}) to the app's set handler (chopmode.c chop_set -> FUN_0809fa50), which sets the store, tells the
 * engine and sends the 0x66 back. A zoom re-range (clipsel.c sel_zoom) binds them again too. The wave (wtwave.c) reads
 * the pad's live store every frame, so the picture, the name and the Position follow on the next frame; a new table
 * shows the name only until the GUI has drawn it (wt_voice.c, a part of a frame per GUI frame, in the block the pad
 * already had).
 * The left lines' boxes are widened while they are ours (151 -> 183 px), so a long name or value is not cut ("Wave:
 * Harmon", "Shape: Triang", "Sweep: -100.0"), and given back their width once the knobs are not.
 * The list knobs (Wave, Shape) never reach the rows' "--" (index 0, which chop_set would turn back into 1): a turn that
 * would go below the middle of entry 1, or past the middle of the last entry, is cut to land there - where stock's bind
 * of that entry puts the knob. Decay (top-right) the same at its ends, 0.1s (entry 0) and Hold. (Stock's own end stop holds it at the entry's edge: the next detent back then stays inside
 * stock's hysteresis, FUN_080b0b74, and the one after it skips an entry.) Neither list wraps (stock's bind leaves the
 * knob's wrap flag clear).
 * Leaving the mode (the Mode list, a recording, a Multisample) or opening a pad without a shape: before stock's setup
 * runs, the four knobs get stock's own Sample binding back (Start / Length, Loop Start / Loop End, as its setup gives
 * them: a Multisample pad's setup only re-values them, on stock as here), and the setup is told to rebind everything (view +
 * 0x23f8, the flag stock's own message 0x67 sets), as on any mode change.
 * CPU: GUI task, per message of the Waveform view: a few compares; per 0xd4 / 0x66 of a pad with a shape four binds
 * (two store searches each).
 */
#include <stdint.h>
#include "wavetable/wt_voice.h"

#define FN(addr) ((addr) | 1u)
typedef int (*setting_fn)(const void *store, int param);
typedef void (*bind_fn)(int param, int value, uint8_t *knob);
typedef void (*knob_label_fn)(uint8_t *knob, const char *label);
typedef void (*knob_int_fn)(uint8_t *knob, int v);
typedef void (*knob_range_fn)(uint8_t *knob, int lo, int hi);
typedef int (*msg_fn)(uint8_t *view, const void *msg);

#define fw_setting    ((setting_fn)FN(0x08093e9c))
#define fw_bind       ((bind_fn)FN(0x080a7ee0))       /* (param, value, knob): the registry's label, type, range, value */
#define fw_knob_label ((knob_label_fn)FN(0x080b03c0))
#define fw_knob_value ((knob_int_fn)FN(0x080b0790))
#define fw_knob_range ((knob_range_fn)FN(0x080b09e4))  /* (knob, lo, hi) */
#define fw_view_msg   ((msg_fn)FN(0x080a6d28))        /* the Waveform view's message handler (vtable + 0x34) */

#define VIEW_PAD      0x29c     /* u16 row << 4 | col; bits 8.. a ref's kind */
#define VIEW_KNOB_TL  0x670
#define VIEW_KNOB_TR  0xc30
#define VIEW_KNOB_BL  0x950
#define VIEW_KNOB_BR  0xf10
#define VIEW_STORE    0x2370    /* the setup's copy of the pad's store */
#define VIEW_LENGTH   0x2390    /* the sample's frames: Start / Length's range (FUN_080a52c4) */
#define VIEW_REBIND   0x23f8    /* u8: the next setup rebinds every knob (stock's 0x67 sets it, the setup clears it) */
#define VIEW_KNOBS_ON 0x3740    /* u8: the corner knobs take the encoders (0: they go to the child at + 0x3710;
                                   0x080a6e42) */
#define KNOB_PARAM    0x14
#define KNOB_TYPE     0x31      /* 5: a list with its own names */
#define KNOB_STEP     0x28c     /* a position knob's frames a detent (the zoom re-range sets it) */
#define VIEW_ZOOM     0x1a0     /* float: the waveform's frames a pixel (FUN_080a53a2 hands it on as an int) */
#define KNOB_ACC      0x270     /* the turn's accumulator: i64 counts, i32 counts an entry (+8) */
#define LINE_W        (0xf4 + 0x0c)   /* the knob's line (its label at + 0xf4): the width of its box {x, y, w, h} */
#define LINE_W_STOCK  151       /* the view's constructor's: x 6 .. 156, left-aligned */
#define LINE_W_WIDE   183       /* x 6 .. 188 (its text 7 .. 187, the edge inside): "Shape: Triangle" whole (15
                                   characters of 12 px); the bottom-right line's text starts at x 177 at the earliest
                                   ("Pos: 100.0%"), and the longest Wave line ends at 174 ("Wave: Harmonic"); top: the
                                   right line's at x 177 ("Sub: 100.0%"), "Sweep: -100.0%" ends at 174 */
#define MSG_ENCODER   0x32      /* {id, .., i16 knob @0xc, i16 counts @0x10} */
#define MSG_CHANGED   0x66      /* {id, .., u16 pad @8} */
#define MSG_OPEN      0xd4
#define APP_PADS      (0x24020088u + 0x1840u)

#define P_WT          0x18b
#define P_WT_POS      0x192
#define P_OSC         0x13d
#define P_OSC_FM      0x141
#define P_WT_SWEEP    0x193
#define P_WT_DECAY    0x163
#define P_OSC_WIDTH   0x13e
#define P_OSC_SUB     0x13f

/* the pad on the view, if it is one: its live store, else 0 */
static const uint8_t *live_store(const uint8_t *view)
{
    unsigned id = *(const uint16_t *)(view + VIEW_PAD), row = id >> 4, col = id & 0xfu;
    return row < 4u && col < 4u ? (const uint8_t *)(APP_PADS + row * 0xf0u + col * 0x30u) : 0;
}

/* the four knobs (in at[]'s order: top-left, top-right, bottom-left, bottom-right) and their ids by mode */
static const uint16_t at[4] = {VIEW_KNOB_TL, VIEW_KNOB_TR, VIEW_KNOB_BL, VIEW_KNOB_BR};
static const uint16_t ids[2][4] = {{P_OSC_WIDTH, P_OSC_SUB, P_OSC, P_OSC_FM}, {P_WT_SWEEP, P_WT_DECAY, P_WT, P_WT_POS}};

/* the knobs' ids for a store: Oscillator first (the engine's rule), then Wavetable; 0 = neither */
static const uint16_t *shape_ids(const uint8_t *store)
{
    if (wt_pad_osc(store, 0))
        return ids[0];
    return wt_pad_table(store) >= 0 ? ids[1] : 0;
}

static int ours(const uint8_t *view)
{
    for (int i = 0; i < 4; i++) {
        int p = *(const int32_t *)(view + at[i] + KNOB_PARAM);
        if (p == ids[0][i] || p == ids[1][i])
            return 1;
    }
    return 0;
}

int chop_heal(uint8_t *store, int id, const uint8_t *copy);   /* chopmode_b2.c (bank 2) */

/* stock's bind of the row's id, as the Pos page's row has it; label 0 = the registry's. The value: the view's store copy's
   (stock's get's answer); a row the pad's store has lost is added back to it first with chop_defaults' value
   (chopmode_b2.c chop_heal), so the knob shows it and a turn sets it (the copy has it from the setup the set's 0x66 runs) */
static void bind(uint8_t *knob, int param, uint8_t *view, const char *label)
{
    int v = chop_heal((uint8_t *)live_store(view), param, view + VIEW_STORE);
    fw_bind(param, v, knob);
    if (label) {
        fw_knob_label(knob, label);
        fw_knob_value(knob, v);                 /* the knob's line again, with the label (as stock's bind sets it) */
    }
}

/* after a setup or a zoom re-range: a pad with a shape gets its two knobs from the view's store copy */
void wtk_bind(uint8_t *view)
{
    const uint16_t *id;
    if (!live_store(view) || !(id = shape_ids(view + VIEW_STORE)))
        return;
    for (int i = 0; i < 4; i++)
        bind(view + at[i], id[i], view, id[i] == P_WT_POS ? "Pos:" : 0);
    *(int32_t *)(view + VIEW_KNOB_BL + LINE_W) = *(int32_t *)(view + VIEW_KNOB_TL + LINE_W) = LINE_W_WIDE;
}

/* stock's own binding of a Sample pad's four knobs back (FUN_080a54a0's mode-0 path: FUN_080a7ee0 on 0x8f .. 0x92, its
   labels from its literal pool ("Str:" "Len:" "LpStr:" "LpEnd:", in at[]'s order), the step its zoom re-range FUN_080a52c4 gives them, the line's box, the turn's count),
   before stock's setup
   runs: its Sample / Granular path binds them again itself, while a Multisample pad's leaves them bound as they were
   (on stock: to the loop) and only re-ranges and re-values them - never to a row of ours on a pad without a shape */
static void unbind(uint8_t *view)
{
    for (int i = 0; i < 4; i++) {
        uint8_t *k = view + at[i];
        fw_bind(0x8f + i, 0, k);
        fw_knob_label(k, *(const char *const *)(0x080a596cu + 4u * (unsigned)i));
        if (i < 2)                               /* Start / Length: 0 .. the sample's frames, as the zoom re-range sets
                                                    them (a Multisample pad's setup only re-values them) */
            fw_knob_range(k, 0, *(const int32_t *)(view + VIEW_LENGTH));
        *(int32_t *)(k + KNOB_STEP) = (int32_t)*(const float *)(view + VIEW_ZOOM);
        *(int64_t *)(k + KNOB_ACC) = 0;          /* the turn's count and entry: stock's binds keep them (FUN_080b04c8 */
        *(int32_t *)(k + KNOB_ACC + 0xc) = 0;    /* leaves them), so ours would leave a list's there - 0, as on a knob
                                                    never ours */
    }
    *(int32_t *)(view + VIEW_KNOB_BL + LINE_W) = *(int32_t *)(view + VIEW_KNOB_TL + LINE_W) = LINE_W_STOCK;
}

/* the Waveform view's message handler (wtknob_thunk.S, bank 2 live) */
int wtk_msg(uint8_t *view, const uint8_t *msg)
{
    unsigned id = *(const uint16_t *)msg;
    int16_t ki = *(const int16_t *)(msg + 0xc);
    if (id == MSG_ENCODER && view[VIEW_KNOBS_ON] && (ki == 1 || ki == 2)) {
        /* the bottom-left knob: a list of ours stops at entry 1 and at its last entry, in the entry's middle; the
           top-right one's Decay at entry 0 (0.1s) and at Hold */
        uint8_t *k = view + (ki == 1 ? VIEW_KNOB_BL : VIEW_KNOB_TR);
        int p = *(const int32_t *)(k + KNOB_PARAM);
        int64_t at = *(const int64_t *)(k + KNOB_ACC), per = *(const int32_t *)(k + KNOB_ACC + 8);
        int64_t n = *(const int32_t *)(k + KNOB_ACC + 0x10), to = at + *(const int16_t *)(msg + 0x10);
        int64_t lo = (p == P_WT_DECAY ? 0 : per) + per / 2, hi = n * per - per + per / 2;
        if ((ki == 1 ? p == P_WT || p == P_OSC : p == P_WT_DECAY) && k[KNOB_TYPE] == 5 && (to < lo || to > hi)) {
            uint32_t m[5];                       /* the message, its counts cut (it is read up to + 0x11) */
            for (int i = 0; i < 5; i++)
                m[i] = ((const uint32_t *)msg)[i];
            *(int16_t *)((uint8_t *)m + 0x10) = (int16_t)((to < lo ? lo : hi) - at);
            return fw_view_msg(view, m);
        }
    }
    int here = id == MSG_OPEN || (id == MSG_CHANGED && *(const uint16_t *)(msg + 8) == *(const uint16_t *)(view + VIEW_PAD));
    if (here && ours(view)) {
        const uint8_t *st = live_store(view);
        if (!st || !shape_ids(st)) {        /* not a pad with a shape any more (or another pad opened) */
            unbind(view);
            view[VIEW_REBIND] = 1;               /* ... and stock's setup rebinds every knob, as on a mode change */
        }
    }
    int r = fw_view_msg(view, msg);
    if (here) {                                  /* stock's setup ran (FUN_080a54a0: 0xd4, or a 0x66 for this pad) */
        wtk_bind(view);
        for (int i = 0; i < 4 && !ours(view); i += 2) {
            int32_t *w = (int32_t *)(view + at[i] + LINE_W);
            if (*w == LINE_W_WIDE)
                *w = LINE_W_STOCK;               /* the knobs are stock's (or Clip's, Slicer's) again: the lines' boxes too */
        }
    }
    return r;
}
