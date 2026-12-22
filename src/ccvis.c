/*
 * The pad editing screen and the Mixer show what a MIDI controller makes a pad play. Original 1010music Blackbox,
 * firmware 3.1.9. Flash bank 2, leaf code: it calls stock only (at fixed addresses) and bank 2.
 *
 * STOCK. A MIDI CC never changes a setting: a pad's mod slot whose source is MIDI (a CC on a channel, Mod Wheel, MIDI
 * Vol, MIDI Pan) is a modulation the engine adds on top of the knob's setting, like an LFO. The knob keeps showing its
 * own setting, whatever the controller does (CC74 at 127 on Filter: the knob says 0.0 %, the pad plays +98.4 %).
 *
 * THIS. The screens show what is heard: a knob's needle and its number follow the controller, the number in cyan
 * (palette 5) while it differs from the setting, and a small orange dot (palette 57, Orange's bright shade) past the
 * needle's end marks the setting itself. The pad editing view: its Main / LFO / LFO+ knobs and its list pages' rows
 * (Pan on Conf; Start, Length, Loop Start, Loop End on Pos); the Waveform screen (screen 0x12, view vtable 0x080f0004):
 * its four corner knobs; an FX cell's knob page (screens 0x23 / 0x24, view vtable 0x080f07bc: Delay, Reverb); the Mixer:
 * each pad's Level text and Pan marker. A sequence's slots are not followed (its sums run only in its player). Sound: unchanged (nothing here is read by the
 * engine). LFOs and the other non-MIDI sources are left out (the knobs would wobble).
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
 * 0x1a / 0x1c / 0x1d) read the pad's engine object (its pads in column order, 0x1390 bytes each, from engine + 0x10810
 * -> + 8: the floats FUN_080596b0 writes at + 0x128 / + 0x130 / + 0x138 for the pad's MIDI In channel). A CC above 119
 * never reaches the table (the engine ignores it too).
 * CPU: GUI task only; the audio task runs none of it. Per frame on the two screens: one pass over the shown pads' MIDI
 * slots (a few loads each). Per change: a walk of the view's widgets. Per draw of a widget whose heard value differs:
 * one value format and a copy back.
 */
#include <stdint.h>
#include "j3.h"
#include "padshape.h"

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

#define GUI         (*(uint8_t *const volatile *)0x24002e6cu)
#define GUI_VIEW    0x2b4
#define MIDI_OBJ    (*(uint8_t *const volatile *)0x240445d0u)
#define ENGINE_PADS (*(uint8_t *const volatile *)(0x2400a9c0u + 0x10810u))
#define PADS_VT     0x080d0890u
#define PAD_OBJ_N   0x1390u
#define APP_PADS    (0x24020088u + 0x1840u)

#define VT_PADVIEW  0x080f1284u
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
#define RK_HI       0x150       /* the top of its range */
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
                           sample's frames (FUN_080636f0 of the voice's sample; here the row knob's top, + 0x150, which
                           stock ranges to them), clamped to 0 .. frames + hi (Start FUN_08056f0c, Length FUN_08056e84,
                           Loop Start / End @0x08057384 / 0x08057340): rows only */
    int32_t k;          /* setting units per 1.0 of amount x source */
    int32_t lo, hi;     /* the clamp, in setting units */
};
#define SUM_WHOLE 0
#define SUM_PITCH 1
#define SUM_LEVEL 2
#define SUM_POS 3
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
};
#define NT ((int)(sizeof tgts / sizeof tgts[0]))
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
};
#define NO_PAD 0xffu

#define LIVE_PADVIEW 1
#define LIVE_MIXER 2
struct ccv {
    uint32_t sig;
    uint8_t *view;
    uint8_t *store;
    uint8_t pad;        /* the engine's pad index: col * 4 + row */
    uint8_t live;       /* LIVE_PADVIEW / LIVE_MIXER: the screen the state is for; 0 none */
    uint16_t id;
};
_Static_assert(sizeof(struct ccv) <= J3_CCVIS_BYTES, "ccvis' state outgrew its room in the J3 block");

static struct ccv *state(void)
{
    uint8_t *j = j3_block_b2();
    return j ? (struct ccv *)(j + J3_CCVIS) : 0;
}

static const struct tgt *tgt_of(unsigned id, unsigned pad)
{
    const struct tgt *t = pad < 16u ? tgts : fx_tgts;
    int n = pad < 16u ? NT : (int)(sizeof fx_tgts / sizeof fx_tgts[0]);
    for (int i = 0; i < n; i++)
        if (t[i].id == id)
            return &t[i];
    return 0;
}

