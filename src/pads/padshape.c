/*
 * A pad's one-cycle shape, for every screen that draws one (padshape.h). Original 1010music Blackbox, firmware 3.1.9.
 * Flash bank 2, leaf code: it calls only stock at fixed addresses and bank 2 (no cave code, no memset / memcpy).
 *
 * THE WAVETABLE: a pad is one exactly when the engine plays it as one (wt_voice.c wt_pad_table).
 * Its cycle at a layer is read from its drawn table: the richest band-limited level whose top harmonic is at most n / 2
 * (so nothing aliases into a picture of n points), linearly interpolated along the cycle and, for SHAPE_NOW, between the
 * two frames either side of the Position (frame pm x 7 / 1000, as wt_render morphs). Layers 1..8 are frames 0..7. The
 * table is read under the handshake with the disk task (wt_voice.c wt_table_in / wt_table_out: gui_in held for one
 * layer's points, nothing else in between); a table not drawn whole, or gone back to the heap, is SHAPE_WAIT.
 *
 * THE OSCILLATOR, first (it wins over P_WT, as in the engine): a pad is one exactly when the engine plays it as one, and
 * its settings are the ones the engine starts a note with - both from wt_voice.c wt_pad_osc, the one reading of the
 * rows. Its cycle is computed, not read: osc_dsp.c osc_shape_points, the very code of osc_shape_cycle (the centre
 * oscillator before band-limiting: Shape, Width, Sync, FM and its Ratio; Sub, Detune and Decay are not in one cycle's
 * shape), Noise from a fixed seed so it holds still. No table, so no handshake (never wt_table_in), never SHAPE_WAIT for
 * SHAPE_NOW, and no layers: the Waveform screen draws the one cycle, its name and no Position. sig folds in a tag no
 * Wavetable's first input (its table + 1, 1..20) can equal, then Shape, Width, Sync, FM and Ratio - and nothing else,
 * so a turn of Sub, Detune or Decay redraws nothing.
 */
#include <stdint.h>
#include "core/j3.h"
#include "osc/osc.h"
#include "pads/padshape.h"
#include "wavetable/wt.h"
#include "wavetable/wt_voice.h"

#define FN(addr) ((addr) | 1u)
typedef int (*setting_fn)(const void *store, int param);
#define fw_setting ((setting_fn)FN(0x08093e9c)) /* (store, id): 0 when absent */
#define P_WT_POS 0x192

/* ---- CYBERBOX's block, found as master.c (master_block: the backup SRAM word and its check) and j3.c (j3_block: the
   word at J3_PTR_OFFSET in master's block) find it; test_wtwave.py runs this and the bank-1 pair on the same memory ---- */
#define RCC_AHB4ENR (*(volatile uint32_t *)0x580244e0u)
#define BKPRAMEN (1u << 28)                           /* on from the first boot hook (od.c bkp_enable); off: nothing */
#define PRISM_MEM (*(volatile uint32_t *)0x38800f70u) /* master.c PRISM_MEM / PRISM_CHECK / PRISM_KEY */
#define PRISM_CHECK (*(volatile uint32_t *)0x38800f74u)
#define PRISM_KEY 0x5052534du
#define MASTER_BYTES (0x56800u + 0x3e110u) /* master.c PRISM_BYTES + EXTRA_BYTES */
/* 2.10: bank 1's copy of the answer (master.c MB_CACHE: patch RAM, cached), as bank 1's master_block takes it since 2.7,
   instead of an RCC register and two backup SRAM words every time. master_alloc writes it once a boot, in main, before
   any call of this function or of j3_block_b2, whatever the power-on left there, with what the check below gives; nothing
   writes it after (test_mbcache.py). 0, as in a rig that never runs master_alloc: worked out as before. */
#define MB_CACHE (*(const volatile uint32_t *)0x2405ff54u)

uint8_t *master_block_b2(void)
{
    uint32_t c = MB_CACHE;
    if (c)
        return (uint8_t *)c;
    if (!(RCC_AHB4ENR & BKPRAMEN))
        return 0;
    uint32_t m = PRISM_MEM;
    return m < 0xc0000000u || m >= 0xc4000000u - MASTER_BYTES || (m ^ PRISM_KEY) != PRISM_CHECK ? 0 : (uint8_t *)m;
}

uint8_t *j3_block_b2(void)
{
    uint8_t *m = master_block_b2();
    if (!m)
        return 0;
    uint32_t a = *(const volatile uint32_t *)(m + J3_PTR_OFFSET);
    return a >= 0xc0000000u && a <= 0xc4000000u - J3_BYTES ? (uint8_t *)a : 0;
}

