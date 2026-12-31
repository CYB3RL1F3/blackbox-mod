/*
 * The pad editing screen and the Mixer show what a MIDI controller makes a pad play. Original 1010music Blackbox,
 * firmware 3.1.9. Flash bank 2, leaf code: it calls stock only (at fixed addresses) and bank 2.
 *
 * STOCK. A MIDI CC never changes a setting: a pad's mod slot whose source is MIDI (a CC on a channel, Mod Wheel, MIDI
 * Vol, MIDI Pan) is a modulation the engine adds on top of the knob's setting, like an LFO. The knob keeps showing its
 * own setting, whatever the controller does (CC74 at 127 on Filter: the knob says 0.0 %, the pad plays +98.4 %).
 *
 * 2.7: a CC slot (and MIDI Vol / MIDI Pan) on a knob ccabs.c moves is no modulation any more: the controller moves
 * the knob itself (its setting), so the knob shows its setting and nothing here adds it (the engine adds nothing either:
 * its entry reads 0). What follows is the law for every other MIDI slot (Mod Wheel, Pitch bend, a CC ccabs.c does not
 * move: before its first bind, past ccabs.c's table).
 * THIS. The screens show what is heard: a knob's needle and its number follow the controller, the number in cyan
 * (palette 5) while it differs from the setting, and a small orange dot (palette 57, Orange's bright shade) past the
 * needle's end marks the setting itself. The pad editing view: its Main / LFO / LFO+ knobs and its list pages' rows
 * (Pan on Conf; Start, Length, Loop Start, Loop End, a Slicer's Slice on Pos); the Waveform screen (screen 0x12, view vtable
 * 0x080f0004):
 * its four corner knobs; an FX cell's knob page (screens 0x23 / 0x24, view vtable 0x080f07bc: Delay, Reverb); the Mixer:
 * each pad's Level text and Pan marker; FX3's and FX4's knob pages (the same view, rows 3 / 4: fx34.h's targets); a
 * sequence's screen (screen 0x1f..0x21, view vtable 0x080f0f50) and its step screen (screen 0x17, view vtable 0x080f0084):
 * their Step Len and Step Count knobs. 2.9: Main+'s eight knobs (page2.c), as Main's: what a MIDI source adds is on the
 * white needle and in the number, all of it on the grey one. Sound: unchanged (nothing here is read by the engine). The MIDI sources are CC,
 * Pitch bend (2.7), Mod Wheel, MIDI Vol and MIDI Pan.
 *
 * THE GREY NEEDLE (2.7). A big knob with a slot from any other source (LFO, LFO 2 / 3, MOD SEQ, LIVE REC, ENV, VEL,
 * KEY, EXP1 / EXP2 / PUMP / LINR) gets a second needle in grey (palette 22, themed like the others): the value the
 * engine plays now, stock's own sum (FUN_0806fb30) over all the slots, read back from the engine and clamped by the
 * engine. A LIVE REC take moves the grey needle only, as the engine plays it (while a take plays liverec_eng.c takes the
 * knob and its CC slots out of the sum and its lane gives the take: a take the voice does not play does not move it);
 * the white needle, its number and its dot stay the setting and the MIDI sources, as above. The Mixer's Pan the same: a
 * take is its grey marker's. The rows (no needle), the Waveform screen's knobs and the Mixer's Level (numbers) show the
 * take itself, the value the engine plays (below, LREC). The grey needle is drawn under the white one, and only where its
 * pixels differ (a knob whose two needles meet draws what it drew before). The Main
 * page's Level, Filter, Pitch, Res, Attack, Decay and Release, the LFO page's Rate (free or synced) and Depth, the Gran
 * page's Speed (Sample-type pads; Clip / Slicer pads: the Main page's), the Delay's Time, Feedback and Cutoff, the
 * Reverb's Decay, Damping and Pre-delay; on the Mixer, a grey Pan marker under the pad's own. The list pages, the LFO+
 * page and the corner knobs have no needle: nothing changes there. 2.9: Main+'s eight knobs, their value padfx.c's own
 * number (pdfx_heard: no voice, no sum to look for), drawn from page2.c's frame (ccv_pf). 2.12: FX 3's and FX 4's eight
 * (a macro moves them), fx34.c's own number too (fx34_heard: fx34_grey).
 * WHERE THE ENGINE KEEPS IT: a Sample-type pad's newest voice (its own pad's, still sounding), else the pad's own copy
 * of the parameter with the voice sources a note attaches put on it as stock (FUN_0805623c) and envmod.c do: the slots
 * as they are now, the last note's VEL / KEY / LFO / ENV (ENV back at 0), LFO 2 / 3 and MOD SEQ moving on. A Clip /
 * Slicer pad: the layer that plays (its amp envelope running; the one fading out, else the last one). The Delay's: in
 * its own, after the pads; the Reverb's: in its instance. The object is copied (and read again: a copy torn by the
 * audio task keeps last frame's needle), checked (count, order, every source in RAM: the very order summed, so on
 * the pad's own copy after its order was made anew) and summed by stock's own code on the copy.
 * CPU: once a frame, per grey knob, one sum and, when its value changed, its two needles' ends (stock's maths); the
 * knob is marked for a redraw only when a grey pixel moves. A pad without such slots: as before, but ~4 instructions a
 * slot for the signature.
 * THE FX GRID'S SEND BARS (2.7): with a pad picked, a bar whose send has an LFO, LFO 2 / 3, MOD SEQ or LIVE REC slot
 * shows a grey line where its fill would end at the position the send's mix plays now (fxsend.c fxs_heard: the fader,
 * or a LIVE REC take's, plus the slots' sum exactly as the mix sums it, clamped to the bar; 0 where the mix leaves the
 * send out), drawn on the partial layer over stock's bar, only where it is not where the fill ends. A CC moves the fader
 * itself (fxsend.c), so the fill follows it as before. Once a frame on the grid: a few loads; with a marker, its send's
 * sum; a redraw only when a line moves.
 *
 * HOW, without one byte of bank 1:
 *  - once a GUI frame, wt_poll_b2 (bank 2, theme.c's compose hook, before the frame is drawn) calls ccv_frame. On any
 *    other screen: a few loads and out. On these two: the shown pads' MIDI slots and their sources' values folded into
 *    a signature (in the J3 block). Only when it changes (a controller moved, another pad or page shown) are the widgets
 *    of the slots' targets given this file's vtable (once) and marked for a redraw the way stock's own setters mark them.
 *  - the widget's draw (its vtable: a copy of stock's with the two draws replaced, put on the instance only by the above,
 *    so only with bank 2 live): stock's own setter with the heard value, stock's draw, then every byte the setter
 *    changed put back. Outside its own draw a widget holds exactly what stock gave it - a turn starts from the setting,
 *    never from the heard value, so a setting never jumps, and no put-back hook is needed.
 *
 * THE HEARD VALUE, as the engine computes it (test_ccvis.py holds every row against the engine's own mod sums,
 * FUN_0806fb30, read live): the engine sums the setting (normalised) and amount x source per slot, clamps, plays it;
 * here, in the setting's units: heard = clamp(setting + k x sum(amount / 1000 x source)), rounded. The source: a CC
 * slot (src 0x8000 | ch << 7 | cc) reads stock's CC table (*0x240445d0: per channel, CC 0..119, a 0..1 copy at + 0x2b4
 * and a -1..1 copy at + 0x2f4, written by FUN_0804fad0 for every CC message); Mod Wheel / MIDI Vol / MIDI Pan (src
 * 0x1a / 0x1c / 0x1d) read the pad's engine object (its pads in column order, 0x1390 bytes each, engine_pad0() the
 * first: the floats FUN_080596b0 writes at + 0x128 / + 0x130 / + 0x138 for the pad's MIDI In channel). A CC above 119
 * never reaches the table (the engine ignores it too).
 * A SEQUENCE: its player (vtable 0x080d0744, FUN_0805c518) has three sums, the modulation alone, which its slot dispatch
 * @0x0805c108 binds for Step Count (+ 0x278, -1..1), Step Len (+ 0x2ac, 0..1) and Transpose (+ 0x2e0; on no knob these
 * screens show); the binder FUN_0804e7fc hands it a CC's 0..1 copy (the -1..1 one only for Pitch and Filter). Step
 * Count plays (int)(setting + 512 x sum), fused, 1..512 (FUN_0805d8c4 @0x0805dd14); Step Len the index + (int)(15 x the
 * sum to the nearest 1/15), 0..14, when that is not 0 (FUN_0805cac0, FUN_0806fbd8). The slots are the active layer's
 * (setting 0xc0 of layer 0's store picks it, as the app's set path FUN_0809fa50 does).
 * LREC (liverec.h): on a row, a corner knob and the Mixer's Level an LREC slot is a hand on the knob while its take plays
 * (LR_U_PLAYING) on the lane's own pad, nothing otherwise. The number is the engine's own value (2.7, take_heard): the
 * take plays instead of the setting, not on top of it (liverec_eng.c has the setting and the CC slots out of the sum, or
 * writes the pad's int), so the engine's sum is read, its LFOs and the like left out (up to 2.6: the setting + the lane's
 * value, a number nothing played).
 * On a big-knob page (the pad view's Main, LFO, LFO+ / Gran) and on the Mixer's Pan it is no hand (2.7): the
 * grey needle / marker shows the take; the lanes' values stay out of the signature there (the grey pass redraws what
 * moves).
 * CPU: GUI task only; the audio task runs none of it. Per frame on the two screens: one pass over the shown pads' MIDI
 * slots (a few loads each). Per change: a walk of the view's widgets. Per draw of a widget whose heard value differs:
 * one value format and a copy back.
 */
#include <stdint.h>
#include "midi/ccabs.h"
#include "fx/fx34.h"
#include "core/j3.h"
#include "modulation/lfo.h"
#include "liverec/liverec.h"
#include "padfx/padfx.h"
#include "pads/padshape.h"
#include "pads/page2.h"
#include "chop/slicedir.h"
#include "stepmod/stepmod.h"

#define FN(addr) ((addr) | 1u)
typedef int (*setting_fn)(const void *store, int param);
typedef void (*draw_fn)(uint8_t *w, const uint8_t *dc);
typedef void (*clip_fn)(uint8_t *w, const uint8_t *dc, const void *clip);
typedef void (*kv_fn)(uint8_t *w, int v);
typedef float (*frac_fn)(const uint8_t *w);
typedef float (*trig_fn)(float a);
typedef void (*pixel_fn)(void *layer, unsigned x, unsigned y, int colour);
typedef void (*vfn)(void);

#define fw_setting  ((setting_fn)FN(0x08093e9c))
#define fw_bk_draw  ((draw_fn)FN(0x080a9900))     /* the big knob's draw: its labels, then its arc / its needle */
#define fw_kids_clip ((clip_fn)FN(0x080aeb1c))    /* any widget's clipped draw: its children */
#define fw_rk_draw  ((draw_fn)FN(0x080b115e))     /* the row knob's draw: its labels (and an image, if it has one) */
#define fw_bk_text  ((kv_fn)FN(0x080a9120))       /* the big knob's value text, from its + 0x98 */
#define fw_rk_value ((kv_fn)FN(0x080b0790))       /* the row knob's value setter (its turn state, its texts) */
#define fw_bk_frac  ((frac_fn)FN(0x080a8b5c))     /* the big knob's needle, 0..1, from its + 0x98 */
#define fw_cos      ((trig_fn)FN(0x080c7958))
#define fw_sin      ((trig_fn)FN(0x080c7f4c))
#define fw_pixel    ((pixel_fn)FN(0x0808f524))
typedef int (*fmt_fn)(char *to, unsigned n, const char *fmt, ...);
typedef void (*ltext_fn)(uint8_t *label, const char *text);
#define fw_snprintf ((fmt_fn)FN(0x080c89f4))
#define fw_lab_text ((ltext_fn)FN(0x080c3b98))     /* a label's text (+ 0x31, 31 characters at most) */
#define STEP_LEN_NAMES ((const char *const *)0x080ecaa8u)   /* Step Len's list (its registration, FUN_0808c0d8) */

#define GUI         (*(uint8_t *const volatile *)0x24002e6cu)
#define GUI_VIEW    0x2b4
#define MIDI_OBJ    (*(uint8_t *const volatile *)0x240445d0u)
#define PADS_VT     0x080d0890u
#define PAD_OBJ_N   0x1390u
#define APP_PADS    (0x24020088u + 0x1840u)

/* WHERE THE PADS ARE. Stock's FUN_080525f0 builds the engine's stages once, at boot (main -> FUN_0804c1a4 -> FUN_080530fc
   -> it; no other caller), from the permanent allocator (never freed), and links each to the one made after it (+ 0x10):
   ... the last sequence's player, one more stage (vtable 0x080cffd4), then each pad's Clip / Slicer part (PADS_VT) and,
   B_OFF after it, its Sample part, pad 0 first. The engine keeps the players in a table (+ 0x127d0, 17 of them): the
   chain starts there, from the engine's pointer, which stock keeps at 0x2400a9c0 + 0x9a74 (written once, FUN_0804c1a4).
   No word of it moves while the box runs, whatever project is loaded (test_ccptr.py).
   NOT 0x2400a9c0 + 0x10810, as up to 2.6: that word, 0x2401b1d0, is inside the audio task's stack. It holds what the
   last audio block, or an interrupt during it, left there; the GUI task followed it and faulted (on the unit: PC in
   srcs_get, BFAR 0x276bc201).
   -> pad 0's Sample part, or 0 (no engine yet, or anything out of place): a pointer is followed only once it is aligned
   and in its memory, with all that is read behind it, and the last one must have its stage's vtable: a frame can skip its
   work, never fault. A few plain loads, no call: source()'s callers keep their registers. */
#define ENGINE_PTR  (*(const volatile uint32_t *)(0x2400a9c0u + 0x9a74u))
#define ENG_LAST_SEQ 0x12810u       /* the players' table, its last entry: the 16th sequence's */
#define STAGE_NEXT  0x10
#define B_OFF       0xdc0u          /* a pad's Clip / Slicer part: its Sample part - 0xdc0 */
#define PADS_SPAN   0x15000u        /* what is read from pad 0's Clip / Slicer part: 16 pads, then the Delay's sums */
static inline __attribute__((always_inline)) int ptr_ok(uint32_t p, uint32_t lo, uint32_t bytes)
{
    p -= lo;                         /* a pointer off its word is above any bound once turned */
    return (p >> 2 | p << 30) < bytes / 4u;
}

static inline __attribute__((always_inline)) const uint8_t *engine_pad0(void)
{
    uint32_t p = ENGINE_PTR;
    if (!ptr_ok(p, 0x24000000u, 0x80000u - ENG_LAST_SEQ))
        return 0;
    p = *(const uint32_t *)(p + ENG_LAST_SEQ);
    if (!ptr_ok(p, 0xc0000000u, 0x4000000u - PADS_SPAN))
        return 0;
    p = *(const uint32_t *)(p + STAGE_NEXT);
    if (!ptr_ok(p, 0xc0000000u, 0x4000000u - PADS_SPAN))
        return 0;
    p = *(const uint32_t *)(p + STAGE_NEXT);
    if (!ptr_ok(p, 0xc0000000u, 0x4000000u - PADS_SPAN) || *(const uint32_t *)p != PADS_VT)
        return 0;
    return (const uint8_t *)p + B_OFF;
}

#define VT_MIXER    0x080f0f10u
#define VT_PADVIEW  0x080f1284u
#define VT_WAVE     0x080f0004u   /* the Waveform screen: its pad ref (u16) at + 0x29c, its four knobs 0x2e0 apart */
#define PV_PAD      0xd814      /* u16 row << 4 | col (the view's pad ref at + 0xd810) */
#define PV_PAGE     0xf6cc
#define PV_ROWS     (0xd50 + 0x9868)
#define PV_ROW0     0xe70       /* the rows' knobs: + 0xd50 + 0xe8 + n * 0x328 + 0x38 */
#define PV_ROW_N    0x328
#define PV_ROW_MAX  48
#define PV_BIG0     (0xa5e8 + 0x40)   /* the Main / LFO pages' eight knobs, 0x3d0 apart */
#define PV_BIG_N    0x3d0
#define PV_SIZE     0x10200u

