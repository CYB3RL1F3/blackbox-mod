/*
 * The title bar's live load readout: "C38% R61%" in the middle of the loop / progress box at its top right, on every
 * screen. Original 1010music Blackbox, firmware 3.1.9. Flash bank 2, leaf code: it calls stock only (at fixed
 * addresses) and bank 2.
 *
 * WHERE. The GUI holder (GUI + 0x280, FUN_080ab4b8) keeps the status bar at + 0x3c (FUN_080ab614), and the status bar
 * its progress box at + 0x194: stock's progress widget (FUN_080be758, vtable 0x080f14d8) at {256, 224, 63, 12}, y up.
 * Its draw (FUN_080be620) runs on the overlay pass only: a 2 px outline and a fill of w x value / 1000 from the left,
 * both cyan (5; white, 15, with + 0x3c set), a black box at 1100, a grey outline at -200, nothing at all when stopped
 * (-100). The readout is stock's 6 x 8 font (the one the cells' names use), drawn after it: white, black where the fill
 * is under it, so it reads on the cyan and on the bar's background alike and the box's progress still shows round it.
 * A figure above 80 % (C81% on, R81% on; never "--") is drawn red instead, each figure on its own: stock's red, the
 * one the title bar's free card space figure ("23MB") is drawn in (palette 6, #ff0000), over the bar's background; over
 * the fill that red on cyan is too faint to read (2.3 : 1), so there it is stock's darker red (palette 12, #bb2222:
 * 3.6 : 1). A theme (theme.c) gives 12 another colour, and neither red reads on its fill: there the fill keeps black.
 * 9 characters (53 px) fit the 59 px inside the box, 10 at most ("C999% R99%"); "80% CPU - 90% RAM" (17, 101 px) does
 * not, hence C and R.
 *
 * WHAT. Each figure is the worst of the last second or so (four spans of 94 audio blocks, 250 ms each: the span being
 * filled and the three before it, so 0.75 to 1 s), not a mean: a crackle comes from single blocks that run over.
 *  - C = the audio task's load in its worst single block, the Tools figures' own (cpu.c: busy time against the
 *    nominal block, per mille, added to M->sum / M->n once a block). The audio side (mon_block, from seqsrc_tick once a
 *    block) takes each block's load as the growth of the sum when the count grew by exactly one since the block before;
 *    any other growth (Tools or the 5-minute halving reset the sums, the meter restarted, a block not seen) or a growth
 *    past the meter's 9,990 clamp is no reading, so a torn reset can only read low, never high. Read only - the Tools
 *    accumulator, its peak and its late count are left as they are, so Tools shows what it showed before. "--" until
 *    the meter's first report, with a stopped cycle counter (Tools' "--%"), or with no block read in the window.
 *  - R = the share of the firmware's free SDRAM in use at its fullest: the room between its two allocators (HEAP_TOP -
 *    PERM_LOW, where a Wavetable's tables, the project loader's XML and every permanent allocation come from; out of it
 *    they hang), its least in the spans (looked at every block, as C) or now, against the most of it the readout has
 *    seen (the room after boot: struct mon .base, kept at its largest). Read from the two allocator pointers only, so it
 *    shows from the first frame on and never reads "--". 99 at most.
 *    NOT the title bar's red MB figure: that one (FUN_080ab78c "%dMB" / "FULL", from the app's + 0xe988, which only
 *    the disk task fills, message 0xf from FUN_08091b68: f_getfree on the card) is the SD card's free space, shown
 *    only below 256 MB; 64 MB of the SDRAM is handed out at boot (the 615 x 2 32 KB stream buffers of FUN_08070bf4
 *    alone take 40 MB), so a figure of the whole 64 MB would read 97 % or more at all times.
 *
 * WHEN. An audio block is 128 frames (2.67 ms): the audio task hands FUN_0804cb1c half of the 0x400 FUN_08041446 stores
 * at + 0x10 (called with it at 0x080410b4), and the engine's sample clock moves 128 a call. duck_block (bank 1) calls
 * seqsrc_tick once a block with bank 2 live, and it calls mon_block first: one reading into the span's slot, and every
 * 94 blocks (250 ms) the next slot. wt_poll_b2 (once a GUI frame, bank 2 live) calls mon_frame: it puts the vtable
 * below on the box once (stock's, with [1] the draw ours), and once a span has ended (4 updates a second at most) works
 * the two figures out; only a text that changed marks the box for a redraw (+ 0x32, as FUN_080be784 marks a new value;
 * a figure's colour follows from its text, so it never changes alone). The box is redrawn
 * with the rest of the overlay whenever stock redraws it (its value moves every frame while a sequence plays), and the
 * readout with it. Without bank 2 none of this runs: the box keeps stock's vtable and draws as stock.
 * State: struct mon, 48 bytes in the J3 block (j3.h J3_MON). The audio side writes the spans (span, cnt, pk, inv, sum,
 * n), the GUI side the rest; the GUI only reads the spans, so neither ever undoes the other's write.
 *
 * ON / OFF (2.6, Tools > Main "Monitoring:" Off / On, monitor.h). Registered here (mon_register, from chopmode_b2.c's
 * registration with bank 2 there) and added last to Tools Main's rows (mon_rows, from chopmode.c chop_pages through
 * chop_rows_page: the Tools view's page builder call goes there too), so it is set, shown and saved in settings.tml as
 * every other Tools setting is (stock's row, stock's set message, stock's settings save). mon_frame reads it once a GUI
 * frame from the global store: Off is the value 0 only; no entry, or any other value, is On (the default, master.c).
 * Off: the box gets stock's vtable back (marked for a redraw), so it draws as stock's box, pixel for pixel; MON_OFF in
 * .hot tells the audio side, whose mon_block then only keeps its spans empty (no meter or allocator read). On again:
 * the text is worked out at once (from empty spans, as after a boot: "C--"), the box gets mon_vt, the readout goes on.
 */