/* where the MIDI sources are, looked up once per pass */
struct srcs {
    const uint8_t *midi, *p0;
};

static void srcs_get(struct srcs *x)
{
    const uint8_t *c = ENGINE_PADS;
    x->midi = MIDI_OBJ;
    x->p0 = c && *(const uint32_t *)c == PADS_VT ? *(const uint8_t *const *)(c + 8) : 0;
}

/* a MIDI source's value as the engine reads it; 0 = not a MIDI source (or nothing behind it). pad: 0..15, NO_PAD: CCs only */
static const float *source(const struct srcs *x, unsigned src, int bi, unsigned pad)
{
    if (src & 0x8000u) {
        unsigned cc = src & 0x7fu;
        if (cc > 0x77u || !x->midi)
            return 0;
        const uint8_t *t = *(const uint8_t *const *)(x->midi + (bi ? 0x2f4u : 0x2b4u) + ((src >> 5) & 0x3cu));
        return t ? (const float *)(t + cc * 8u + 4u) : 0;
    }
    unsigned k = src - 0x1au;                 /* Mod Wheel 0, MIDI Vol 2, MIDI Pan 3 */
    if ((k != 0u && k != 2u && k != 3u) || !x->p0 || pad >= 16u)
        return 0;
    return (const float *)(x->p0 + pad * PAD_OBJ_N + 0x128u + 8u * (k ? k - 1u : 0u));
}

struct slot {
    int32_t amount;
    uint16_t src, dest, n, pad;
};

/* the heard value of setting v of target t on a pad (its store, the engine's index for it); 0 = no MIDI slot drives
   it. *out holds the sample's frames on the way in (SUM_POS). Global for test_ccvis.py, which calls it as ccv_heard. */