/* ---- the Wavetable ---- */
static const uint16_t lvl_off[WT_LEVELS] = {0, 2048, 4096, 6144, 8192, 9216, 9728, 9984, 10112}; /* wt_dsp.c */
static const uint8_t lvl_bits[WT_LEVELS] = {11, 11, 11, 11, 10, 9, 8, 7, 6};
static const uint16_t lvl_h[WT_LEVELS] = {512, 256, 128, 64, 32, 16, 8, 4, 2};

/* one cycle of table tab, layer as above, n points (n >= 1) */
static void wt_points(const int16_t *tab, int layer, int pm, int16_t *pts, int n)
{
    int k = 0;
    while (k < WT_LEVELS - 1 && 2 * lvl_h[k] > n)
        k++;
    int f = layer - 1, fr = 0; /* frame, and the next one's share in thousandths */
    if (layer == SHAPE_NOW)
    {
        int q = pm * (WT_FRAMES - 1);
        f = q / 1000;
        fr = q - f * 1000;
        if (f > WT_FRAMES - 2)
        {
            f = WT_FRAMES - 2;
            fr = 1000;
        }
    }
    const int16_t *a = tab + f * WT_FRAME_LEN + lvl_off[k], *b = fr ? a + WT_FRAME_LEN : a;
    uint32_t len = 1u << lvl_bits[k], mask = len - 1u;
    for (int i = 0; i < n; i++)
    {
        uint32_t ph = (uint32_t)i * (len << 8) / (uint32_t)n, i0 = ph >> 8, i1 = (i0 + 1u) & mask;
        int32_t t = (int32_t)(ph & 255u);
        int32_t va = a[i0] + (((a[i1] - a[i0]) * t) >> 8), vb = b[i0] + (((b[i1] - b[i0]) * t) >> 8);
        pts[i] = (int16_t)(va + (vb - va) * fr / 1000);
    }
}

/* ---- the Oscillator ---- */
#define OSC_SIG_TAG 0x4f534321u /* "!CSO": not a Wavetable's first input (1..20) */

/* pad_shape_points for an Oscillator pad. Not inlined, and reached by a tail call: its settings live in its own frame,
   so a Wavetable pad's draw runs no deeper than it did. */
static __attribute__((noinline)) int osc_points(const uint8_t *store, int layer, int16_t *pts, int n,
                                                struct shape_info *info)
{
    struct osc_params p;
    if (!wt_pad_osc(store, &p))
        return SHAPE_NONE;       /* (the app task changed the pad in between) */
    int ok = layer == SHAPE_NOW; /* one cycle, no layers behind it */
    if (ok && pts && n > 0)
        osc_shape_points(&p, pts, n);
    if (info)
    {
        info->name = osc_shape_names[p.shape >= 1 && p.shape <= OSC_SHAPES ? p.shape : OSC_SAW]; /* (anything else
                                                   plays a Saw: osc.h) */
        info->pos = -1;
        info->layers = 0;
        info->lkey = 0;
        uint32_t s = 0x811c9dc5u; /* FNV-1a over what a picture of it depends on */
        const uint32_t in[6] = {OSC_SIG_TAG, p.shape, p.width, p.sync, p.fm, p.fm_ratio};
        for (int i = 0; i < 6; i++)
            s = (s ^ in[i]) * 0x01000193u;
        info->sig = s | 1u;
    }
    return ok ? SHAPE_OK : SHAPE_WAIT;
}

int pad_shape_points(const uint8_t *store, int layer, int16_t *pts, int n, struct shape_info *info)
{
    if (wt_pad_osc(store, 0)) /* an Oscillator pad: first (P_OSC wins over P_WT), never a table */
        return osc_points(store, layer, pts, n, info);
    int t = wt_pad_table(store);
    if (t < 0)
        return SHAPE_NONE;
    int pm = fw_setting(store, P_WT_POS);
    pm = pm < 0 ? 0 : pm > 1000 ? 1000
                                : pm;
    uint8_t *j = j3_block_b2(), *area = j ? j + J3_WT : 0;
    const int16_t *tab = area ? wt_table_in(area, t) : 0;
    int ok = tab && layer >= 0 && layer <= WT_FRAMES;
    if (ok && pts && n > 0)
        wt_points(tab, layer, pm, pts, n);
    if (area)
        wt_table_out(area);
    if (info)
    {
        info->name = wt_wave_names[t + 1];
        info->pos = pm;
        info->layers = WT_FRAMES;
        info->lkey = (uint32_t)t + 1u;
        uint32_t s = 0x811c9dc5u; /* FNV-1a over what a picture of SHAPE_NOW depends on */
        const uint32_t in[3] = {(uint32_t)t + 1u, (uint32_t)pm, tab != 0};
        for (int i = 0; i < 3; i++)
            s = (s ^ in[i]) * 0x01000193u;
        info->sig = s | 1u;
    }
    return ok ? SHAPE_OK : SHAPE_WAIT;
}
_Static_assert(WT_FRAMES <= SHAPE_LAYERS, "a Wavetable has more frames than a screen has layers for");