#include <stdint.h>
#include "core/j3.h"
#include "monitor/monitor.h"
#include "pads/gridorder.h"
#include "macro/macro.h"                 /* mac_watch; pgm.h with it */
#include "pads/padshape.h"

#define FN(addr) ((addr) | 1u)

typedef void (*vfn)(void);
typedef void (*bar_draw_fn)(uint8_t *bar, const uint8_t *dc);
typedef void (*pixel_fn)(void *layer, unsigned x, unsigned y, int colour);

#define fw_bar_draw ((bar_draw_fn)FN(0x080be620))   /* the progress widget's draw (vtable 0x080f14d8 [1]) */
#define fw_pixel ((pixel_fn)FN(0x0808f524))         /* one pixel of a layer (y up) */
typedef void (*register_list_fn)(void *table, int param, const char *label, const char *const *names, int count,
                                 const char *xml);
typedef int (*setting_fn)(const void *store, int param);
typedef void (*row_add_fn)(void *list, int id, int value);
#define fw_register_list ((register_list_fn)FN(0x0808c0d8))
#define fw_setting ((setting_fn)FN(0x08093e9c))     /* a store's value (0 if it has none) */
#define fw_row_add ((row_add_fn)FN(0x080a5038))     /* a page's row list: id, value */
#define SETTINGS ((const uint8_t *)(0x24020088u + 0x8c90u))   /* the app's global settings store: entries + 4, count + 0xa */
#define MON_IDX 43u                  /* P_MON's place in that store as the defaults build it (the loader copies it so) */
#define MON_OFF 0x80u                /* struct mon .hot: Monitoring Off (the GUI writes it, the audio side reads it) */
#define ROW_HEADPHONE 0xba           /* Tools Main's first row (patches/master.py) ... */
#define ROW_THEME 0x144              /* ... and its last (theme.c) */
#define ROW_GLOBAL_IN 0x76           /* Tools MIDI's first row ... */
#define ROW_LIVE 0x1f0               /* ... and its last (live.h) */