#define VT_BIG      0x080f0144u
#define VT_ROW      0x080f0c88u
#define BK_ID       0x94        /* u16 */
#define BK_VALUE    0x98        /* the setting it shows */
#define BK_PARTIAL  0x9d        /* its needle wants a redraw (FUN_080a93fc sets it) */
#define BK_LABEL    0xa0
#define BK_SMALL    0x3c9
#define RK_ID       0x14
#define ST_SLICES   0x2c        /* ... its slices' count */
#define ST_FRAMES   0x20        /* a pad's store: its sample's frames (stock's Pos page ranges its rows by them) */
#define LABEL_TEXT  0x31
#define LABEL_COLOUR 0x53
#define PAL_CYAN    5
#define PAL_ORANGE  57

/* the targets: what the engine's mod sum for each id does with a slot (test_ccvis.py reads every row back from the
   engine: which CC copy its slots point at, the slot's amount, the sum's clamp) */
struct tgt {
    uint16_t id;
    uint8_t bi;         /* 1: a CC slot reads the -1..1 copy */
    uint8_t mode;       /* SUM_WHOLE: the engine's sum holds the setting too, so its clamp is the heard value's;
                           SUM_PITCH: the sum is clamped alone (octaves, 4 either way), then added to the setting;
                           SUM_LEVEL: as SUM_WHOLE, the setting in the sum as 1 + dB / 64 (the pad object's + 0x150),
                           the sum clamped to 0 .. 1.1875 and played as (sum - 1) x 64 dB by FUN_08060880, which is
                           silent at 0 or less: shown as the knob's bottom (-96 dB);
                           SUM_POS: the sum is clamped alone (-1..1) and played as setting + (int)(frames x sum), the
                           sample's frames (FUN_080636f0 of the voice's sample; here the pad's store's, + 0x20, which
                           stock's Pos page ranges its rows to), clamped to 0 .. frames + hi (Start FUN_08056f0c, Length
                           FUN_08056e84, Loop Start / End @0x08057384 / 0x08057340): rows only */
    int32_t k;          /* setting units per 1.0 of amount x source */
    int32_t lo, hi;     /* the clamp, in setting units */
};
#define SUM_WHOLE 0
#define SUM_PITCH 1
#define SUM_LEVEL 2
#define SUM_POS 3
#define SUM_STEPS 4     /* Step Count: the sum alone, -1..1; (int)(setting + k x sum), fused; lo..hi */
#define SUM_STEPLEN 5   /* Step Len: the sum alone, 0..1, to the nearest 1/k; + (int)(k x that), lo..hi, unless 0 */
#define SUM_SLICE 6     /* a Slicer's (ChopShop's) Slice, 1 .. its slices: slice_heard */
#define SUM_REV 7       /* Reverse, On or Off (revmod.c): rev_heard. A Slicer's Direction has its slots on Reverse too */
#define SUM_ROW 8       /* a row of the POS page whose slots are not the engine's (Texture's two): row_heard */
#define LEVEL_OFF (-96000)
static const struct tgt tgts[] = {
    {0x11, 0, SUM_WHOLE, 1000, 0, 1000},         /* Res */
    {0xc8, 1, SUM_WHOLE, 1000, -1000, 1000},     /* Filter */
    {0x62, 0, SUM_WHOLE, 2000, -1000, 1000},     /* Pan (the engine doubles the amount) */
    {0x3c, 0, SUM_WHOLE, 1000, 0, 1000},         /* Attack */
    {0x3e, 0, SUM_WHOLE, 1000, 0, 1000},         /* Decay */
    {0x40, 0, SUM_WHOLE, 1000, 0, 1000},         /* Release */
    {0x09, 0, SUM_WHOLE, 1000, 0, 1000},         /* LFO Rate */
    {0x0b, 0, SUM_WHOLE, 1000, 0, 1000},         /* LFO Depth (the sum may reach -1: the knob stops at 0) */
    {0x5d, 0, SUM_WHOLE, 2000, 0, 2000},         /* Grain Speed (the engine doubles the amount) */
    {0x5c, 1, SUM_PITCH, 12000, -24000, 24000},  /* Pitch: 1/1000 semitone, the sum in octaves */
    {0x04, 0, SUM_LEVEL, 64000, -64000, 12000},  /* Level: mdB */
    {0x8f, 0, SUM_POS, 0, 0, -1},                /* Start: frames */
    {0x90, 0, SUM_POS, 0, 0, 0},                 /* Length */
    {0x91, 0, SUM_POS, 0, 0, -1},                /* Loop Start */
    {0x92, 0, SUM_POS, 0, 0, -1},                /* Loop End */
    {0x4e, 0, SUM_SLICE, 0, 1, 128},             /* Slice */
};
#define NT ((int)(sizeof tgts / sizeof tgts[0]))
#define T_PAN   (&tgts[2])      /* the Mixer's two, asked for by every cell's draw */
#define T_LEVEL (&tgts[10])
/* Main+'s nine (padfx.c's sums: the setting and every slot, held to the range, a list to the nearest of its names), in
   pf_ids' order; a table of their own, so that no other knob's search gets longer */
static const struct tgt pf_tgts[PF_N] = {
    {0xeb, 0, SUM_WHOLE, 1000, 0, 1000},         /* Cutoff */
    {0xec, 0, SUM_WHOLE, 1000, 0, 1000},         /* Res */
    {0xed, 0, SUM_WHOLE, 3, 0, 3},               /* Mode */
    {0xee, 0, SUM_WHOLE, 2, 0, 2},               /* Filter */
    {0x182, 0, SUM_WHOLE, 16, 0, 16},            /* Sync */
    {0x183, 0, SUM_WHOLE, 1000, 0, 1000},        /* Feedback */
    {0x194, 0, SUM_WHOLE, 1000, 0, 1000},        /* Send */
    {0x17d, 0, SUM_WHOLE, 4, 0, 4},              /* the delay's Mode */
    {0x184, 0, SUM_WHOLE, TIME_TOP, 0, TIME_TOP},   /* Time: a place in its list */
};
/* a Granular pad's (grain.c): 0 .. 1000, the setting and every slot, held to the range; Pitch Mode a list */
static const struct tgt gr_tgts[2] = {{0x17c, 0, SUM_WHOLE, 1000, 0, 1000}, {0x5a, 0, SUM_WHOLE, GR_MODES - 1, 0, GR_MODES - 1}};
/* Texture's Grain Size (10 .. 200 ms) and Scatter: rows only (row_heard) */
static const struct tgt tx_tgts[TXM_N] = {{P_TXSIZE, 0, SUM_ROW, TX_SIZE_MAX - TX_SIZE_MIN, TX_SIZE_MIN, TX_SIZE_MAX}, {P_TXSCAT, 0, SUM_ROW, TX_SCAT_MAX, 0, TX_SCAT_MAX}};
/* Reverse, a Clip's, and a Slicer's Direction (1: Reversed): rows only. A table of their own too */
static const struct tgt rev_tgts[3] = {{P_REVERSE, 0, SUM_REV, 0, 0, 1}, {P_CREV, 0, SUM_REV, 0, 0, 1}, {P_DIR, 0, SUM_REV, 0, 0, 3}};
/* an FX cell's (pad NO_PAD): every sum holds the setting (/ 1000), reads the CC's 0..1 copy, clamps 0..1 (the Delay's
   and the Reverb's sums, FUN_0806fb30; the Reverb's dispatch @0x08062fa8). The Delay's synced time (0x33, a list) is
   left as stock shows it. */
static const struct tgt fx_tgts[] = {
    {0x32, 0, SUM_WHOLE, 1000, 0, 1000},         /* Delay time */
    {0x38, 0, SUM_WHOLE, 1000, 0, 1000},         /* Feedback */
    {0x0e, 0, SUM_WHOLE, 1000, 0, 1000},         /* Cutoff */
    {0x37, 0, SUM_WHOLE, 1000, 0, 1000},         /* Reverb decay */
    {0x3a, 0, SUM_WHOLE, 1000, 0, 1000},         /* Damping */
    {0x3b, 0, SUM_WHOLE, 1000, 0, 1000},         /* Pre-delay */
    /* FX3 / FX4 (rows 3 / 4, fx34.h FX34_MOD_TARGETS): the whole range per 1.0 of the sum, as the 0..1000 knobs above */
    {0x166, 0, SUM_WHOLE, 15, 1, 16},            /* Bits */
    {0x167, 0, SUM_WHOLE, 1000, 0, 1000},        /* Crush */
    {0x168, 0, SUM_WHOLE, 1000, 0, 1000},        /* Drive */
    {0x169, 0, SUM_WHOLE, 36000, -24000, 12000}, /* Gain: mdB */
    {0x16a, 0, SUM_WHOLE, FL_RATES - 1, 0, FL_RATES - 1},     /* Rate: a step */
    {0x16b, 0, SUM_WHOLE, 1000, 0, 1000},        /* Depth */
    {0x16c, 0, SUM_WHOLE, 1900, -950, 950},      /* Feedback */
    {0x16d, 0, SUM_WHOLE, FL_DELAYS - 1, 0, FL_DELAYS - 1},   /* Delay: a step */
};
#define NO_PAD 0xffu
#define FX34_KNOB0 0x166u       /* FX 3's four knobs, then FX 4's */
#define FX3_CELL 0x330u         /* .. their cells: 0x330, 0x340 */
/* a sequence's (pad SEQ_PAD): its player's sums, the modulation alone (see the top) */
static const struct tgt seq_tgts[] = {
    {0x85, 0, SUM_STEPLEN, 15, 0, 14},           /* Step Len: its list index */
    {0x86, 0, SUM_STEPS, 512, 1, 512},           /* Step Count */
};
#define SEQ_PAD 0xfeu

#define LIVE_PADVIEW 1
#define LIVE_MIXER 2
struct ccv {
    uint32_t sig;
    uint8_t *view;
    uint8_t *store;
    uint8_t pad;        /* the engine's pad index: col * 4 + row */
    uint8_t live;       /* LIVE_PADVIEW / LIVE_MIXER: the screen the state is for; 0 none */
    uint16_t id;
    uint8_t grey;       /* 2.7: the big knobs with a grey needle (bit i: knob i) */
    uint8_t wdrv;       /* ... those a MIDI source moves too (their white needle: the heard value) */
    uint8_t cls;        /* the pad is a Clip / Slicer */
    uint8_t layer;      /* ... the layer it played last */
    uint16_t big0;      /* the view's first big knob */
    uint16_t mgrey;     /* the Mixer: the pads with a grey Pan marker (bit col * 4 + row); Main+: its knobs with a grey
                           needle (not in `grey`: ccv_pf) */
    uint16_t mwdrv;     /* ... whose Pan a MIDI source moves too */
    uint16_t mcls;      /* ... that are Clip / Slicer pads */
    uint16_t mlayer;    /* ... the layer each played last */
    uint8_t lastv;      /* the shown pad's last voice (its index + 1; 0: none seen) */
    uint8_t bdrv;       /* 2.7: the big knobs driven at the last change (bit i: knob i) */
};
_Static_assert(sizeof(struct ccv) <= J3_CCVIS_BYTES, "ccvis' state outgrew its room in the J3 block");

static struct ccv *state(void)
{
    uint8_t *j = j3_block_b2();
    return j ? (struct ccv *)(j + J3_CCVIS) : 0;
}

static const struct tgt *tgt_of(unsigned id, unsigned pad)
{
    const struct tgt *t = pad < 16u ? tgts : pad == SEQ_PAD ? seq_tgts : fx_tgts;
    int n = pad < 16u ? NT : pad == SEQ_PAD ? 2 : (int)(sizeof fx_tgts / sizeof fx_tgts[0]);
    for (int i = 0; i < n; i++)
        if (t[i].id == id)
            return &t[i];
    if (__builtin_expect(pad < 16u && id - 0xebu <= 0x194u - 0xebu, 0)) {
        int k = pf_index(id);
        if (k >= 0)
            return &pf_tgts[k];
    }
    if (pad < 16u && gr_maybe(id) && gr_index(id) >= 0)
        return &gr_tgts[gr_index(id) == GR_MODE];
    if (pad < 16u && (id == P_REVERSE || id == P_CREV || id == P_DIR))
        return &rev_tgts[id == P_DIR ? 2 : id == P_CREV];
    if (pad < 16u && txm_index(id) >= 0)
        return &tx_tgts[txm_index(id)];
    return 0;
}

/* where the MIDI sources are, looked up once per pass: the pads only when a slot asks for them */
struct srcs {
    const uint8_t *midi, *p0;
};
#define P0_LATER ((const uint8_t *)1)

static inline __attribute__((always_inline)) void srcs_get(struct srcs *x)
{
    x->midi = MIDI_OBJ;
    x->p0 = P0_LATER;
}

/* 2.7: LIVE REC is a hand on knob id of the screen shown (not on a big-knob page, the pad view's pages 0, 2, 3, nor on
   the Mixer's Pan: the grey needle / marker shows its take there; the pad view's lists, pages 1 and 4, the Mixer's Level
   and every other screen: a hand, as before). Plain loads (as LR_PRISM_MEM below): source() stays a function of memory
   only for its callers */
static inline __attribute__((always_inline)) int lr_hand_screen(unsigned id)
{
    const uint8_t *g = *(uint8_t *const *)0x24002e6cu, *v = g ? *(const uint8_t *const *)(g + GUI_VIEW) : 0;
    uint32_t vt = v ? *(const uint32_t *)v : 0u, page = vt == VT_PADVIEW ? *(const uint32_t *)(v + PV_PAGE) : 1u;
    return vt == VT_MIXER ? id != 0x62u : page == 1u || page == 4u;
}

/* LREC (src 0x2000..0x3fff): its lane's value while the take plays, on its own pad only (pad: col * 4 + row; a pasted
   pad's copy of another pad's code, before liverec_eng.c gives it a lane of its own, shows nothing), where it is a hand
   on the slot's knob id (above). Asked only for an LREC code. No call in it (liverec_eng.c lr_lane_of's lookup, written
   out: the
   J3 block as padshape.c's master_block_b2 / j3_block_b2 find it, its pool, the lane, its generation): source() stays
   a leaf, so its callers' loops keep the registers they had (a call there costs every slot of every pass) */
#define LR_PRISM_MEM (*(const uint32_t *)0x38800f70u)   /* padshape.c master_block_b2 (plain loads: source() stays a
                                                          function of memory only, as before, for its callers) */
#define LR_PRISM_CHECK (*(const uint32_t *)0x38800f74u)
#define LR_MASTER_BYTES (0x56800u + 0x3e110u)
static inline __attribute__((always_inline)) const float *lr_source(unsigned src, unsigned pad, unsigned id)
{
    if (pad >= 16u || LR_LANE(src) >= LR_LANES || !(*(const uint32_t *)0x580244e0u & (1u << 28)) || !lr_hand_screen(id))
        return 0;
    uint32_t m = LR_PRISM_MEM;
    if (m < 0xc0000000u || m >= 0xc4000000u - LR_MASTER_BYTES || (m ^ 0x5052534du) != LR_PRISM_CHECK)
        return 0;
    uint32_t j = *(const uint32_t *)(m + J3_PTR_OFFSET);
    if (j < 0xc0000000u || j > 0xc4000000u - J3_BYTES)
        return 0;
    const struct lr_pool *p = ((const struct lr_state *)(j + J3_LREC))->pool;
    if (!p || p->magic != LR_POOL_MAGIC)
        return 0;
    const struct lr_lane *l = &p->lane[LR_LANE(src)];
    return l->bound != LR_FREE && l->gen == LR_GEN(src) && (l->ui & LR_U_PLAYING) &&
           l->owner == LR_OWN_PAD((pad & 3u) * 4u + (pad >> 2)) ? &l->value : 0;
}