static int heard_of(const uint8_t *store, unsigned pad, const struct tgt *t, int v, int *out)
{
    const struct slot *sl = *(const struct slot *const *)(store + 0x10);
    unsigned n = *(const uint16_t *)(store + 0x14);
    float sum = 0.0f;
    int any = 0;
    struct srcs x;
    srcs_get(&x);
    for (unsigned i = 0; sl && i < n; i++) {
        if (sl[i].dest != t->id)
            continue;
        const float *s = source(&x, sl[i].src, t->bi, pad);
        if (s) {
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

/* ---- the Main / LFO / LFO+ pages' knobs (stock's vtable 0x080f0144) ----
   its + 0x98 (what the needle and the number show) and its value label (+ 0xa0, 0x58 bytes: text, colour, dirty
   flags) are all its value setter changes; both are put back after the draw */
#define BK_SAVE 0x58
static void bk_any(uint8_t *k, const uint8_t *dc, const void *clip, int whole)
{
    const struct ccv *c = owner(k);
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
static void rk_any(uint8_t *k, const uint8_t *dc, const void *clip, int whole)
{
    const struct ccv *c = owner(k);
    const struct tgt *t = c ? tgt_of((unsigned)*(const int32_t *)(k + RK_ID), c->pad) : 0;
    int v = t ? fw_setting(c->store, t->id) : 0, h = *(const int32_t *)(k + RK_HI);
    if (!t || !heard(c, t, v, &h) || h == v) {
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
    k[0x9c + LABEL_COLOUR] = PAL_CYAN;
    k[0xf4 + LABEL_COLOUR] = PAL_CYAN;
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

static int driven(const struct slot *sl, unsigned n, unsigned id, unsigned pad)
{
    if (!tgt_of(id, pad))
        return 0;
    for (unsigned i = 0; i < n; i++)
        if (sl[i].dest == id && ((sl[i].src & 0x8000u) || sl[i].src == 0x1au || sl[i].src == 0x1cu || sl[i].src == 0x1du))
            return 1;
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
#define VT_MIXER    0x080f0f10u
#define MX_CELL0    0x3ac
#define VT_CELL     0x080effc4u
#define CELL_SAVE   0xc8
#define CELL_SAVE_N 0xc0
typedef void (*text_fn)(uint8_t *cell, const char *text);
typedef int (*fmt_fn)(char *to, unsigned n, const char *fmt, ...);
#define fw_cell_draw ((draw_fn)FN(0x080a43b8))
#define fw_cell_text ((text_fn)FN(0x080a4e4c))
#define fw_cell_pan  ((kv_fn)FN(0x080a4ec4))
#define fw_snprintf  ((fmt_fn)FN(0x080c89f4))
#define MX_FMT_NEG   (*(const char *const *)0x080b5c64u)   /* FUN_080b5b0c's own formats: "-%d.%01d" */
#define MX_FMT_POS   (*(const char *const *)0x080b5c68u)   /* "+%d.%01d" */

static void mx_any(uint8_t *cell, const uint8_t *dc, const void *clip, int whole)
{
    const struct ccv *c = state();
    uint8_t *view = c && c->live == LIVE_MIXER && GUI ? *(uint8_t *const *)(GUI + GUI_VIEW) : 0;
    uint32_t at = view && view == c->view ? (uint32_t)(cell - view - MX_CELL0) : 0xffffffffu;
    unsigned row = at / 0x680u, col = at % 0x680u / 0x1a0u;
    int lv = 0, pv = 0, lh = 0, ph = 0, lon = 0, pon = 0;
    if (row < 4u && at % 0x1a0u == 0) {
        const uint8_t *st = (const uint8_t *)(APP_PADS + row * 0xf0u + col * 0x30u);
        unsigned pad = col * 4u + row;
        lv = fw_setting(st, 0x04);
        pv = fw_setting(st, 0x62);
        lon = heard_of(st, pad, tgt_of(0x04, pad), lv, &lh) && lh != lv;
        pon = heard_of(st, pad, tgt_of(0x62, pad), pv, &ph) && ph != pv;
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

/* the Mixer, once a frame: every pad's MIDI slots on Level / Pan into the signature; on a change their cells */
static void mixer_frame(struct ccv *c, uint8_t *view)
{
    uint32_t sig = (uint32_t)(uintptr_t)view * 0x9e3779b1u, drv = 0;
    struct srcs x;
    srcs_get(&x);
    for (unsigned p = 0; p < 16u; p++) {
        const uint8_t *st = (const uint8_t *)(APP_PADS + (p & 3u) * 0xf0u + (p >> 2) * 0x30u);   /* p = col * 4 + row */
        const struct slot *sl = *(const struct slot *const *)(st + 0x10);
        unsigned n = sl ? *(const uint16_t *)(st + 0x14) : 0u;
        for (unsigned i = 0; i < n; i++) {
            if (sl[i].dest != 0x04 && sl[i].dest != 0x62)
                continue;
            const float *s = source(&x, sl[i].src, 0, p);
            if (s) {
                sig = (sig ^ ((uint32_t)sl[i].src << 16 | sl[i].dest) ^ (uint32_t)sl[i].amount ^ *(const uint32_t *)s) *
                      0x01000193u + p;
                drv |= 1u << p;
            }
        }
    }
    if (c->live == LIVE_MIXER && c->sig == sig && c->view == view)
        return;
    c->sig = sig;
    c->view = view;
    c->live = LIVE_MIXER;
    for (unsigned p = 0; p < 16u; p++) {
        uint8_t *cell = view + MX_CELL0 + (p & 3u) * 0x680u + (p >> 2) * 0x1a0u;
        uint32_t *vt = (uint32_t *)cell;
        if ((drv >> p & 1u) && (*vt == VT_CELL || *vt == (uint32_t)cell_vt)) {
            *vt = (uint32_t)cell_vt;
            cell[0x17c] = 1;      /* as the cell's own setters mark it */
            cell[0x17d] = 1;
        }
    }
}

#define VT_WAVE     0x080f0004u   /* the Waveform screen: its pad ref (u16) at + 0x29c, its four knobs 0x2e0 apart */
#define WV_PAD      0x29c
#define WV_KNOB0    0x670
#define WV_KNOB_N   0x2e0
#define VT_FXVIEW   0x080f07bcu   /* an FX / sequence cell's knob page: its ref (u16 layer << 8 | row << 4) at + 0x488 */
#define FV_REF      0x488
#define FV_BIG0     0x490
#define FX_STORES   (0x24020088u + 0x2fc0u)   /* an FX cell's store, 0x18 bytes a row */

/* wt_poll_b2, once a GUI frame (bank 2 live) */
void ccv_frame(void)
{
    uint8_t *gui = GUI, *view = gui ? *(uint8_t *const *)(gui + GUI_VIEW) : 0;
    struct ccv *c = state();
    if (!c)
        return;
    uint32_t vt = view ? *(const uint32_t *)view : 0u;
    if (vt == VT_MIXER) {
        mixer_frame(c, view);
        return;
    }
    unsigned id, pad, nbig = 0, big0 = PV_BIG0, nrow = 0, row0 = PV_ROW0, rstep = PV_ROW_N;
    uint32_t sig = 0;
    uint8_t *store;
    if (vt == VT_FXVIEW) {
        id = *(const uint16_t *)(view + FV_REF);
        if ((id & 0xf0fu) != 0x300u || (id >> 4 & 0xfu) > 4u)
            goto off;                    /* a sequence's or a section's page: not followed */
        store = (uint8_t *)(FX_STORES + (id >> 4 & 0xfu) * 0x18u);
        pad = NO_PAD;
        nbig = 8;
        big0 = FV_BIG0;
    } else {
        if (vt == VT_PADVIEW)
            id = *(const uint16_t *)(view + PV_PAD);
        else if (vt == VT_WAVE)
            id = *(const uint16_t *)(view + WV_PAD);
        else
            goto off;
        unsigned row = id >> 4, col = id & 0xfu;
        if (id > 0x33u || col > 3u)
            goto off;
        store = (uint8_t *)(APP_PADS + row * 0xf0u + col * 0x30u);
        pad = col * 4u + row;
        if (vt == VT_PADVIEW) {
            nbig = 8;
            nrow = *(const uint32_t *)(view + PV_ROWS);
            nrow = nrow < PV_ROW_MAX ? nrow : PV_ROW_MAX;
            sig = *(const uint32_t *)(view + PV_PAGE) * 0x85ebca6bu ^ *(const uint32_t *)(view + PV_ROWS);
        } else {
            nrow = 4;
            row0 = WV_KNOB0;
            rstep = WV_KNOB_N;
        }
    }
    if (vt != VT_PADVIEW) {              /* these views rebind their knobs in place: their ids into the signature */
        for (unsigned i = 0; i < nbig; i++)
            sig = sig * 31u + *(const uint16_t *)(view + big0 + i * PV_BIG_N + BK_ID);
        for (unsigned i = 0; i < nrow; i++)
            sig = sig * 31u + *(const uint32_t *)(view + row0 + i * rstep + RK_ID);
    }
    const struct slot *sl = *(const struct slot *const *)(store + 0x10);
    unsigned n = sl ? *(const uint16_t *)(store + 0x14) : 0u;
    sig ^= id * 0x9e3779b1u ^ (uint32_t)(uintptr_t)view;
    struct srcs x;
    srcs_get(&x);
    for (unsigned i = 0; i < n; i++) {
        const float *s = source(&x, sl[i].src, 0, pad);    /* a CC's 0..1 copy: the -1..1 one moves with it */
        if (s)
            sig = (sig ^ ((uint32_t)sl[i].src << 16 | sl[i].dest) ^ (uint32_t)sl[i].amount ^ *(const uint32_t *)s) *
                  0x01000193u + i;
    }
    if (c->live == LIVE_PADVIEW && c->sig == sig && c->view == view)
        return;
    c->sig = sig;
    c->view = view;
    c->store = store;
    c->pad = (uint8_t)pad;
    c->id = (uint16_t)id;
    c->live = LIVE_PADVIEW;
    /* something changed: the knobs of the driven targets get our draw (once) and are marked for a redraw */
    for (unsigned i = 0; i < nbig; i++) {
        uint8_t *k = view + big0 + i * PV_BIG_N;
        uint32_t *w = (uint32_t *)k;
        if ((*w == VT_BIG || *w == (uint32_t)big_vt) && driven(sl, n, *(const uint16_t *)(k + BK_ID), pad)) {
            *w = (uint32_t)big_vt;
            k[BK_PARTIAL] = 1;
            mark_label(k + BK_LABEL);
        }
    }
    for (unsigned i = 0; i < nrow; i++) {
        uint8_t *k = view + row0 + i * rstep;
        uint32_t *w = (uint32_t *)k;
        if ((*w == VT_ROW || *w == (uint32_t)row_vt) && driven(sl, n, (unsigned)*(const int32_t *)(k + RK_ID), pad)) {
            *w = (uint32_t)row_vt;
            mark_label(k + 0x9c);
            mark_label(k + 0xf4);
        }
    }
    return;
off:
    c->live = 0;                         /* another screen: the next one starts afresh */
}