#define GUI_PTR (*(uint8_t *const volatile *)0x24002e6cu)
#define GUI_BAR 0x450u               /* GUI + 0x280 the holder, + 0x3c its status bar, + 0x194 the progress box */
#define BAR_VT 0x080f14d8u           /* stock's progress widget vtable */
#define BAR_BOX 0x04                 /* i32 x, y, w, h */
#define BAR_DIRTY 0x32               /* the overlay wants redrawing (its tick hands it on) */
#define BAR_VALUE 0x34               /* per mille, 1100 / -100 / -200 the other states */
#define FONT ((const uint8_t *)0x080ecdc4u)   /* stock's 6 x 8 font: the .data descriptor at 0x240000d0 points here */
#define CH_W 6
#define CH_H 8
#define PAL_BLACK 14
#define PAL_WHITE 15
#define PAL_RED 6                    /* stock's red: the title bar's free card space figure ("23MB") */
#define PAL_RED_FILL 12              /* stock's darker red (#bb2222), for over the fill */
#define PALETTE ((const volatile uint32_t *)0x24000000u)   /* the RAM palette (theme.c swaps it) */
#define RED_FILL_ARGB 0xffbb2222u
#define HOT 80u                      /* a figure above this is drawn red */

#define EVERY 94u                    /* blocks a span: 250 ms of 2.67 ms blocks */
#define SPANS 4u                     /* the window: the span being filled and the three before it */
#define LOAD_MAX 9990u               /* cpu.c's clamp of one block's load (per mille) */
#define METER 0x2405ffd0u            /* cpu.c's struct cpu_state */
#define MT_MAGIC (*(volatile uint32_t *)(METER + 0x00))
#define MT_SUM (*(volatile uint32_t *)(METER + 0x08))
#define MT_N (*(volatile uint16_t *)(METER + 0x14))  /* both written by the audio task (cpu_wait), reset by Tools' draw */
#define MT_STATUS (*(volatile uint8_t *)(METER + 0x21))
#define CPU4 0x43505534u             /* cpu.c MAGIC */
#define STATUS_OK 1
#define HEAP_TOP (*(volatile uint32_t *)0x24000088u)
#define PERM_LOW (*(volatile uint32_t *)0x2400008cu)
#define NONE 0xffffu

struct mon {
    uint32_t base;               /* the most room between the allocators seen (R's 0 %); 0 = not looked yet */
    uint32_t sum;                /* audio: the meter's sum at the last block */
    uint32_t inv[SPANS];         /* audio: each span's least room between the allocators, inverted (~room: the most is
                                    the least room); 0 = no reading */
    uint16_t n;                  /* audio: the meter's count at the last block */
    uint16_t pk[SPANS];          /* audio: each span's worst block load, per mille (0 = none) */
    uint8_t span;                /* audio: spans begun (low 2 bits: the slot being filled) */
    uint8_t cnt;                 /* audio: blocks into it */
    uint8_t seen;                /* GUI: .span at the last update */
    uint8_t hot;                 /* bit 0: C above 80 %, bit 1: R above 80 % (drawn red); set with the text. MON_OFF:
                                    Monitoring Off */
    char text[10];               /* what the box shows ("C999% R99%" at most, else 0-ended); "" = not worked out yet */
};
_Static_assert(sizeof(struct mon) <= J3_MON_BYTES, "j3.h gives the readout J3_MON_BYTES");
_Static_assert(!(__builtin_offsetof(struct mon, text) & 1u), "mon_look: .text by halfwords");
typedef uint16_t __attribute__((may_alias)) text2;

/* once an audio block, from seqsrc_tick (bank 2 live; j: the J3 block). The block before this one's load, if the
   meter's count grew by exactly one since the last call, and the room between the allocators now, into the span */