/* a MIDI source's value as the engine reads it; 0 = not a MIDI source (or nothing behind it). pad: 0..15, NO_PAD: CCs only;
   id: the slot's knob (asked for an LREC code only).
   (Inline: what the calls cost pays for engine_pad0's checks, a frame costs less than in 2.6.) */
static inline __attribute__((always_inline)) const float *source(struct srcs *x, unsigned src, int bi, unsigned pad,
                                                                 unsigned id)
{
    if (src >= LR_SRC) {                      /* MIDI CC (0x8000 up), SEQ (0x4000 up), LREC (0x2000 up) */
        if (src & 0x8000u) {
            unsigned cc = src & 0x7fu;
            if (cc > 0x77u || !x->midi)
                return 0;
            const uint8_t *t = *(const uint8_t *const *)(x->midi + (bi ? 0x2f4u : 0x2b4u) + ((src >> 5) & 0x3cu));
            return t ? (const float *)(t + cc * 8u + 4u) : 0;
        }
        return src < STEPMOD_SRC ? lr_source(src, pad, id) : 0;   /* LREC; SEQ is no hand */
    }
    static const uint16_t at[5] = {0x140, 0x128, 0, 0x130, 0x138};
    unsigned k = src - 0x19u;                 /* Pitch bend 0 (2.7), Mod Wheel 1, MIDI Vol 3, MIDI Pan 4 */
    if (k > 4u || k == 2u || pad >= 16u)
        return 0;
    if (x->p0 == P0_LATER)
        x->p0 = engine_pad0();
    if (!x->p0)
        return 0;
    return (const float *)(x->p0 + pad * PAD_OBJ_N + at[k]);
}

struct slot {
    int32_t amount;
    uint16_t src, dest, n, pad;
};

/* 2.7: slot src on knob id of store is one ccabs.c moves the knob for (a CC, MIDI Vol, MIDI Pan): no modulation */
static inline __attribute__((always_inline)) int cc_moved(const uint8_t *store, unsigned id, unsigned src)
{
    return src >= 0x8000u ? cca_moves(store, id, src) : (src | 1u) == 0x1du && cca_ctls() && cca_moves(store, id, src);
}

static int take_heard(const uint8_t *store, unsigned pad, const struct tgt *t, const float *value, int *out);
static int slice_heard(const uint8_t *store, unsigned pad, const float *value, int v, int *out);

/* the hands on a row whose slots are no part of the engine's (target id), added up. 0 none, 2 a take plays: instead of the row and of
   the CC slots (liverec_eng.c); else 1 */
static __attribute__((noinline)) int hands(const uint8_t *store, unsigned pad, unsigned id, float *of)
{
    const struct slot *sl = *(const struct slot *const *)(store + 0x10);
    unsigned n = sl ? *(const uint16_t *)(store + 0x14) : 0u, any = 0, played = 0;
    float sum = 0.0f, cc = 0.0f;
    struct srcs x;
    srcs_get(&x);
    for (; n; n--, sl++) {
        const float *s = sl->dest != id || cc_moved(store, id, sl->src) ? 0 : source(&x, sl->src, 0, pad, id);
        if (!s)
            continue;
        any = 1;
        played |= LR_IS_SRC(sl->src);
        *(sl->src & 0x8000u ? &cc : &sum) += (float)sl->amount * 0.001f * *s;
    }
    *of = played ? sum : sum + cc;
    return any ? 1 + (int)played : 0;
}

/* Reverse, or a Slicer's Direction, with a hand on it: revmod.c's rule on the MIDI slots (1 = a step of a CC): 1 or more On
   (Reversed), -1 or less Off, else the row's own v; Direction: its own v unless On */
static __attribute__((noinline)) int rev_heard(const uint8_t *store, unsigned pad, const struct tgt *t, int v, int *out)
{
    float sum;
    const int any = hands(store, pad, P_REVERSE, &sum), played = any == 2;
    if (!any)
        return 0;
    int on = sum > 0.9f / 127.0f, row = played || sum < -0.9f / 127.0f ? 0 : v;
    *out = on ? 1 : t->id == P_DIR ? v : row;
    return 1;
}
/* Texture's Grain Size and Scatter (txmod.c): the row's v and its hands, held to its range */
static __attribute__((noinline)) int row_heard(const uint8_t *store, unsigned pad, const struct tgt *t, int v, int *out)
{
    float sum;
    const int any = hands(store, pad, t->id, &sum);
    if (!any)
        return 0;
    sum = (float)(any == 2 ? t->lo : v) + (float)t->k * sum + 0.5f;
    *out = sum < (float)t->lo ? t->lo : sum > (float)t->hi ? t->hi : (int)sum;
    return 1;
}

/* the heard value of setting v of target t on a pad (its store, the engine's index for it); 0 = no MIDI slot drives
   it. *out holds the sample's frames on the way in (SUM_POS). Global for test_ccvis.py, which calls it as ccv_heard. */
static int heard_of(const uint8_t *store, unsigned pad, const struct tgt *t, int v, int *out)
{
    if (t->mode >= SUM_REV)
        return (t->mode == SUM_REV ? rev_heard : row_heard)(store, pad, t, v, out);
    const struct slot *sl = *(const struct slot *const *)(store + 0x10);
    unsigned n = *(const uint16_t *)(store + 0x14);
    float sum = 0.0f;
    int any = 0;
    struct srcs x;
    srcs_get(&x);
    for (unsigned i = 0; sl && i < n; i++) {
        if (sl[i].dest != t->id || cc_moved(store, t->id, sl[i].src))
            continue;                         /* (2.7: the knob is moved by it: its setting is what is heard) */
        const float *s = source(&x, sl[i].src, t->bi, pad, t->id);
        if (s) {
            if (LR_IS_SRC(sl[i].src) && (t->mode == SUM_SLICE ? slice_heard(store, pad, s, v, out)
                                                              : take_heard(store, pad, t, s, out)))
                return 2;                     /* 2.7: a take plays: the engine's own value */
            sum += (float)sl[i].amount * 0.001f * *s;
            any = 1;
        }
    }
    if (!any)
        return 0;
    if (t->mode == SUM_POS) {
        int fr = *out, p = v + (int)((float)fr * (sum < -1.0f ? -1.0f : sum > 1.0f ? 1.0f : sum));
        if (fr <= 0)
            return 0;
        fr += t->hi;
        *out = p < 0 ? 0 : p > fr ? fr : p;
        return 1;
    }
    if (t->mode >= SUM_STEPS) {
        int h;
        if (t->mode == SUM_SLICE)
            return slice_heard(store, pad, 0, v, out);
        if (t->mode == SUM_STEPS) {
            h = (int)__builtin_fmaf(sum < -1.0f ? -1.0f : sum > 1.0f ? 1.0f : sum, (float)t->k, (float)v);
        } else {
            const float q = 0.0666666701f;          /* FUN_0805cac0's 1 / 15 */
            sum = sum < 0.0f ? 0.0f : sum > 1.0f ? 1.0f : sum;
            h = (int)((float)(int)(sum / q + 0.5f) * q * (float)t->k);
            if (!h) {
                *out = v;
                return 1;
            }
            h += v;
        }
        *out = h < t->lo ? t->lo : h > t->hi ? t->hi : h;
        return 1;
    }
    if (t->mode == SUM_PITCH)
        sum = sum < -4.0f ? -4.0f : sum > 4.0f ? 4.0f : sum;
    float h = (float)v + (float)t->k * sum;
    if (t->mode == SUM_LEVEL && h <= (float)t->lo) {
        *out = LEVEL_OFF;
        return 1;
    }
    h = h < (float)t->lo ? (float)t->lo : h > (float)t->hi ? (float)t->hi : h;
    *out = (int)(h < 0.0f ? h - 0.5f : h + 0.5f);
    return 1;
}

int ccv_heard(const uint8_t *store, unsigned pad_id, int v, int *out)   /* pad_id: the pad's index << 16 | the id */
{
    const struct tgt *t = tgt_of(pad_id & 0xffffu, pad_id >> 16);
    return t && heard_of(store, pad_id >> 16, t, v, out);
}

static int heard(const struct ccv *c, const struct tgt *t, int v, int *out)
{
    return heard_of(c->store, c->pad, t, v, out);
}

/* the shown pad view's state, if knob w is one of its knobs */
static const struct ccv *owner(const uint8_t *w)
{
    const struct ccv *c = state();
    if (!c || c->live != LIVE_PADVIEW || !c->view || (uint32_t)(w - c->view) >= PV_SIZE || GUI == 0 ||
        *(uint8_t *const *)(GUI + GUI_VIEW) != c->view)
        return 0;
    return c;
}

static void save(uint32_t *to, const uint8_t *from, unsigned bytes)
{
    for (unsigned i = 0; i < bytes / 4u; i++)
        to[i] = ((const uint32_t *)from)[i];
}

static void put(uint8_t *to, const uint32_t *from, unsigned bytes)
{
    for (unsigned i = 0; i < bytes / 4u; i++)
        ((uint32_t *)to)[i] = from[i];
}

/* ---- the grey needle (2.7): the value the engine plays now ---- */
#define PAL_GREY    22
typedef float (*sum_fn)(void *o);
typedef float (*qsum_fn)(void *o, float step);
#define fw_sum      ((sum_fn)FN(0x0806fb30))      /* a mod sum: its entries in order (VFMA), clamped; writes + 0x30 */
#define fw_qsum     ((qsum_fn)FN(0x0806fbd8))     /* the same to the nearest step (the LFO's synced Rate: step 1) */
void px_line_b2(const int32_t *p0, const int32_t *p1, uint32_t c, void *s);   /* pixels.c: stock's line, same pixels */

struct msum {                       /* FUN_0806fb30's object */
    struct {
        const uint8_t *src;         /* a source: its value at + 4 */
        float amount;
    } e[4];                         /* entry 0 the setting (Pitch: none), entry slot + 1 a slot (FUN_0806fcd4) */
    uint8_t idx[4];                 /* the entries summed, in this order */
    uint32_t n;
    float lo, hi, out;
};
_Static_assert(sizeof(struct msum) == 0x34, "stock's mod sum object");

#define PAD_ID      0x18
#define PAD_POOL    0x24            /* its voices: 32 of 0x540 bytes */
#define PAD_NEWEST  0x2c
#define PAD_LIST    0x4ec           /* the voice sources a note attaches (envmod.c's struct entry), count at + 0x54c */
#define PAD_COUNT   0x54c
#define VOICE_N     0x540u
#define VOICE_ON    0x2c            /* a voice sounds */
#define B_LAYER     0x410u
#define B_STAGE     (0x260u + 0x258u + 4u)   /* a layer's amp envelope's stage: 0 idle, 4 fading out */
#define P_MODE      0x8b            /* 1 Clip, 2 Slicer */
#define KNOB_HIDDEN 0x30
#define RV_VT       0x080d0814u     /* the reverb's instance, its pointer at pad 0's Clip / Slicer part + 0x13908 */
#define GC_MAGIC    0x4b4e4256u     /* "VBNK" */

/* grey targets: the knob's id, its object in a Sample-type pad's voice (the pad's own copy at + 4) and in a Clip /
   Slicer pad's first layer (0: none there; envmod.c's tables), the sum in the knob's units (tgts[]'s clamps; G_INDEX:
   to the nearest step, FUN_0806fbd8); then an FX cell's (fx_obj) */
#define G_WHOLE 0       /* s x 1000 (the setting / 1000 in the sum; Pan's and Speed's amounts doubled there) */
#define G_PITCH 1       /* the setting + 12000 x s (octaves: the sum holds the modulation alone). The setting: the int the
                           engine's pad holds, which a LIVE REC take of the knob itself plays by writing (liverec_eng.c
                           LR_LOOPS_KNOB: its entry in the sum is at Amount 0) */
#define P_PITCH_A 0x120u            /* ... of a Sample part, of a Clip / Slicer part (liverec_eng.c kfield) */
#define P_PITCH_B 0xa80u
#define G_LEVEL 2       /* (s - 1) x 64 dB, silent at 0 or less: the knob's bottom. With Saturation on (its object's byte
                           set) stock takes the knob out of the sum (1.0 there: 0 dB) and plays it as that object's
                           make-up gain (event 0x39, class A 4 / 0xdb, class B 0x08067c84 / 0x08067d50): added here */
#define P_SAT_A 0x560u              /* the object (od.c), the knob in dB at + 0x10: of a Sample part, ... */
#define P_SAT_B 0xb8cu              /* ... of a Clip / Slicer part */
#define G_INDEX 3       /* the synced LFO Rate's list index */
#define G_PF 4          /* Main+'s, all of them (gtgt_of): padfx.c's number as it is (pdfx_heard) */
static const struct gtgt {
    uint16_t id, va, vb;
    uint8_t mode;
    int32_t lo, hi;
} gtgts[] = {
    {0x04, 0x150, 0x2b8, G_LEVEL, -64000, 12000}, {0xc8, 0x2f8, 0x448, G_WHOLE, -1000, 1000},
    {0x5c, 0x288, 0x2f4, G_PITCH, -24000, 24000}, {0x11, 0x334, 0x484, G_WHOLE, 0, 1000},
    {0x3c, 0x388, 0x514, G_WHOLE, 0, 1000}, {0x3e, 0x3bc, 0x548, G_WHOLE, 0, 1000},
    {0x40, 0x3f0, 0x57c, G_WHOLE, 0, 1000}, {0x09, 0x47c, 0x608, G_WHOLE, 0, 1000}, {0x0a, 0x4b0, 0x63c, G_INDEX, 0, 14},
    {0x0b, 0x448, 0x5d4, G_WHOLE, 0, 1000}, {0x5d, 0x2bc, 0, G_WHOLE, 0, 2000},
    {0x62, 0x184, 0x26c, G_WHOLE, -1000, 1000},
    {0, 1, 1, G_PF, 0, 0},
    {0x32, 0, 0, G_WHOLE, 0, 1000}, {0x38, 0, 0, G_WHOLE, 0, 1000}, {0x0e, 0, 0, G_WHOLE, 0, 1000},
    {0x37, 0, 0, G_WHOLE, 0, 1000}, {0x3a, 0, 0, G_WHOLE, 0, 1000}, {0x3b, 0, 0, G_WHOLE, 0, 1000},
};
#define G_PAN 11u
#define G_PFX 12u
#define G_FX 13u

/* the cache: per big knob its grey and white values and the grey needle's ends when last looked at, per Mixer pad its
   two markers, per FX grid send bar its marker; in the 0x1000 bytes master.c gives lfo.c (lfo.h LFO_GREY_OFFSET),
   rewritten at every rebuild (the pad view's knobs and the grid's bars share bytes: one screen at a time) */
struct gcache {
    uint32_t key;
    union {
        struct gk {
            int32_t g, w;
            int16_t p[4];           /* the grey needle's two ends */
            uint32_t skey;          /* a knob whose grey sources are VEL / KEY only: what its value hangs on */
            uint16_t id;
            uint8_t show, gi, stat, r_[3];   /* its gtgts[] entry; stat: VEL / KEY only */
        } k[8];
        struct gb {
            int16_t h;              /* the grey fill's height when last looked at (-1: not yet) */
            uint8_t show, r_;
            int32_t lr[2];          /* fxsend.c fxs_heard's: the last LIVE REC gain taken back to a fader */
            float hv[2];            /* ... its answer: the position, its LFO / SEQ sum */
            const uint8_t *ents;    /* the fader's entry in its store: the entries, type | count << 16, the offset */
            uint32_t skey;
            uint16_t at;
            int16_t v;              /* the position rounded, of h */
        } b[2];
    };
    struct gm {
        int16_t g, w;
        uint8_t show, r_[3];
    } m[16];
};
_Static_assert(sizeof(struct gcache) <= LFO_GREY_BYTES, "the grey cache outgrew its room");