void mon_block(uint8_t *j)
{
    uint8_t *b = j + (J3_MON & ~0xfffu);     /* one base for every field: their offsets from it fit a load's */
    __asm__("" : "+r"(b));
    struct mon *m = (struct mon *)(b + (J3_MON & 0xfffu));
    if (m->hot & MON_OFF) {          /* Off: no look at this block, the spans kept empty (On starts from none) */
        for (unsigned k = 0; k < SPANS; k++) {
            m->pk[k] = 0;
            m->inv[k] = 0;
        }
        m->span = 0;
        m->cnt = 0;
        return;
    }
    unsigned c = m->cnt, k = m->span & (SPANS - 1u);
    uint8_t *p2 = b + 2u * k, *p4 = b + 4u * k;
    const volatile uint8_t *mt = (const volatile uint8_t *)METER;
    __asm__("" : "+r"(p2), "+r"(p4), "+r"(mt));   /* the slot's two bases and the meter's in registers, each worked
                                                     out once (2.6: room for the Off test above) */
    uint16_t *pk = (uint16_t *)(p2 + (J3_MON & 0xfffu) + __builtin_offsetof(struct mon, pk));    /* &m->pk[k] */
    uint32_t *iv = (uint32_t *)(p4 + (J3_MON & 0xfffu) + __builtin_offsetof(struct mon, inv));   /* &m->inv[k] */
    if (c == 0u) {                   /* a new span: its slot starts empty */
        *pk = 0;
        *iv = 0;
    }
    uint32_t s = *(const volatile uint32_t *)(mt + 0x08), d = s - m->sum;          /* MT_SUM */
    unsigned n = *(const volatile uint16_t *)(mt + 0x14), one = n == m->n + 1u;    /* MT_N: the count stays below
                                                                                      60,001, it never wraps */
    m->sum = s;
    m->n = (uint16_t)n;
    if (one && d <= LOAD_MAX && d > *pk)
        *pk = (uint16_t)d;
    uint32_t inv = ~(HEAP_TOP - PERM_LOW);
    if (inv > *iv)
        *iv = inv;
    if (++c >= EVERY) {
        c = 0;
        m->span++;
    }
    m->cnt = (uint8_t)c;
}

static char *put(char *p, char tag, unsigned v)
{
    *p++ = tag;
    if (v == NONE) {
        *p++ = '-';
        *p++ = '-';
    } else {
        if (v >= 100u)
            *p++ = (char)('0' + v / 100u);
        if (v >= 10u)
            *p++ = (char)('0' + v / 10u % 10u);
        *p++ = (char)('0' + v % 10u);
    }
    *p++ = '%';
    return p;
}

/* the text into t; returns the figures to draw red (struct mon .hot) */
static unsigned work_out(struct mon *m, char *t)
{
    unsigned cpu = NONE;             /* no meter yet, or no cycle counter: "--" */
    if (MT_MAGIC == CPU4 && MT_STATUS == STATUS_OK) {
        unsigned pm = 0;
        for (unsigned k = 0; k < SPANS; k++)
            if (m->pk[k] > pm)
                pm = m->pk[k];
        if (pm)                      /* else no block read in the window (a rendered block is never 0) */
            cpu = pm >= LOAD_MAX ? 999u : (pm + 5u) / 10u;
    }
    uint32_t top = HEAP_TOP, low = PERM_LOW, room = top > low ? top - low : 0u;
    if (room > m->base)
        m->base = room;              /* the heap given back, or the first look */
    for (unsigned k = 0; k < SPANS; k++)
        if (~m->inv[k] < room)       /* no reading (0) is ~0: never less */
            room = ~m->inv[k];
    uint32_t base_k = m->base >> 10, used_k = (m->base - room) >> 10;
    unsigned ram = base_k ? (used_k * 100u + base_k / 2u) / base_k : 99u;
    if (ram > 99u)
        ram = 99u;
    char *p = put(t, 'C', cpu);
    *p++ = ' ';
    p = put(p, 'R', ram);
    *p = 0;
    return (cpu > HOT && cpu != NONE ? 1u : 0u) | (ram > HOT ? 2u : 0u);
}

static void mon_draw(uint8_t *bar, const uint8_t *dc);

/* stock's (its fourteen entries and the two words after them), with [1], the draw, ours */
const vfn mon_vt[16] = {
    (vfn)0x080be5ff, (vfn)mon_draw, (vfn)0x080aeb1d, (vfn)0x080aebab, (vfn)0x080a370d, (vfn)0x080a3315,
    (vfn)0x080a370f, (vfn)0x080a3711, (vfn)0x080a3715, (vfn)0x080a3317, (vfn)0x080aeb5f, (vfn)0x080a331b,
    (vfn)0x080aec05, (vfn)0x080a3321, 0, 0};

/* Tools > Main "Monitoring:" (chopmode_b2.c chop_rows_register, app build, bank 2 present): Off / On as Live Mode's */
static const char *const mon_names[2] = {"Off", "On"};