static int is_midi(unsigned src)
{
    return src >= 0x8000u || src == 0x19u || src == 0x1au || src == 0x1cu || src == 0x1du;
}

/* a slot on id from a source the grey needle shows (not MIDI: those move the white one; LIVE REC too since 2.7): 1, 2
   if every such slot is VEL or KEY (a note's own: the value moves only with a note, a setting or a slot) */
static int greyed(const struct slot *sl, unsigned n, unsigned id)
{
    int r = 0;
    for (unsigned i = 0; i < n; i++)
        if (sl[i].dest == id && sl[i].src && !is_midi(sl[i].src)) {
            if (sl[i].src != 0xdu && sl[i].src != 0xeu)
                return 1;
            r = 2;
        }
    return r;
}

/* the gtgts[] entry of knob id on pad (NO_PAD: an FX cell), cls: a Clip / Slicer pad; -1: none */
static int gtgt_of(unsigned id, unsigned pad, unsigned cls)
{
    unsigned i = pad == NO_PAD ? G_FX : 0u, n = pad == NO_PAD ? sizeof gtgts / sizeof gtgts[0] : G_PFX;
    if (pad >= 16u && pad != NO_PAD)
        return -1;
    for (; i < n; i++)
        if (gtgts[i].id == id)
            return pad == NO_PAD || (cls ? gtgts[i].vb : gtgts[i].va) ? (int)i : -1;
    if (pad == NO_PAD)
        return id - FX34_KNOB0 < 8u ? (int)G_FX : -1;        /* FX 3's, FX 4's: any entry that is no G_PF (fx34_grey asks none) */
    return pf_index(id) >= 0 || (gr_maybe(id) && gr_index(id) >= 0) ? (int)G_PFX : -1;
}

/* where a source may be: RAM, or bank 2's own payload (2.7: liverec_eng.c's `zero`, the knob's and its CC slots'
   source while a LIVE REC take plays, which the engine's sum reads every block; the payload: its header's length,
   checked with the rest before bank 2 runs at all, within sectors 0-5) */
#define B2_LEN (*(const uint32_t *)0x08100008u)
static int ram_ok(uint32_t a)
{
    return !(a & 3u) && (a - 0xc0000000u < 0x4000000u - 8u || a - 0x30000000u < 0x48000u - 8u ||   /* (most are there) */
                         a - 0x24000000u < 0x80000u - 8u || a - 0x20000000u < 0x20000u - 8u ||
                         a - 0x38000000u < 0x10000u - 8u || a - 0x38800000u < 0x1000u - 8u ||
                         (a - 0x08100000u < 0xc0000u - 8u && a - 0x08100000u < B2_LEN - 8u));
}

/* 1 if o is a sum stock can run: at most 4 entries, each index < 4, each source in RAM. Asked of the very order handed
   to stock (an entry outside the order is not looked at: a pointer left there is no one's) */
static inline __attribute__((always_inline)) int sum_ok(const struct msum *o)
{
    if (o->n > 4u)
        return 0;
    for (unsigned i = 0; i < o->n; i++)
        if (o->idx[i] > 3u || !ram_ok((uint32_t)o->e[o->idx[i]].src))
            return 0;
    return 1;
}

/* o = the 12 words at a (all but the result), and 1 if a second read finds them unchanged (the audio task did not
   rewrite them meanwhile) */
static inline __attribute__((always_inline)) int copied(struct msum *o, const uint8_t *a)
{
    const uint32_t *f = (const uint32_t *)a;
    uint32_t *t = (uint32_t *)o, x = 0;
#pragma GCC unroll 12
    for (unsigned i = 0; i < 12u; i++)
        t[i] = f[i];
    __asm__ volatile("" ::: "memory");   /* read again */
#pragma GCC unroll 12
    for (unsigned i = 0; i < 12u; i++)
        x |= t[i] ^ f[i];
    return !x;
}

/* ... and they make a sum stock can run */
static int take(struct msum *o, const uint8_t *a)
{
    return copied(o, a) && sum_ok(o);
}

/* pad P's voice pool, if it is one (in RAM, whole) */
static uint32_t pool_of(const uint8_t *P)
{
    uint32_t p = *(const uint32_t *)(P + PAD_POOL);
    return !(p & 3u) && (p - 0x24000000u <= 0x80000u - 32u * VOICE_N || p - 0x30000000u <= 0x48000u - 32u * VOICE_N ||
                         p - 0xc0000000u <= 0x4000000u - 32u * VOICE_N) ? p : 0;
}

/* voice v of pad P (its pool: pool), if it is one of P's voices and still P's */
static const uint8_t *own(const uint8_t *P, uint32_t pool, uint32_t v)
{
    uint32_t d = v - pool;
    return pool && d < 32u * VOICE_N && !(d % VOICE_N) &&
                   *(const volatile uint32_t *)(v + 4) == *(const uint32_t *)(P + PAD_ID) ? (const uint8_t *)v : 0;
}

/* the voice of pad P's last note: its newest while linked (*last: its index + 1); once the note is over stock unlinks
   it (+ 0x2c = 0) but leaves it P's, its VEL / KEY / LFO as they were: the one remembered, else the first of P's */
static const uint8_t *last_voice(const uint8_t *P, uint32_t pool, uint8_t *last)
{
    const uint8_t *v = own(P, pool, *(const volatile uint32_t *)(P + PAD_NEWEST));
    if (v) {
        *last = (uint8_t)(((uint32_t)v - pool) / VOICE_N + 1u);
        return v;
    }
    if (!pool)
        return 0;
    if (*last && *last <= 32u && (v = own(P, pool, pool + (*last - 1u) * VOICE_N)) != 0)
        return v;
    v = (const uint8_t *)pool;
    for (unsigned i = 1; i <= 32u; i++, v += VOICE_N)        /* (each one of the pool's: only whose it is to ask) */
        if (*(const volatile uint32_t *)(v + 4) == *(const uint32_t *)(P + PAD_ID)) {
            *last = (uint8_t)i;
            return v;
        }
    return 0;
}

struct lentry {                     /* envmod.c's struct entry */
    float amount;
    uint16_t target, source;
    uint8_t slot, r_[3];
};

/* engine pad q's (col * 4 + row; P: its Sample part, from engine_pad0) sum object of target g into o, as the engine sums
   it now (see the top). ls: lfo.c's state or 0. 0: none, or torn */
static int pad_obj(struct msum *o, const uint8_t *P, unsigned q, const struct gtgt *g, unsigned cls, uint8_t *layer,
                   uint8_t *last, const struct lfo_state *ls)
{
    if (cls) {
        const uint8_t *B = P - B_OFF;
        unsigned s0 = *(const volatile uint8_t *)(B + B_STAGE);          /* a byte: the three after it are never written */
        unsigned s1 = *(const volatile uint8_t *)(B + B_STAGE + B_LAYER);
        unsigned r0 = s0 && s0 != 4u, r1 = s1 && s1 != 4u;
        if (r0 != r1)
            *layer = (uint8_t)r1;
        else if (!r0 && (s0 == 4u) != (s1 == 4u))
            *layer = s1 == 4u;
        return take(o, B + g->vb + (*layer ? B_LAYER : 0u));
    }
    uint32_t pool = pool_of(P);
    const uint8_t *v = last_voice(P, pool, last);
    if (v && v[VOICE_ON])
        return take(o, v + g->va) && own(P, pool, (uint32_t)v) && v[VOICE_ON];
    if (!copied(o, P + g->va + 4u))
        return 0;
    /* the voice sources a note puts on the copy: stock's (VEL, LFO, KEY), then envmod.c's (ENV, LFO 2 / 3) */
    const struct lentry *e = (const struct lentry *)(P + PAD_LIST);
    uint32_t n = *(const uint32_t *)(P + PAD_COUNT);
    unsigned p = (q & 3u) * 4u + (q >> 2), hit = 0;
    n = n < 8u ? n : 8u;
    for (unsigned pass = 0; pass < 2u; pass++)
        for (unsigned i = 0; i < n; i++) {
            unsigned t = e[i].target, s = e[i].source;
            const uint8_t *src = 0;
            if (t != g->id && (t != 2u || g->id != 4u))
                continue;
            if (!pass)
                src = !v ? 0 : s == 0xdu ? v + 0x84 : s == 4u ? v + 0x520 : s == 0xeu ? v + 0x8c : 0;
            else if (s == 1u)
                src = v ? v + 0x4c : 0;
            else if ((s == 5u || s == 6u) && ls)
                src = (const uint8_t *)&ls->l[p][s - 5u];
            if (!src)
                continue;
            hit = 1;
            if (e[i].slot <= 2u) {
                o->e[e[i].slot + 1u].src = src;
                o->e[e[i].slot + 1u].amount = t == 10u ? e[i].amount * 14.0f : e[i].amount;
            }
        }
    if (hit) {                      /* FUN_0806fcd4's order: every entry with a source, from 0 */
        unsigned k = 0;
        for (unsigned j = 0; j < 4u; j++)
            if (o->e[j].src)
                o->idx[k++] = (uint8_t)j;
        o->n = k;
    }
    return sum_ok(o);               /* the order as it is now, not the one copied */
}

/* an FX cell's knob id -> its sum object: the Delay's after the pads (offsets from pad 0's Clip / Slicer part; P0: its
   Sample part, from engine_pad0), the Reverb's in its instance */
static int fx_obj(struct msum *o, const uint8_t *P0, unsigned id)
{
    const uint8_t *c = P0 - B_OFF;
    uint32_t a = id == 0x32u ? 0x14824u : id == 0x38u ? 0x14860u : id == 0x0eu ? 0x1489cu : 0u;
    if (a)
        return take(o, c + a);
    uint32_t rv = *(const uint32_t *)(c + 0x13908u);
    if (!ptr_ok(rv, 0xc0000000u, 0x4000000u - 0x200u) || *(const uint32_t *)rv != RV_VT)
        return 0;
    a = id == 0x37u ? 0xb0u : id == 0x3au ? 0xecu : id == 0x3bu ? 0x128u : 0u;
    return a && take(o, (const uint8_t *)rv + a);
}

/* sum s of grey target g in the knob's units (P: the pad's Sample part, cls: a Clip / Slicer pad; asked for Pitch and
   Level only) */
static int grey_units(const struct gtgt *g, float s, const uint8_t *P, unsigned cls)
{
    float h;
    if (g->mode == G_INDEX) {
        h = s;                      /* fw_qsum's whole steps */
    } else if (g->mode == G_LEVEL) {
        if (s <= 0.0f)
            return LEVEL_OFF;
        h = (s - 1.0f) * 64000.0f;
        const uint8_t *sat = cls ? P - B_OFF + P_SAT_B : P + P_SAT_A;
        if (*(const volatile uint8_t *)sat)
            h += *(const volatile float *)(sat + 0x10) * 1000.0f;
    } else if (g->mode == G_PITCH) {
        h = s * 12000.0f;
        __asm__("" : "+t"(h));      /* two roundings, as test_knobvis.py's model */
        h += (float)*(const volatile int32_t *)(cls ? P - B_OFF + P_PITCH_B : P + P_PITCH_A);
    } else {
        h = s * 1000.0f;
    }
    h = h < (float)g->lo ? (float)g->lo : h > (float)g->hi ? (float)g->hi : h;
    return (int)(h < 0.0f ? h - 0.5f : h + 0.5f);
}

/* the ints of a Sample-type pad (its Sample part) a LIVE REC take of Start / Length / Loop Start / Loop End (the ids
   0x8f..0x92) plays by writing (liverec_eng.c kfield_of) */
static const uint16_t pos_int[4] = {0xf8, 0x104, 0xfc, 0x100};

/* the sum o of knob id, its order cut to entry 0 (the setting), the MIDI slots and slot sn (3: none): the hands, not the
   LFOs, envelopes and the like, which a number does not show */
static __attribute__((noinline)) void hands_only(struct msum *o, const uint8_t *store, unsigned id, unsigned sn)
{
    const struct slot *sl = *(const struct slot *const *)(store + 0x10);
    unsigned keep = 1u, k = 0;
    for (unsigned i = 0, n = sl ? *(const uint16_t *)(store + 0x14) : 0u; i < n; i++)
        if (sl[i].dest == id && sl[i].n < 3u && (is_midi(sl[i].src) || sl[i].n == sn))
            keep |= 2u << sl[i].n;
    for (unsigned i = 0; i < o->n && i < 4u; i++)
        if (keep >> (o->idx[i] & 31u) & 1u)
            o->idx[k++] = o->idx[i];
    o->n = k;
}

/* a number (a row, a corner knob, the Mixer's Level) while a LIVE REC take plays on it (heard_of; value: its lane's):
   the engine's own. While a take plays liverec_eng.c has the setting and the CC slots out of the sum (a take of Start,
   Length, Loop Start or Loop End: it writes the pad's int; of Level with Saturation on: it writes that object's gain, a 2.6
   take plays on top of the knob's there), so the setting is not looked at (what is read here and not in the signature, the
   ints and the gain: ints_moved, gains_sig): the pad's own copy of the
   sum (a Clip / Slicer pad: its first layer's; liverec_eng.c moves the voices' and the layers' in step), its entries but
   the slots that are no hand (LFO, ENV, ...: not shown in a number), summed and clamped by stock's code. 0: the engine
   does not hold the take there (or no engine): as a MIDI slot, on top of the setting */
static __attribute__((noinline)) int take_heard(const uint8_t *store, unsigned pad, const struct tgt *t,
                                                const float *value, int *out)
{
    const uint8_t *P = engine_pad0();
    const struct lr_lane *l = (const struct lr_lane *)(const void *)(value - 1);   /* (its value is at + 4) */
    unsigned pos = t->id - 0x8fu, sn = l->slot;
    const struct gtgt *g = &gtgts[t->mode == SUM_LEVEL ? 0u : G_PAN];
    if (!P || pad >= 16u || sn > 2u || (pos > 3u && g->id != t->id))
        return 0;
    P += pad * PAD_OBJ_N;
    const uint8_t *a = P + (pos < 4u ? 0x1b8u + pos * 0x34u : g->va) + 4u;
    unsigned cls = pos > 3u && *(const volatile uint32_t *)(a + 8u + 8u * sn) != (uint32_t)l;
    if (cls)
        a = P - B_OFF + g->vb;                  /* not the Sample part's: the Clip / Slicer part's */
    struct msum o;
    if ((!copied(&o, a) && !copied(&o, a)) || o.e[sn + 1u].src != (const uint8_t *)l)
        return 0;                               /* (torn by the audio task: once more) */
    hands_only(&o, store, t->id, sn);
    if (!sum_ok(&o))
        return 0;
    float s = fw_sum(&o);
    if (!(s > -1e30f && s < 1e30f))
        return 0;
    if (pos > 3u) {
        *out = grey_units(g, s, P, cls);
        return 1;
    }
    int fr = *out, p = *(const volatile int32_t *)(P + pos_int[pos]) + (int)((float)fr * s);
    if (fr <= 0)
        return 0;
    fr += t->hi;
    *out = p < 0 ? 0 : p > fr ? fr : p;
    return 1;
}

/* a Slicer's Slice (its row on Pos, the Waveform screen's corner) with a hand on it: the slice the engine plays, 1 .. the
   pad's slices, as FUN_080649e0 picks it for a note: one object of the pad's Clip / Slicer part (its + 0xa90: the setting
   as (v - 1) / (slices - 1), the slots; clamped by the engine), summed to the nearest slice by stock's code
   (FUN_0806fbd8, the step 1 / (slices - 1)). value: a LIVE REC take's lane (the setting is out of the sum), 0: none, the
   MIDI slots on the setting v itself (the engine's copy of it is a block older than a turn just made). The slices: the
   pad's store's count. Slice Seq, which starts from this slice, is another knob's. 0: as take_heard */
#define B_SLICE_OBJ 0xa90u          /* (liverec_eng.c, envmod.c) */
static __attribute__((noinline)) int slice_heard(const uint8_t *store, unsigned pad, const float *value, int v, int *out)
{
    const uint8_t *P = engine_pad0();
    const struct lr_lane *l = value ? (const struct lr_lane *)(const void *)(value - 1) : 0;
    unsigned sn = l ? l->slot : 3u;
    uint32_t n = *(const uint32_t *)(store + ST_SLICES);
    if (!P || pad >= 16u || (l && sn > 2u))
        return 0;
    const uint8_t *a = P + pad * PAD_OBJ_N - B_OFF + B_SLICE_OBJ;
    struct msum o;
    if ((!copied(&o, a) && !copied(&o, a)) || (l && o.e[sn + 1u].src != (const uint8_t *)l))
        return 0;
    hands_only(&o, store, 0x4e, sn);
    if (n - 2u >= 0x7ffffffeu) {                /* one slice, or none (or no count at all): the first */
        *out = 1;
        return 1;
    }
    float d = (float)(n - 1u), own[2] = {0.0f, (float)(v - 1) / d};
    if (!l)
        o.e[0].src = (const uint8_t *)own;
    if (!sum_ok(&o))
        return 0;
    float s = fw_qsum(&o, 1.0f / d);
    if (!(s > -1e30f && s < 1e30f))
        return 0;
    int i = (int)((double)(d * s) + 0.5);       /* (its two roundings) */
    *out = i < 0 ? 1 : i < (int)n ? i + 1 : (int)n;
    return 1;
}

/* the needle's two ends for value u: FUN_080a9900's own maths (@0x080a9a6c..0x080a9b1a), + 0x98 set for its frac */
static void needle(uint8_t *k, int u, int32_t *p)
{
    int32_t keep = *(int32_t *)(k + BK_VALUE);
    *(int32_t *)(k + BK_VALUE) = u;
    float f = fw_bk_frac(k);
    *(int32_t *)(k + BK_VALUE) = keep;
    int32_t w = *(const int32_t *)(k + 0xc), hh = *(const int32_t *)(k + 0x10);
    int32_t cx = *(const int32_t *)(k + 4) + w / 2, cy = *(const int32_t *)(k + 8) + hh / 2;
    float r = 16.0f;
    if (!k[BK_SMALL]) {
        cy += 4;
        r = 14.0f;
    }
    float a = (1.0f - f) * 0x1.2d97c8p+2f;   /* 0x4096cbe4 */
    __asm__("" : "+t"(a));                    /* its vmul, then its vsub: not fused */
    a -= 0x1.921fb6p-1f;                      /* 0x3f490fdb */
    float co = fw_cos(a), si = fw_sin(a), r2 = r - 10.0f;
    p[0] = (int32_t)(r * co) + cx;
    p[1] = (int32_t)(r * si) + cy;
    p[2] = (int32_t)(r2 * co) + cx;
    p[3] = (int32_t)(r2 * si) + cy;
}

static struct gcache *gcache_of(const struct ccv *c, uint8_t **mb)
{
    uint8_t *m = master_block_b2();
    *mb = m;
    if (!m)
        return 0;
    struct gcache *g = (struct gcache *)(m + LFO_GREY_OFFSET);
    return g->key == (c->sig ^ GC_MAGIC ^ c->live) ? g : 0;
}

static const struct lfo_state *lfo_of(const uint8_t *m)
{
    const struct lfo_state *s = (const struct lfo_state *)(m + LFO_OFFSET);
    return s->magic == LFO_MAGIC ? s : 0;
}

/* what a VEL / KEY-only knob's value hangs on (Sample-type pad P): its newest voice, that voice's note and VEL / KEY,
   the setting the engine holds, the knob's own */
static uint32_t stat_key(const uint8_t *P, const struct gtgt *g, int v)
{
    uint32_t nv = *(const volatile uint32_t *)(P + PAD_NEWEST), k = (nv * 0x9e3779b1u ^ (uint32_t)v) | 1u;
    const uint8_t *vv = own(P, pool_of(P), nv), *s = *(const uint8_t *const *)(P + g->va + 4u);
    if (vv)
        k = (k ^ vv[VOICE_ON] ^ *(const uint32_t *)(vv + 0x88) * 31u ^ *(const uint32_t *)(vv + 0x90)) * 0x01000193u;
    return (k ^ *(const uint32_t *)(ram_ok((uint32_t)s) ? s + 4 : P + P_PITCH_A)) * 0x01000193u | 1u;   /* (Pitch: no entry) */
}

/* a page of rows or corner knobs (big0 0: no big knob) with a LIVE REC slot at Amount 0 on Start, Length, Loop Start or
   Loop End: its take plays the pad's int all the same, its lane gives 0 and the signature does not see it. 1 when one of
   the four ints moved since the last look (kept in mcls / mlayer, the Mixer's) */
static __attribute__((noinline)) int ints_moved(struct ccv *c)
{
    const uint8_t *P = engine_pad0();
    uint32_t h = 1u;
    if (!P || c->pad >= 16u)
        return 0;
    for (unsigned i = 0; i < 4u; i++)
        h = (h ^ *(const volatile uint32_t *)(P + c->pad * PAD_OBJ_N + pos_int[i])) * 0x01000193u;
    unsigned same = (h & 0xffffu) == c->mcls && h >> 16 == c->mlayer;
    c->mcls = (uint16_t)h;
    c->mlayer = (uint16_t)(h >> 16);
    return !same;
}

/* knob k's grey needle at g, its white one at w: marked for a redraw only when a grey pixel moves */
static inline __attribute__((always_inline)) void grey_put(uint8_t *k, struct gk *q, int g, int w)
{
    if (g == q->g && w == q->w)
        return;
    q->g = g;
    q->w = w;
    int32_t p[4], pw[4];
    needle(k, g, p);
    unsigned show = 0;
    if (g != w) {
        needle(k, w, pw);
        show = p[0] != pw[0] || p[1] != pw[1] || p[2] != pw[2] || p[3] != pw[3];
    }
    if (show != q->show ||
        (show && (p[0] != q->p[0] || p[1] != q->p[1] || p[2] != q->p[2] || p[3] != q->p[3]))) {
        q->show = (uint8_t)show;
        for (unsigned j = 0; j < 4u; j++)
            q->p[j] = (int16_t)p[j];
        k[BK_PARTIAL] = 1;      /* as stock's setter marks a turned knob */
    }
}

/* the same on FX 3's or FX 4's page: no sum of stock's to look for, the effect's own four numbers (fx34.c) */
static __attribute__((noinline)) int fx34_grey(const struct ccv *c, uint8_t *view, struct gcache *gc)
{
    int32_t h[4];
    h[0] = h[1] = h[2] = h[3] = 0;
    for (unsigned m = c->grey; m; m &= m - 1u) {
        unsigned i = (unsigned)__builtin_ctz(m);
        h[(gc->k[i].id - FX34_KNOB0) & 3u] = *(const int32_t *)(view + c->big0 + i * PV_BIG_N + BK_VALUE);
    }
    fx34_heard(c->store, c->id != FX3_CELL, h);
    for (unsigned m = c->grey; m; m &= m - 1u) {
        unsigned i = (unsigned)__builtin_ctz(m), id = gc->k[i].id;
        uint8_t *k = view + c->big0 + i * PV_BIG_N;
        int v = *(const int32_t *)(k + BK_VALUE), w = v;
        if (c->wdrv >> i & 1u)
            ccv_heard(c->store, NO_PAD << 16 | id, v, &w);
        grey_put(k, &gc->k[i], h[(id - FX34_KNOB0) & 3u], w);
    }
    return 0;
}

/* once a frame: every grey knob's value; its knob marked for a redraw only when a grey pixel moves. 1: the page's rows
   are to be drawn again (ints_moved) */
static __attribute__((noinline)) int grey_frame(struct ccv *c, uint8_t *view)
{
    unsigned m = c->grey;
    if (!m)
        return 0;
    if (!c->big0)
        return ints_moved(c);
    uint8_t *mb;
    struct gcache *gc = gcache_of(c, &mb);
    const uint8_t *P = engine_pad0();
    if (!gc || !P)
        return 0;
    const struct lfo_state *ls = lfo_of(mb);
    unsigned pad = c->pad;
    if (pad < 16u)
        P += pad * PAD_OBJ_N;
    else if (pad != NO_PAD)
        return 0;
    else if (c->id >= FX3_CELL)
        return fx34_grey(c, view, gc);
    for (; m; m &= m - 1u) {
        unsigned i = (unsigned)__builtin_ctz(m), id = gc->k[i].id;   /* (a knob rebound: another signature) */
        uint8_t *k = view + c->big0 + i * PV_BIG_N;
        struct gk *q = &gc->k[i];
        const struct gtgt *gt = &gtgts[q->gi];
        uint32_t sk = 0;
        if (q->stat && (sk = stat_key(P, gt, *(const int32_t *)(k + BK_VALUE))) == q->skey)
            continue;               /* VEL / KEY only: looked at again when what it hangs on moved (a MIDI value
                                       moved: another signature, a rebuild) */
        struct msum o;
        if (pad == NO_PAD ? !fx_obj(&o, P, id) : !pad_obj(&o, P, pad, gt, c->cls, &c->layer, &c->lastv, ls))
            continue;               /* torn: last frame's needle */
        float s = gt->mode == G_INDEX ? fw_qsum(&o, 1.0f) : fw_sum(&o);
        if (!(s > -1e30f && s < 1e30f))
            continue;
        q->skey = sk;
        int v = *(const int32_t *)(k + BK_VALUE), w = v, g = grey_units(gt, s, P, c->cls);
        if (c->wdrv >> i & 1u)
            heard(c, tgt_of(id, pad), v, &w);
        grey_put(k, q, g, w);
    }
    return 0;
}

/* the grey needle of knob k under the white one (its draw, before stock's) */
static void grey_draw(const struct ccv *c, const uint8_t *k, const uint8_t *dc)
{
    uint32_t off = (uint32_t)(k - c->view) - c->big0;
    unsigned i = off / PV_BIG_N;
    uint8_t *mb;
    struct gcache *gc;
    if (off % PV_BIG_N || i >= 8u || !((c->grey | c->mgrey) >> i & 1u) || !(gc = gcache_of(c, &mb)) || !gc->k[i].show)
        return;
    int32_t p[4] = {gc->k[i].p[0], gc->k[i].p[1], gc->k[i].p[2], gc->k[i].p[3]};
    px_line_b2(&p[0], &p[2], PAL_GREY, *(void *const *)(dc + 4));
}

/* ---- the Main / LFO / LFO+ pages' knobs (stock's vtable 0x080f0144) ----
   its + 0x98 (what the needle and the number show) and its value label (+ 0xa0, 0x58 bytes: text, colour, dirty
   flags) are all its value setter changes; both are put back after the draw */
#define BK_SAVE 0x58
static void bk_any(uint8_t *k, const uint8_t *dc, const void *clip, int whole)
{
    const struct ccv *c = owner(k);
    if (c && (c->grey | c->mgrey) && whole && dc[1])
        grey_draw(c, k, dc);        /* under the white needle */
    const struct tgt *t = c ? tgt_of(*(const uint16_t *)(k + BK_ID), c->pad) : 0;
    int v = *(const int32_t *)(k + BK_VALUE), h = 0;
    if (!t || !heard(c, t, v, &h) || h == v) {
        if (whole)
            fw_bk_draw(k, dc);
        else
            fw_kids_clip(k, dc, clip);
        return;
    }
    uint32_t lab[BK_SAVE / 4];
    save(lab, k + BK_LABEL, BK_SAVE);
    *(int32_t *)(k + BK_VALUE) = h;
    fw_bk_text(k, 0);
    p2_fit(k);
    k[BK_LABEL + LABEL_COLOUR] = PAL_CYAN;
    if (whole)
        fw_bk_draw(k, dc);
    else
        fw_kids_clip(k, dc, clip);
    *(int32_t *)(k + BK_VALUE) = v;
    put(k + BK_LABEL, lab, BK_SAVE);
    if (!whole || !dc[1])
        return;
    /* the setting's dot: on the needle's line (FUN_080a9900's own maths), 3 px past its outer end */
    int w = *(const int32_t *)(k + 0xc), hh = *(const int32_t *)(k + 0x10);
    int cx = *(const int32_t *)(k + 4) + w / 2, cy = *(const int32_t *)(k + 8) + hh / 2;
    float r = k[BK_SMALL] ? 16.0f : 14.0f;
    if (!k[BK_SMALL])
        cy += 4;
    float a = (1.0f - fw_bk_frac(k)) * 4.712389f - 0.785398f;
    int x = cx + (int)((r + 3.0f) * fw_cos(a)), y = cy + (int)((r + 3.0f) * fw_sin(a));
    void *layer = *(void *const *)(dc + 4);
    for (int i = 0; i < 4; i++)
        fw_pixel(layer, (unsigned)(x - 1 + (i & 1)), (unsigned)(y - 1 + (i >> 1)), PAL_ORANGE);
}

static void bk_draw(uint8_t *k, const uint8_t *dc)
{
    bk_any(k, dc, 0, 1);
}

static void bk_clip(uint8_t *k, const uint8_t *dc, const void *clip)
{
    bk_any(k, dc, clip, 0);
}

/* ---- the list pages' rows (stock's vtable 0x080f0c88) ----
   its value setter FUN_080b0790 changes + 0x34 .. + 0x3f, the turn state + 0x270 .. + 0x297 and the three labels'
   texts (+ 0x44 .. + 0x14b): all put back after the draw */
#define RK_A 0x34
#define RK_A_N 0x0c
#define RK_B 0x270
#define RK_B_N 0x28
#define RK_C 0x44
#define RK_C_N 0x108
#define RK_INDEX 0x38                /* a list's: the name it shows */
#define RK_KIND  0x31                /* 4: On / Off, stock's own two names; else the list's own */
#define RK_NAMES 0x158
#define ONOFF_NAMES (*(const char *const *const *)0x080b0980u)
static void rk_any(uint8_t *k, const uint8_t *dc, const void *clip, int whole)
{
    const struct ccv *c = owner(k);
    const struct tgt *t = c ? tgt_of((unsigned)*(const int32_t *)(k + RK_ID), c->pad) : 0;
    /* (SUM_POS: the sample's frames; the Waveform screen ranges its Loop Start knob to the loop, not to them) */
    int v = !t ? 0 : t->id == P_DIR ? *(const int32_t *)(k + RK_INDEX)                                  /* (no setting: a slice's) */
            : t->mode == SUM_ROW ? spd_setting(c->store, t->id) : fw_setting(c->store, t->id);          /* (in no list while at rest) */
    int h = t && t->mode == SUM_POS ? *(const int32_t *)(c->store + ST_FRAMES) : 0;
    /* (2.7: the Waveform screen's Slice knob holds the slice picked there, not the setting: while a take plays on Slice, or
       a controller moves it off its setting, it shows what plays, in cyan, as any, where that is not the setting; a
       controller at rest leaves it stock's) */
    int on = t ? heard(c, t, v, &h) : 0;
    if (!on || (h == v && (on < 2 || t->mode != SUM_SLICE || *(const uint32_t *)c->view != VT_WAVE))) {
        if (whole)
            fw_rk_draw(k, dc);
        else
            fw_kids_clip(k, dc, clip);
        return;
    }
    uint32_t a[RK_A_N / 4], b[RK_B_N / 4], l[RK_C_N / 4];
    save(a, k + RK_A, RK_A_N);
    save(b, k + RK_B, RK_B_N);
    save(l, k + RK_C, RK_C_N);
    fw_rk_value(k, h);
    if (t->mode == SUM_STEPLEN || t->mode == SUM_REV) {   /* a list: the setter leaves its value texts empty; the list's name
                                                             for h */
        const char *const *names = t->mode == SUM_STEPLEN ? STEP_LEN_NAMES
                                   : k[RK_KIND] == 4u ? ONOFF_NAMES : *(const char *const *const *)(k + RK_NAMES);
        char line[32];
        fw_lab_text(k + 0x9c, names[h]);
        fw_snprintf(line, sizeof line, "%s %s", (const char *)(k + RK_C + LABEL_TEXT), names[h]);
        fw_lab_text(k + 0xf4, line);
    }
    if (h != v) {
        k[0x9c + LABEL_COLOUR] = PAL_CYAN;
        k[0xf4 + LABEL_COLOUR] = PAL_CYAN;
    }
    if (whole)
        fw_rk_draw(k, dc);
    else
        fw_kids_clip(k, dc, clip);
    put(k + RK_A, a, RK_A_N);
    put(k + RK_B, b, RK_B_N);
    put(k + RK_C, l, RK_C_N);
}