void mon_register(void *table)
{
    fw_register_list(table, P_MON, "Monitoring:", mon_names, 2, "monitoring");
}

/* Monitoring On? Off is the value 0 only: no entry or any other value is On. The defaults' place first (mon_on), then a
   scan of the store (mon_scan: a store the defaults did not build) */
static __attribute__((noinline)) int mon_scan(const uint8_t *e, unsigned n)
{
    unsigned i = 0;
    while (i < n && *(const uint16_t *)(e + 8u * i) != P_MON)
        i++;
    return i >= n || *(const int32_t *)(e + 8u * i + 4u) != 0;
}

static inline __attribute__((always_inline)) int mon_on(void)
{
    const uint8_t *e = *(const uint8_t *const *)(SETTINGS + 4);
    unsigned n = *(const uint16_t *)(SETTINGS + 0xa);    /* entries: 0 only with no count */
    if (n > MON_IDX && *(const uint16_t *)(e + 8u * MON_IDX) == P_MON)
        return *(const int32_t *)(e + 8u * MON_IDX + 4u) != 0;
    return !n || mon_scan(e, n);
}

/* chopmode_b2.c chop_rows_page, a page other than 1 (bank 2 live): Tools Main's rows (Headphone first, Theme last) get
   Monitoring and Clips Order (gridorder.c) after them; any other page is left as it is. Monitoring's row shows the state
   the readout uses (mon_on: 1 for any value but 0), so a hand-edited value (-1, 2, 7) reads On on both; a turn writes 0
   or 1 as before. Tools MIDI's (Global In first, Live Mode last) get PGM Out and PGM Ch (pgm.c, 2.12) */
void mon_rows(void *list)
{
    const uint32_t *l = (const uint32_t *)list;
    unsigned n = l[0];
    if (n && *(const uint16_t *)(l + 1) == ROW_HEADPHONE && *(const uint16_t *)(l + 1 + 3u * (n - 1u)) == ROW_THEME) {
        fw_row_add(list, P_MON, mon_on());
        gord_row(list);
    } else if (n && *(const uint16_t *)(l + 1) == ROW_GLOBAL_IN && *(const uint16_t *)(l + 1 + 3u * (n - 1u)) == ROW_LIVE) {
        pgm_rows(list);
    }
}

/* what mon_frame leaves to do: a span has ended, a turn on Tools, the first look, a store the defaults did not build (on:
   Monitoring's state, or -1: not looked up yet) */
static __attribute__((noinline)) void mon_look(struct mon *m, int on)
{
    uint8_t *bar = GUI_PTR;
    if (!bar)
        return;
    bar += GUI_BAR;
    if (on < 0)
        on = mon_on();
    if (!on) {                       /* Off: stock's box, redrawn once; the audio side stops looking */
        m->hot = MON_OFF;
        m->text[0] = 0;              /* On again: worked out on that frame */
        if (*(const vfn *const *)bar == mon_vt) {
            *(uint32_t *)bar = BAR_VT;
            bar[BAR_DIRTY] = 1;
        }
        return;
    }
    if (*(const vfn *const *)bar != mon_vt) {
        if (*(const uint32_t *)bar != BAR_VT)
            return;                  /* not the box this was written for: leave it alone */
        *(const vfn **)bar = mon_vt;
    }
    unsigned span = m->span;
    if (m->text[0] && span == m->seen)
        return;                      /* no span has ended since the last update */
    m->seen = (uint8_t)span;
    mac_watch();                     /* (macro.c: 4 times a second too) */
    text2 __attribute__((aligned(4))) t[6] = {0};   /* 0 behind the text, in .text too: two characters at a time */
    __asm__("" : "+m"(t));           /* three aligned words written, not the unaligned rest of them */
    unsigned hot = work_out(m, (char *)t);   /* a function of the text: a new colour comes with a new text */
    text2 *o = (text2 *)m->text;
    unsigned diff = 0;
    for (int i = 0; i < 5; i++) {
        diff |= o[i] ^ t[i];
        o[i] = t[i];
    }
    m->hot = (uint8_t)hot;
    if (diff)
        bar[BAR_DIRTY] = 1;
}