static void rk_draw(uint8_t *k, const uint8_t *dc)
{
    rk_any(k, dc, 0, 1);
}

static void rk_clip(uint8_t *k, const uint8_t *dc, const void *clip)
{
    rk_any(k, dc, clip, 0);
}

/* stock's (their fourteen entries and the two words after them), with the two draws ours */
static const vfn big_vt[16] = {
    (vfn)0x080a89cd, (vfn)bk_draw, (vfn)bk_clip, (vfn)0x080aebab, (vfn)0x080a370d, (vfn)0x080a3315,
    (vfn)0x080a370f, (vfn)0x080a3711, (vfn)0x080a97f5, (vfn)0x080a3317, (vfn)0x080aeb5f, (vfn)0x080a331b,
    (vfn)0x080a9711, (vfn)0x080a3321, (vfn)0x00f80100, (vfn)0xff0f000f};
static const vfn row_vt[16] = {
    (vfn)0x080b112d, (vfn)rk_draw, (vfn)rk_clip, (vfn)0x080aebab, (vfn)0x080a370d, (vfn)0x080afeb1,
    (vfn)0x080a370f, (vfn)0x080a3711, (vfn)0x080afeb3, (vfn)0x080a3317, (vfn)0x080aeb5f, (vfn)0x080a331b,
    (vfn)0x080aec05, (vfn)0x080a3321, (vfn)0x080cf600, (vfn)0x080ceaf4};

/* 2.7: a slot a CC moves the knob for does not drive it: the views take the setting from the set path (the sequence
   screen's knobs from ccabs.c), stock draws it */
static int driven(const uint8_t *store, const struct slot *sl, unsigned n, unsigned id, unsigned pad)
{
    const struct tgt *t = tgt_of(id, pad);
    if (!t)
        return 0;
    if (t->mode == SUM_REV)
        id = P_REVERSE;                       /* (Direction's and a Clip's are there) */
    for (unsigned i = 0; i < n; i++)
        if (sl[i].dest == id && (sl[i].src >= LR_SRC ? sl[i].src >= 0x8000u || (sl[i].src < STEPMOD_SRC &&
                                                                               lr_hand_screen(id))
                                                   : sl[i].src == 0x19u || sl[i].src == 0x1au || sl[i].src == 0x1cu ||
                                                         sl[i].src == 0x1du) &&
            !cc_moved(store, id, sl[i].src))
            return 1;                         /* a MIDI source or LREC (a hand, where it is one) */
    return 0;
}

static void mark_label(uint8_t *l)
{
    l[l[0x52] ? 0x56 : 0x55] = 1; /* as stock's text setter FUN_080c3b98 marks a changed label */
}

/* ---- the Mixer (view vtable 0x080f0f10): its 16 pad cells (stock's shared cell, vtable 0x080effc4, at view + 0x3ac +
   row * 0x680 + col * 0x1a0), each a pad's Level (the text, "+0.0") and Pan (the bar's marker), set by FUN_080b5b0c
   through the cell's text setter FUN_080a4e4c (its labels + 0xc8 / + 0x120, + 0x17c) and pan setter FUN_080a4ec4
   (+ 0x180 / + 0x184, + 0x17d): all of + 0xc8 .. + 0x187 is put back after the draw ---- */
#define MX_CELL0    0x3ac
#define VT_CELL     0x080effc4u
#define CELL_SAVE   0xc8
#define CELL_SAVE_N 0xc0
typedef void (*text_fn)(uint8_t *cell, const char *text);
#define fw_cell_draw ((draw_fn)FN(0x080a43b8))
#define fw_cell_text ((text_fn)FN(0x080a4e4c))
#define fw_cell_pan  ((kv_fn)FN(0x080a4ec4))
#define MX_FMT_NEG   (*(const char *const *)0x080b5c64u)   /* FUN_080b5b0c's own formats: "-%d.%01d" */
#define MX_FMT_POS   (*(const char *const *)0x080b5c68u)   /* "+%d.%01d" */

/* the marker's x in a bar w wide for a pan of v (-1000..1000): FUN_080a4ec4's own arithmetic */
static int pan_px(int w, int v)
{
    int x = w * v / 2000 + w / 2;
    x = x < 0 ? 0 : x;
    return x >= w ? w - 1 : x;
}

/* the grey Pan marker of pad p's cell: the two lines of the cell's own (FUN_080a43b8 @0x080a4642..0x080a467e) */
static void mx_grey(const struct ccv *c, const uint8_t *cell, unsigned p, const uint8_t *dc)
{
    uint8_t *mb;
    struct gcache *gc = gcache_of(c, &mb);
    if (!gc || !gc->m[p].show)
        return;
    int32_t x = *(const int32_t *)(cell + 4) + gc->m[p].g, y = *(const int32_t *)(cell + 8);
    int32_t a[2] = {x, y}, b[2] = {x, y + 10};
    void *layer = *(void *const *)(dc + 4);
    px_line_b2(a, b, PAL_GREY, layer);
    a[0] = b[0] = x + 1;
    px_line_b2(a, b, PAL_GREY, layer);
}

static void mx_any(uint8_t *cell, const uint8_t *dc, const void *clip, int whole)
{
    const struct ccv *c = state();
    uint8_t *view = c && c->live == LIVE_MIXER && GUI ? *(uint8_t *const *)(GUI + GUI_VIEW) : 0;
    uint32_t at = view && view == c->view ? (uint32_t)(cell - view - MX_CELL0) : 0xffffffffu;
    unsigned row = at / 0x680u, col = at % 0x680u / 0x1a0u;
    int lv = 0, pv = 0, lh = 0, ph = 0, lon = 0, pon = 0;
    if (row < 4u && at % 0x1a0u == 0 && (c->mgrey >> (col * 4u + row) & 1u) && dc[1] && !dc[0] && cell[0x188] &&
        !cell[0x18d])
        mx_grey(c, cell, col * 4u + row, dc);   /* under the pad's own marker */
    if (row < 4u && at % 0x1a0u == 0) {
        const uint8_t *st = (const uint8_t *)(APP_PADS + row * 0xf0u + col * 0x30u);
        unsigned pad = col * 4u + row;
        lv = fw_setting(st, 0x04);
        pv = fw_setting(st, 0x62);
        /* (stock's whole draw, FUN_080a43b8: the marker in the partial pass only, the text in the full one, + 0x18d set:
           in the partial one: the other is not asked for) */
        lon = (!whole || !dc[0] == !!cell[0x18d]) && heard_of(st, pad, T_LEVEL, lv, &lh) && lh != lv;
        pon = (!whole || !dc[0]) && heard_of(st, pad, T_PAN, pv, &ph) && ph != pv;
    }
    if (!lon && !pon) {
        if (whole)
            fw_cell_draw(cell, dc);
        else
            fw_kids_clip(cell, dc, clip);
        return;
    }
    uint32_t keep[CELL_SAVE_N / 4];
    save(keep, cell + CELL_SAVE, CELL_SAVE_N);
    if (lon) {
        char t[16];
        int a = lh < 0 ? -lh : lh;
        fw_snprintf(t, sizeof t, lh < 0 ? MX_FMT_NEG : MX_FMT_POS, a / 1000, a % 1000 / 100);
        fw_cell_text(cell, t);
        cell[0xc8 + LABEL_COLOUR] = PAL_CYAN;
        cell[0x120 + LABEL_COLOUR] = PAL_CYAN;
    }
    if (pon)
        fw_cell_pan(cell, ph);
    if (whole)
        fw_cell_draw(cell, dc);
    else
        fw_kids_clip(cell, dc, clip);
    put(cell + CELL_SAVE, keep, CELL_SAVE_N);
}

static void mx_draw(uint8_t *cell, const uint8_t *dc)
{
    mx_any(cell, dc, 0, 1);
}

static void mx_clip(uint8_t *cell, const uint8_t *dc, const void *clip)
{
    mx_any(cell, dc, clip, 0);
}

static const vfn cell_vt[16] = {
    (vfn)0x080a4273, (vfn)mx_draw, (vfn)mx_clip, (vfn)0x080aebab, (vfn)0x080a370d, (vfn)0x080a3315,
    (vfn)0x080a370f, (vfn)0x080a3711, (vfn)0x080a4293, (vfn)0x080a3317, (vfn)0x080aeb5f, (vfn)0x080a331b,
    (vfn)0x080a4329, (vfn)0x080a3321, 0, 0};

/* the Mixer's grey Pan markers, once a frame: a cell marked for a redraw only when its grey marker moves */
static __attribute__((noinline)) void mixer_grey(struct ccv *c, uint8_t *view)
{
    unsigned m = c->mgrey;
    if (!m)
        return;
    uint8_t *mb;
    struct gcache *gc = gcache_of(c, &mb);
    if (!gc)
        return;
    const struct lfo_state *ls = lfo_of(mb);
    const struct gtgt *g = &gtgts[G_PAN];
    const struct tgt *t = T_PAN;
    const uint8_t *P0 = engine_pad0();
    if (!P0)
        return;
    for (; m; m &= m - 1u) {
        unsigned p = (unsigned)__builtin_ctz(m), b = c->mcls >> p & 1u;
        uint8_t *cell = view + MX_CELL0 + (p & 3u) * 0x680u + (p >> 2) * 0x1a0u, layer = c->mlayer >> p & 1u, last = 0;
        struct msum o;
        if (!pad_obj(&o, P0 + p * PAD_OBJ_N, p, g, b, &layer, &last, ls))
            continue;
        c->mlayer = (uint16_t)((c->mlayer & ~(1u << p)) | (unsigned)layer << p);
        float s = fw_sum(&o);
        if (!(s > -1e30f && s < 1e30f))
            continue;
        int w = *(const int32_t *)(cell + 0xc), gx = pan_px(w, grey_units(g, s, 0, 0));
        int wx = *(const int32_t *)(cell + 0x184);
        if (c->mwdrv >> p & 1u) {
            const uint8_t *st = (const uint8_t *)(APP_PADS + (p & 3u) * 0xf0u + (p >> 2) * 0x30u);
            int pv = fw_setting(st, 0x62), ph = pv;
            if (heard_of(st, p, t, pv, &ph) && ph != pv)
                wx = pan_px(w, ph);
        }
        struct gm *q = &gc->m[p];
        if (gx == q->g && wx == q->w)
            continue;
        unsigned show = gx != wx;
        if (show || q->show)
            cell[0x17d] = 1;        /* as the cell's pan setter marks it */
        q->g = (int16_t)gx;
        q->w = (int16_t)wx;
        q->show = (uint8_t)show;
    }
}

/* the Mixer after a rebuild: the pads with a grey Pan marker (a slot on Pan from a source the grey needle shows, LIVE
   REC too) and those a MIDI source moves too (a function of its own: mixer_frame's loop keeps its registers) */
static __attribute__((noinline)) void mixer_masks(uint32_t *grey, uint32_t *pdrv)
{
    uint32_t g = 0, d = 0;
    for (unsigned p = 0; p < 16u; p++) {
        const uint8_t *st = (const uint8_t *)(APP_PADS + (p & 3u) * 0xf0u + (p >> 2) * 0x30u);
        const struct slot *sl = *(const struct slot *const *)(st + 0x10);
        unsigned n = sl ? *(const uint16_t *)(st + 0x14) : 0u;
        for (unsigned i = 0; i < n; i++)
            if (sl[i].dest == 0x62 && sl[i].src) {
                if (is_midi(sl[i].src))
                    d |= 1u << p;
                else
                    g |= 1u << p;
            }
    }
    *grey = g;
    *pdrv = d;
}

/* the Mixer's widgets after a change (a function of its own: mixer_frame's loop keeps its registers) */
static __attribute__((noinline)) void mixer_rebuild(struct ccv *c, uint8_t *view, uint32_t sig, uint32_t drv)
{
    uint32_t grey = 0, pdrv = 0;
    if ((drv >> 31) | c->mgrey)
        mixer_masks(&grey, &pdrv);
    drv &= 0xffffu;
    uint8_t *mb = 0;
    struct gcache *old = c->mgrey ? gcache_of(c, &mb) : 0;
    if (old && c->live == LIVE_MIXER && c->view == view)
        for (unsigned p = 0; p < 16u; p++)
            if (old->m[p].show)      /* a grey marker drawn: its cell redrawn */
                view[MX_CELL0 + (p & 3u) * 0x680u + (p >> 2) * 0x1a0u + 0x17d] = 1;
    c->sig = sig;
    c->view = view;
    c->live = LIVE_MIXER;
    c->mgrey = c->mwdrv = c->mcls = c->mlayer = 0;
    drv |= grey;
    for (unsigned p = 0; p < 16u; p++) {
        uint8_t *cell = view + MX_CELL0 + (p & 3u) * 0x680u + (p >> 2) * 0x1a0u;
        uint32_t *vt = (uint32_t *)cell;
        if ((drv >> p & 1u) && (*vt == VT_CELL || *vt == (uint32_t)cell_vt)) {
            *vt = (uint32_t)cell_vt;
            cell[0x17c] = 1;      /* as the cell's own setters mark it */
            cell[0x17d] = 1;
        }
    }
    if (!grey || !(mb = master_block_b2()))
        return;
    for (unsigned p = 0; p < 16u; p++)
        if (*(const uint32_t *)(view + MX_CELL0 + (p & 3u) * 0x680u + (p >> 2) * 0x1a0u) != (uint32_t)cell_vt)
            grey &= ~(1u << p);       /* another widget there: left alone */
    struct gcache *gc = (struct gcache *)(mb + LFO_GREY_OFFSET);
    for (unsigned p = 0; p < 16u; p++) {
        gc->m[p].g = gc->m[p].w = -0x8000;
        gc->m[p].show = 0;
        if (grey >> p & 1u) {
            const uint8_t *st = (const uint8_t *)(APP_PADS + (p & 3u) * 0xf0u + (p >> 2) * 0x30u);
            c->mcls = (uint16_t)(c->mcls | ((unsigned)fw_setting(st, P_MODE) - 1u < 2u) << p);
        }
    }
    gc->key = sig ^ GC_MAGIC ^ LIVE_MIXER;
    c->mgrey = (uint16_t)grey;
    c->mwdrv = (uint16_t)pdrv;
    mixer_grey(c, view);
}

/* the pads whose Level a LIVE REC take plays: their Saturation objects' gain into sig (with Saturation on it is the knob or
   the take: a number read from it is drawn again when it moves, whoever moves it). No pool (LIVE REC never picked): a few
   loads */