/* once a GUI frame, from wt_poll_b2 (j: the J3 block, never 0). Nothing to do is told first and without a stack frame
   (2.8): On, a text worked out and no span ended since; or Off, and that done (only mon_look writes MON_OFF). A text says
   the box is ours too: mon_look puts mon_vt on it before it works the first one out and clears the text when it takes
   mon_vt off, and nothing else writes the box's vtable once stock's constructor has */
void mon_frame(uint8_t *j)
{
    const uint8_t *s = SETTINGS;
    __asm__("" : "+r"(s));           /* one base for the entries and the count */
    const uint8_t *e = *(const uint8_t *const *)(s + 4);
    struct mon *m = (struct mon *)(j + J3_MON);
    unsigned n = *(const uint16_t *)(s + 0xa);
    int on = 1;                      /* no entry at all: On */
    if (n > MON_IDX && *(const uint16_t *)(e + 8u * MON_IDX) == P_MON)
        on = *(const int32_t *)(e + 8u * MON_IDX + 4u) != 0;
    else if (n)
        on = -1;
    if (on > 0 ? m->text[0] && m->span == m->seen : on == 0 && m->hot == MON_OFF)
        return;
    mon_look(m, on);
}

/* stock's draw, then on the overlay pass the readout, centred in the box: white, black over the fill; a figure above
   80 % red (palette 6), stock's darker red over the fill */
static void mon_draw(uint8_t *bar, const uint8_t *dc)
{
    fw_bar_draw(bar, dc);
    uint8_t *j = j3_block_b2();
    if (!dc[1] || !j)
        return;
    const struct mon *m = (const struct mon *)(j + J3_MON);
    const char *t = m->text;
    unsigned hot = m->hot;
    int red_fill = PALETTE[PAL_RED_FILL] == RED_FILL_ARGB ? PAL_RED_FILL : PAL_BLACK;
    int n = 0;
    while (n < 10 && t[n])
        n++;
    const int32_t *r = (const int32_t *)(bar + BAR_BOX);
    int32_t v = *(const int32_t *)(bar + BAR_VALUE), fill = r[0];
    if (v >= 0 && v <= 1099) {
        int32_t f = r[2] * v / 1000;
        fill += f < r[2] ? f : r[2];
    }
    int32_t x = r[0] + (r[2] - (n * CH_W - 1)) / 2, y = r[1] + (r[3] - CH_H) / 2;
    void *layer = *(void *const *)(dc + 4);
    for (int i = 0; i < n; i++, x += CH_W) {
        if (t[i] == ' ')
            hot >>= 1;               /* the R figure from here on */
        int on = hot & 1u ? PAL_RED : PAL_WHITE, under = hot & 1u ? red_fill : PAL_BLACK;
        unsigned c = (uint8_t)t[i] - 32u;
        if (c > 0x5fu)
            continue;
        const uint8_t *g = FONT + c * CH_H;
        const uint8_t *ls = (const uint8_t *)layer;
        uint8_t *buf = *(uint8_t *const *)ls;
        unsigned lw = *(const uint16_t *)(ls + 4), lh = *(const uint16_t *)(ls + 6);
        int fast = ls[8] == 5 && ls[9] == 1 && x >= 0 && (unsigned)x + CH_W <= lw;   /* stock's 8-bit surface, y up */
        for (int row = 0; row < CH_H; row++) {
            unsigned yy = (unsigned)(y + CH_H - 1 - row);
            if (fast) {
                if (yy >= lh)
                    continue;                /* set-pixel skips the row */
                uint8_t *p = buf + (lh - 1u - yy) * lw + (unsigned)x;
                for (uint32_t b = (uint32_t)(g[row] & (0xff00u >> CH_W)) << 24; b;) {   /* its set pixels only */
                    int col = __builtin_clz(b);
                    b &= ~(0x80000000u >> col);
                    p[col] = (uint8_t)(x + col < fill ? under : on);
                }
                continue;
            }
            for (int col = 0; col < CH_W; col++)
                if (g[row] & (0x80u >> col))
                    fw_pixel(layer, (unsigned)(x + col), yy, x + col < fill ? under : on);
        }
    }
}