static __attribute__((noinline)) uint32_t gains_sig(const struct ccv *c, uint32_t sig)
{
    const struct lr_pool *q = ((const struct lr_state *)((const uint8_t *)c - J3_CCVIS + J3_LREC))->pool;
    const uint8_t *P0;
    if (!q || q->magic != LR_POOL_MAGIC || !(P0 = engine_pad0()))
        return sig;
    for (const struct lr_lane *l = q->lane, *end = l + LR_LANES; l != end; l++) {
        unsigned n = (unsigned)l->owner - LR_OWN_PAD(0);     /* row * 4 + column */
        if (!(l->ui & LR_U_PLAYING) || l->target != 0x04u || n >= 16u)
            continue;
        const uint8_t *P = P0 + ((n & 3u) * 4u + (n >> 2)) * PAD_OBJ_N;
        sig = (sig ^ *(const volatile uint32_t *)(P + P_SAT_A + 0x10)) * 0x01000193u;
        sig = (sig ^ *(const volatile uint32_t *)(P - B_OFF + P_SAT_B + 0x10)) * 0x01000193u;
    }
    return sig;
}

/* one pad's slots on Level and Pan, for mixer_frame (a function of its own: its loop keeps its registers) */
static __attribute__((noinline)) uint32_t mixer_slots(struct srcs *x, const struct slot *sl, unsigned n, unsigned p, uint32_t sig, uint32_t *drv)
{
    for (unsigned i = 0; i < n; i++) {
        unsigned d = sl[i].dest;
        if (d != 0x04 && d != 0x62)
            continue;
        const float *s = source(x, sl[i].src, 0, p, d);
        if (s) {
            sig = (sig ^ ((uint32_t)sl[i].src << 16 | d) ^ (uint32_t)sl[i].amount ^ *(const uint32_t *)s) *
                  0x01000193u + p;
            *drv |= 1u << p;
        } else if (d == 0x62) {  /* another source on Pan: the grey marker (2.7) */
            sig = (sig ^ (uint32_t)sl[i].src << 16) * 0x01000193u + p;
            *drv |= 1u << 31;     /* (a grey marker to look for) */
        }
    }
    return sig;
}

/* the Mixer, once a frame: every pad's MIDI slots on Level / Pan into the signature, and its other slots on Pan (2.7:
   the grey marker); on a change their cells */
static void mixer_frame(struct ccv *c, uint8_t *view)
{
    uint32_t sig = (uint32_t)(uintptr_t)view * 0x9e3779b1u, drv = 0;
    struct srcs x;
    srcs_get(&x);
    for (unsigned p = 0; p < 16u; p++) {
        const uint8_t *st = (const uint8_t *)(APP_PADS + (p & 3u) * 0xf0u + (p >> 2) * 0x30u);   /* p = col * 4 + row */
        const struct slot *sl = *(const struct slot *const *)(st + 0x10);
        unsigned n = sl ? *(const uint16_t *)(st + 0x14) : 0u;
        if (!n)
            continue;
        _Static_assert(sizeof(struct slot) == 12u && __builtin_offsetof(struct slot, dest) == 6u, "the walk below");
        const uint16_t *at = &sl->dest;
        unsigned d, left = n;
        __asm__("1: ldrh  %0, [%1], #12\n\t"        /* most pads have none on Level or Pan: five instructions a slot, as all the */
                "bics  %0, %0, #0x66\n\t"           /* pads' slots go by here in every frame (0x04, 0x62: and a few more, that */
                "beq   2f\n\t"                      /* mixer_slots sorts out) */
                "subs  %2, %2, #1\n\t"
                "bne   1b\n"
                "2:"
                : "=&r"(d), "+&r"(at), "+&r"(left)
                : "m"(*(const struct slot (*)[])sl)
                : "cc");
        if (left)
            sig = mixer_slots(&x, sl, n, p, sig, &drv);
    }
    sig = gains_sig(c, sig) ^ cca_gen();                    /* 2.7: a slot ccabs.c starts / stops moving the knob for */
    if (c->live == LIVE_MIXER && c->sig == sig && c->view == view) {
        if (c->mgrey)
            mixer_grey(c, view);
        return;
    }
    mixer_rebuild(c, view, sig, drv);
}

#define WV_PAD      0x29c
#define WV_KNOB0    0x670
#define WV_KNOB_N   0x2e0
#define VT_FXVIEW   0x080f07bcu   /* an FX / sequence cell's knob page: its ref (u16 layer << 8 | row << 4) at + 0x488 */
#define FV_REF      0x488
#define FV_BIG0     0x490
#define FX_STORES   (0x24020088u + 0x2fc0u)   /* an FX cell's store, 0x18 bytes a row */
#define VT_SEQ      0x080f0f50u   /* a sequence's screen: its ref (u16 layer << 8 | row << 4 | col: the one it hands */
#define SQ_REF      0x12ac        /* stock's store getter FUN_08097ce8) at + 0x12ac, its four corner knobs (Step Len, */
#define SQ_KNOB0    0x728         /* Step Count, two without a setting) 0x2e0 apart */
#define VT_STEPS    0x080f0084u   /* its step screen: its ref at + 0x38, its rows 0x328 apart */
#define SS_REF      0x38
#define SS_ROW0     0xb68
#define SEQ_STORES  (0x24020088u + 0x1c00u)   /* + row * 0x370 + col * 0xb0 + layer * 0x2c (FUN_08097ce8) */

/* the MIDI slots and their sources' values folded into sig, the other slots' source and target (2.7: which knobs have
   a grey needle) (a function of its own: its loop keeps its registers) */
static __attribute__((noinline)) uint32_t slots_sig(const struct slot *sl, unsigned n, unsigned pad, uint32_t sig)
{
    struct srcs x;
    srcs_get(&x);
    for (unsigned i = 0; i < n; i++) {
        const float *s = source(&x, sl[i].src, 0, pad, 0);    /* a CC's 0..1 copy: the -1..1 one moves with it (id: not
                                                                 the Mixer's: any) */
        if (s)
            sig = (sig ^ ((uint32_t)sl[i].src << 16 | sl[i].dest) ^ (uint32_t)sl[i].amount ^ *(const uint32_t *)s) *
                  0x01000193u + i;
        else if (sl[i].src)
            sig = (sig ^ ((uint32_t)sl[i].src << 16 | sl[i].dest)) * 0x01000193u;
    }
    return n ? sig ^ cca_gen() : sig;     /* 2.7: a slot ccabs.c starts / stops moving the knob for: drawn again */
}

/* Main+'s grey needles, from page2.c's p2_frame, once a frame while that page is up (before ccv_frame): apart from
   grey_frame, whose loop every knob page pays for */
void ccv_pf(const uint8_t *view)
{
    struct ccv *c = state();
    uint8_t *mb;
    if (!c || c->live != LIVE_PADVIEW || c->view != view || !c->mgrey || !c->big0 || c->pad >= 16u)
        return;
    struct gcache *gc = gcache_of(c, &mb);
    for (unsigned m = gc ? c->mgrey : 0u; m; m &= m - 1u) {
        unsigned i = (unsigned)__builtin_ctz(m), id = gc->k[i].id;
        uint8_t *k = c->view + c->big0 + i * PV_BIG_N;
        int v = *(const int32_t *)(k + BK_VALUE), w = v, g;
        if (*(const uint16_t *)(k + BK_ID) != id || !pdfx_heard((c->pad & 3u) * 4u + (c->pad >> 2), id, &g))
            continue;                          /* (another page's knobs by now: ccv_frame is about to see it; or the
                                                  audio task has not taken the slot yet) */
        if (c->wdrv >> i & 1u)
            heard(c, tgt_of(id, c->pad), v, &w);
        grey_put(k, &gc->k[i], g, w);
    }
}

/* after a rebuild: the big knobs that get a grey needle (big knob pages only: the pad view's Main, LFO, LFO+ / Gran,
   an FX cell's knob page), the cache reset; a grey needle drawn before is redrawn away */
static __attribute__((noinline)) void grey_build(struct ccv *c, uint8_t *view, const uint8_t *store,
                                                 const struct slot *sl, unsigned n, unsigned nbig, unsigned big0,
                                                 uint32_t okey, const uint8_t *oview, unsigned oid)
{
    uint8_t *mb = master_block_b2();
    struct gcache *gc = mb ? (struct gcache *)(mb + LFO_GREY_OFFSET) : 0;
    unsigned pad = c->pad, cls = 0, grey = 0, wdrv = 0, pfg = 0;
    if (gc && gc->key == okey && oview == view)
        for (unsigned i = 0; i < 8u; i++)
            if (gc->k[i].show)
                view[c->big0 + i * PV_BIG_N + BK_PARTIAL] = 1;
    c->big0 = (uint16_t)big0;
    c->layer = 0;
    if (c->id != oid)
        c->lastv = 0;               /* another pad */
    if (*(const uint32_t *)view == VT_PADVIEW) {
        uint32_t page = *(const uint32_t *)(view + PV_PAGE);
        nbig = page == 0u || page == 2u || page == 3u ? nbig : 0u;   /* the knob pages (1, 4: lists) */
    }
    if (gc && nbig && sl && pad != SEQ_PAD) {
        if (pad < 16u)
            cls = (unsigned)fw_setting(store, P_MODE) - 1u < 2u;
        for (unsigned i = 0; i < nbig; i++) {
            uint8_t *k = view + big0 + i * PV_BIG_N;
            uint32_t *w = (uint32_t *)k;
            unsigned id = *(const uint16_t *)(k + BK_ID);
            gc->k[i].show = 0;
            int gi = gtgt_of(id, pad, cls), gr = gi < 0 ? 0 : greyed(sl, n, id);
            if (k[KNOB_HIDDEN] || (*w != VT_BIG && *w != (uint32_t)big_vt) || !gr)
                continue;
            gc->k[i].gi = (uint8_t)gi;
            gc->k[i].stat = gr == 2 && !cls && pad < 16u;     /* (ccv_pf does not ask) */
            gc->k[i].skey = 0;
            *w = (uint32_t)big_vt;
            if (gtgts[gi].mode == G_PF)
                pfg |= 1u << i;
            else
                grey |= 1u << i;
            wdrv |= (unsigned)driven(store, sl, n, id, pad) << i;
            gc->k[i].id = (uint16_t)id;
            gc->k[i].g = gc->k[i].w = (int32_t)0x80000000u;
        }
        gc->key = c->sig ^ GC_MAGIC ^ LIVE_PADVIEW;
    }
    c->cls = (uint8_t)cls;
    c->grey = (uint8_t)grey;
    c->mgrey = (uint16_t)pfg;
    c->wdrv = (uint8_t)wdrv;
}

/* ---- the FX grid's send bars (2.7): a grey marker at the position the send plays at ----
   The grid (GUI + 0x6bd40, stock's view, ctor FUN_080abf48; fxsend.c and fx34.c give it their vtables), a pad picked
   (+ 0x28e0, its ref + 0x28d4): its two send bars (+ 0x2254 FX 1, + 0x2300 FX 2; fx34.c's page 2: FX 3 / FX 4) are
   stock's (vtable 0x080f16d8; FUN_080c20d0 sets the value: the fill + 0x44 .. + 0x50, its height FUN_080c2040's (int)
   ((v - lo) / range x the bar's height); FUN_080c2134 draws frame and fill, palette 5 on 1, on the whole pass only). A bar
   whose send has an LFO / SEQ / LIVE REC slot gets this file's vtable (stock's, its draw ours) and, on the partial
   pass, a grey line across its inside where stock's fill would end at the position fxsend.c fxs_heard gives, rounded to
   the fader's step (stock's bar drawn at that value, FUN_080c2040 on it, its bytes put back), when that is not where
   its fill ends now. Marked for a redraw (+ 0x41, the bar's partial flag) only when that line moves. */
#define GRID        0x6bd40u
#define G_BAR1      0x2254u     /* FX 1's bar (page 2: FX 3's); FX 2's at + G_BAR_N */
#define G_BAR_N     0xacu
#define G_PICK      0x28d4u     /* u16 row << 4 | col */
#define G_PICKED    0x28e0u
#define VT_BAR      0x080f16d8u
#define BAR_FILL    0x44        /* x, y, w, h */
#define BAR_PARTIAL 0x41
#define LIVE_GRID   3
typedef void (*barv_fn)(uint8_t *bar, int v);
#define fw_bar_draw ((draw_fn)FN(0x080c2134))
#define fw_bar_fill ((barv_fn)FN(0x080c2040))
int fxs_heard(unsigned sb, int x, const uint8_t *pad, int cls, int32_t *lr, float *out);   /* fxsend.c */
unsigned fx34_send_id(unsigned q);                                                          /* fx34.c */
int fx34_page2(void);

/* bar e's marker (its draw, before stock's: nothing of stock's is in this layer there) */
static void bar_draw(uint8_t *bar, const uint8_t *dc)
{
    const struct ccv *c;
    uint8_t *mb;
    struct gcache *gc;
    uint32_t e;
    if (dc[1] && (c = state()) != 0 && c->live == LIVE_GRID && GUI && *(uint8_t *const *)(GUI + GUI_VIEW) == c->view &&
        (e = (uint32_t)(bar - c->view) - G_BAR1) <= G_BAR_N && !(e % G_BAR_N) && (c->grey >> (e /= G_BAR_N) & 1u) &&
        (gc = gcache_of(c, &mb)) != 0 && gc->b[e].show) {
        int32_t x = *(const int32_t *)(bar + 4), w = *(const int32_t *)(bar + 0xc), h = gc->b[e].h;
        int32_t y = *(const int32_t *)(bar + 8) + (h > 1 ? h : 1) - 1;
        int32_t a[2] = {x + 1, y}, b[2] = {x + w - 2, y};
        px_line_b2(a, b, PAL_GREY, *(void *const *)(dc + 4));
    }
    fw_bar_draw(bar, dc);
}

static const vfn bar_vt[16] = {
    (vfn)0x080c1ec1, (vfn)bar_draw, (vfn)0x080aeb1d, (vfn)0x080aebab, (vfn)0x080c1f19, (vfn)0x080c20e5,
    (vfn)0x080c1f2f, (vfn)0x080c1ee1, (vfn)0x080c1ee5, (vfn)0x080a3317, (vfn)0x080aeb5f, (vfn)0x080a331b,
    (vfn)0x080aec05, (vfn)0x080c1f17, 0, 0};

/* setting id of store st, its entry remembered in b (a store whose entries, type or count moved, or whose entry no
   longer holds id, is looked at again as fw_setting looks: its first entry with id, else 0) */
static inline __attribute__((always_inline)) int setting_at(const uint8_t *st, unsigned id, struct gb *b)
{
    const uint8_t *ents = *(const uint8_t *const *)(st + 4);
    uint32_t key = *(const uint32_t *)(st + 8);
    unsigned at = b->at;
    if (!ents)
        return 0;
    if (ents == b->ents && key == b->skey && at != 0xffffu && *(const uint16_t *)(ents + at) == id)
        return *(const int32_t *)(ents + at + 4u);
    b->at = 0xffffu;
    b->ents = ents;
    b->skey = key;
    for (unsigned i = 0, n = key >> 16; i < n; i++)
        if (*(const uint16_t *)(ents + 8u * i) == id) {
            b->at = (uint16_t)(8u * i);
            return *(const int32_t *)(ents + 8u * i + 4u);
        }
    return 0;
}

/* the grid's signature: the view, the picked pad, the page, which of its two sends there have an LFO / SEQ / LIVE REC
   slot (fxsend.c's masks in the J3 block: lfo, seq = SEQ | LIVE REC; FX 3 / FX 4's lfo34, seq34; bits 0 / 1 in *mods,
   the page in bit 2) (inline in ccv_frame: a frame with nothing to show costs these loads) */
static inline __attribute__((always_inline)) uint32_t grid_sig(const struct ccv *c, const uint8_t *view, unsigned *mods)
{
    unsigned ref = *(const uint16_t *)(view + G_PICK), m = 0;
    if (view[G_PICKED] && !(ref & 0xffccu)) {   /* row and column 0..3 */
        const uint8_t *fxs = (const uint8_t *)c - J3_CCVIS + J3_FXS;
        unsigned sh = (ref & 3u) + (ref >> 2);    /* row x 4 + column (the rest of ref is 0) */
        __asm__("" : "+r"(sh));                   /* (its shift apart: test_knobvis.py's K3 counts every instruction here) */
        sh *= 2u;
        m = (unsigned)((*(const uint32_t *)(fxs + J3_FXS_LFO) | *(const uint32_t *)(fxs + J3_FXS_SEQ)) >> sh) & 3u;
        if ((*(const uint32_t *)(fxs + J3_FXS_LFO34) | *(const uint32_t *)(fxs + J3_FXS_SEQ34)) >> sh & 3u) {
            if (fx34_page2())
                m = 4u | ((unsigned)((*(const uint32_t *)(fxs + J3_FXS_LFO34) |
                                      *(const uint32_t *)(fxs + J3_FXS_SEQ34)) >> sh) & 3u);
        } else if (m && fx34_page2())
            m = 4u;                         /* FX 3 / FX 4 shown, none of them modulated */
    }
    *mods = m;
    return 0x80000000u | m << 16 | ref;     /* (the view and LIVE_GRID are compared besides) */
}

/* the grid after a change (GRID_MOVED in m, beside grid_sig's bits), and once a frame while a bar has a
   marker (that path built for speed) */
#define GRID_MOVED 8u
static __attribute__((noinline, optimize("O2", "no-tree-loop-distribute-patterns"))) void
grid_frame(struct ccv *c, uint8_t *view, uint32_t sig, unsigned m)
{
    unsigned ref = *(const uint16_t *)(view + G_PICK), row = ref >> 4, col = ref & 0xfu, g34 = m >> 2 & 1u, mods = m & 3u;
    uint8_t *mb = 0;
    struct gcache *gc;
    if (m & GRID_MOVED) {
        if (c->live == LIVE_GRID && c->view == view && c->grey && (gc = gcache_of(c, &mb)) != 0)
            for (unsigned e = 0; e < 2u; e++)
                if (gc->b[e].show)
                    view[G_BAR1 + e * G_BAR_N + BAR_PARTIAL] = 1;   /* a marker drawn: redrawn away */
        c->sig = sig;
        c->view = view;
        c->live = LIVE_GRID;
        c->grey = 0;
        c->pad = (uint8_t)(row * 4u + col);
        c->layer = (uint8_t)g34;
        for (unsigned e = 0; e < 2u; e++) {
            uint32_t *vt = (uint32_t *)(view + G_BAR1 + e * G_BAR_N);
            if (*vt == (uint32_t)bar_vt && !(mods >> e & 1u))
                *vt = VT_BAR;               /* no marker to come: stock's own */
        }
        if (!mods || !(mb = master_block_b2()))
            return;
        gc = (struct gcache *)(mb + LFO_GREY_OFFSET);
        for (unsigned e = 0; e < 2u; e++) {
            uint32_t *vt = (uint32_t *)(view + G_BAR1 + e * G_BAR_N);
            gc->b[e].h = gc->b[e].v = -1;
            gc->b[e].show = 0;
            gc->b[e].lr[0] = 0;
            gc->b[e].lr[1] = -1;
            gc->b[e].ents = 0;
            if ((mods >> e & 1u) && (*vt == VT_BAR || *vt == (uint32_t)bar_vt)) {
                *vt = (uint32_t)bar_vt;
                c->grey |= (uint8_t)(1u << e);
            }
        }
        const uint8_t *st = (const uint8_t *)(APP_PADS + row * 0xf0u + col * 0x30u);
        c->cls = (uint8_t)((unsigned)fw_setting(st, P_MODE) - 1u < 2u);
        gc->key = sig ^ GC_MAGIC ^ LIVE_GRID;
    }
    if (!c->grey || !(gc = gcache_of(c, &mb)))
        return;
    const uint8_t *P = engine_pad0();
    if (!P)
        return;
    P += (col * 4u + row) * PAD_OBJ_N;
    if ((*(const uint32_t *)(P + PAD_ID) & 0xffffu) != (row << 8 | col))
        return;
    if (!c->cls) {                      /* the voice fxs_heard's LFO 1 reads (the pad's newest): in RAM, on its word */
        uint32_t v = *(const volatile uint32_t *)(P + PAD_NEWEST);
        if (!ptr_ok(v, 0x24000000u, 0x80000u - VOICE_N) && v && !ptr_ok(v, 0x30000000u, 0x48000u - VOICE_N) &&
            !ptr_ok(v, 0xc0000000u, 0x4000000u - VOICE_N))
            return;
    }
    unsigned p = c->pad, page = c->layer, sb = page * 32u + p * 2u;
    const uint8_t *st = page ? (const uint8_t *)(FX_STORES + 3u * 0x18u)      /* FX 3's / FX 4's fader: row 3 / 4's store */
                             : (const uint8_t *)(APP_PADS + row * 0xf0u + col * 0x30u);
    for (unsigned e = 0; e < 2u; e++) {
        uint8_t *bar = view + G_BAR1 + e * G_BAR_N;
        struct gb *b = &gc->b[e];
        if (!(c->grey >> e & 1u) || bar[KNOB_HIDDEN])
            continue;
        int x = setting_at(page ? st + e * 0x18u : st, page ? fx34_send_id(p) : 0xd9u + e, b);
        int h = -1;
        if (fxs_heard(sb + e, x, c->cls ? P - B_OFF : P, c->cls, b->lr, b->hv)) {
            int v = (int)(b->hv[0] + 0.5f);
            if (v == b->v && b->h >= 0)
                h = b->h;                   /* the same step: the same fill */
            else {
                uint32_t keep[4];
                save(keep, bar + BAR_FILL, 16);
                fw_bar_fill(bar, v);
                h = *(const int32_t *)(bar + BAR_FILL + 12);
                put(bar + BAR_FILL, keep, 16);
                b->v = (int16_t)v;
            }
        }
        unsigned show = h >= 0 && h != *(const int32_t *)(bar + BAR_FILL + 12);
        if (show == b->show && h == b->h)
            continue;
        if (show || b->show)
            bar[BAR_PARTIAL] = 1;           /* as a bar's own setter marks it */
        b->show = (uint8_t)show;
        b->h = (int16_t)h;
    }
}

/* the followed views but the pad view and the Waveform screen, by their vtable: a multiplicative hash (3 bits) names the
   one candidate, so one compare tells any other screen */
#define VT_HASH(vt) ((uint32_t)(vt) * 0xa75dbu >> 29)
static const uint32_t followed[8] = {
    [VT_HASH(VT_MIXER)] = VT_MIXER, [VT_HASH(VT_FXVIEW)] = VT_FXVIEW, [VT_HASH(VT_SEQ)] = VT_SEQ,
    [VT_HASH(VT_STEPS)] = VT_STEPS, [VT_HASH(VT_PADVIEW)] = VT_PADVIEW, [VT_HASH(VT_WAVE)] = VT_WAVE};
_Static_assert((1u << VT_HASH(VT_MIXER) | 1u << VT_HASH(VT_FXVIEW) | 1u << VT_HASH(VT_SEQ) | 1u << VT_HASH(VT_STEPS) |
                1u << VT_HASH(VT_PADVIEW) | 1u << VT_HASH(VT_WAVE)) == 0x7du, "the six followed views: six slots");

/* the LFO page's knobs, their ids and shown flags, into sig (a function of its own: ccv_frame keeps its registers) */
static __attribute__((noinline)) uint32_t lfo_page_sig(const uint8_t *view, uint32_t sig, const struct ccv *c)
{
    if (((const uint8_t *)c)[J3_PAGE2 - J3_CCVIS])            /* (struct p2's first byte) */
        return sig;                 /* LFO+ (page2.c): its knobs stay what they are */
    for (unsigned i = 0; i < 8u; i++)
        sig = sig * 31u + (*(const uint16_t *)(view + PV_BIG0 + i * PV_BIG_N + BK_ID) |
                           (uint32_t)view[PV_BIG0 + i * PV_BIG_N + KNOB_HIDDEN] << 16);
    return sig;
}

/* the ids of the eight big knobs from k on, into sig (a function of its own too) */
static __attribute__((noinline)) uint32_t big_ids_sig(const uint8_t *k, uint32_t sig)
{
    unsigned i = 8u;
    do {
        sig = sig * 31u + *(const uint16_t *)(k + BK_ID);
        k += PV_BIG_N;
    } while (--i);
    return sig;
}

/* wt_poll_b2, once a GUI frame (bank 2 live) */
void ccv_frame(void)
{
    uint8_t *gui = GUI, *view = gui ? *(uint8_t *const *)(gui + GUI_VIEW) : 0;
    struct ccv *c = state();
    if (!c)
        return;
    uint32_t vt = view ? *(const uint32_t *)view : 0u;
    unsigned id, pad, nbig = 0, big0 = PV_BIG0, nrow = 0, row0 = PV_ROW0, rstep = PV_ROW_N;
    uint32_t sig = 0;
    uint8_t *store;
    if (vt == VT_PADVIEW || vt == VT_WAVE) {
        id = *(const uint16_t *)(view + (vt == VT_PADVIEW ? PV_PAD : WV_PAD));
        unsigned row = id >> 4, col = id & 0xfu;
        if (id > 0x33u || col > 3u)
            goto off;
        store = (uint8_t *)(APP_PADS + row * 0xf0u + col * 0x30u);
        pad = col * 4u + row;
        if (vt == VT_PADVIEW) {
            uint32_t page = *(const uint32_t *)(view + PV_PAGE);
            nbig = 8;                    /* (its rows: below, once something changed) */
            sig = page * 0x85ebca6bu ^ *(const uint32_t *)(view + PV_ROWS);
            if (page == 2u)              /* the LFO page rebinds its knobs in place (Rate: free or synced) */
                sig = lfo_page_sig(view, sig, c);
        } else {
            nrow = 4;
            row0 = WV_KNOB0;
            rstep = WV_KNOB_N;
        }
    } else {
        if (followed[VT_HASH(vt)] != vt) {
            if ((int32_t)vt < 0 && view == GUI + GRID) {   /* the FX grid: its vtable fx34.c's copy in the J3 block
                                                              (SDRAM; stock's and bank 2's are in flash) */
                unsigned m;
                uint32_t gs = grid_sig(c, view, &m);
                if (c->live != LIVE_GRID || c->sig != gs || c->view != view)
                    grid_frame(c, view, gs, m | GRID_MOVED);
                else if (c->grey)
                    grid_frame(c, view, gs, m);
                return;
            }
            goto off;                    /* any other screen */
        }
        if (vt == VT_MIXER) {
            mixer_frame(c, view);
            return;
        }
        if (vt == VT_FXVIEW) {
            id = *(const uint16_t *)(view + FV_REF);
            if ((id & 0xf0fu) != 0x300u || (id >> 4 & 0xfu) > 4u)
                goto off;                /* a sequence's or a section's page: not followed */
            store = (uint8_t *)(FX_STORES + (id >> 4 & 0xfu) * 0x18u);
            pad = NO_PAD;
            nbig = 8;
            big0 = FV_BIG0;
        } else {                         /* a sequence's screen or its step screen */
            id = *(const uint16_t *)(view + (vt == VT_SEQ ? SQ_REF : SS_REF));
            if ((id & 0xffccu) != 0x100u)
                goto off;                /* a sequence: layer 1, row and column 0..3 */
            store = (uint8_t *)(SEQ_STORES + (id >> 4 & 3u) * 0x370u + (id & 3u) * 0xb0u);
            unsigned layer = (unsigned)fw_setting(store, 0xc0);
            if (layer > 3u)
                goto off;
            store += layer * 0x2cu;
            sig = (uint32_t)(uintptr_t)store;   /* another layer: another signature */
            pad = SEQ_PAD;
            nrow = 4;
            row0 = vt == VT_SEQ ? SQ_KNOB0 : SS_ROW0;
            rstep = vt == VT_SEQ ? WV_KNOB_N : PV_ROW_N;
        }
    }
    if (vt != VT_PADVIEW) {              /* these views rebind their knobs in place: their ids into the signature */
        if (nbig)                        /* (8) */
            sig = big_ids_sig(view + big0, sig);
        for (unsigned i = 0; i < nrow; i++)
            sig = sig * 31u + *(const uint32_t *)(view + row0 + i * rstep + RK_ID);
    }
    const struct slot *sl = *(const struct slot *const *)(store + 0x10);
    unsigned n = sl ? *(const uint16_t *)(store + 0x14) : 0u;
    sig = slots_sig(sl, n, pad, sig ^ id * 0x9e3779b1u ^ (uint32_t)(uintptr_t)view);
    if (c->live == LIVE_PADVIEW && c->sig == sig && c->view == view && !(c->grey && grey_frame(c, view)))
        return;
    if (vt == VT_PADVIEW) {              /* 2.7: the list pages' rows only (on a knob page they are not drawn: no mark) */
        uint32_t page = *(const uint32_t *)(view + PV_PAGE);
        nrow = page == 1u || page == 4u ? *(const uint32_t *)(view + PV_ROWS) : 0u;
        nrow = nrow < PV_ROW_MAX ? nrow : PV_ROW_MAX;
    }
    uint32_t okey = c->sig ^ GC_MAGIC ^ c->live;
    const uint8_t *oview = c->view;
    unsigned oid = c->live == LIVE_PADVIEW ? c->id : 0xffffu;
    c->sig = sig;
    c->view = view;
    c->store = store;
    c->pad = (uint8_t)pad;
    c->id = (uint16_t)id;
    c->live = LIVE_PADVIEW;
    /* something changed: the knobs of the driven targets get our draw (once) and are marked for a redraw; 2.7: so is
       a big knob driven at the last change and no more (a CC now moves it: its heard value goes) */
    unsigned bdrv = 0, was = c->bdrv;
    for (unsigned i = 0; i < nbig; i++) {
        uint8_t *k = view + big0 + i * PV_BIG_N;
        uint32_t *w = (uint32_t *)k;
        if (*w == VT_BIG || *w == (uint32_t)big_vt) {
            unsigned d = (unsigned)driven(store, sl, n, *(const uint16_t *)(k + BK_ID), pad);
            if (d)
                *w = (uint32_t)big_vt;
            if (d || (was >> i & 1u)) {
                k[BK_PARTIAL] = 1;
                mark_label(k + BK_LABEL);
            }
            bdrv |= d << i;
        }
    }
    c->bdrv = (uint8_t)bdrv;
    for (unsigned i = 0; i < nrow; i++) {
        uint8_t *k = view + row0 + i * rstep;
        uint32_t *w = (uint32_t *)k;
        if (*w == VT_ROW || *w == (uint32_t)row_vt) {
            int d = driven(store, sl, n, (unsigned)*(const int32_t *)(k + RK_ID), pad);
            if (!d && *w == VT_ROW)
                continue;
            *w = d ? (uint32_t)row_vt : VT_ROW;   /* (2.7: ours only while driven - a row is never grey; one driven
                                                     no more is drawn again, as stock draws it) */
            mark_label(k + 0x9c);
            mark_label(k + 0xf4);
        }
    }
    grey_build(c, view, store, sl, n, nbig, big0, okey, oview, oid);
    for (unsigned i = 0; nrow && i < n; i++)
        if (LR_IS_SRC(sl[i].src) && !sl[i].amount && sl[i].dest - 0x8fu < 4u && pad < 16u) {
            c->grey = 1;                 /* looked at every frame (ints_moved) */
            c->big0 = 0;
        }
    grey_frame(c, view);
    return;
off:
    c->live = 0;                         /* another screen: the next one starts afresh */
}
