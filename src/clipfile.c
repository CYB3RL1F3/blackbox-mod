/*
 * CYBER2.8: one pad as a .clip file (saveload.h). Flash bank 2, leaf code: stock at fixed addresses, no bank-1 mod code.
 *
 * THE FILE: <cell row="0" column="0" layer="0" filename type> with the pad's <params>, <modsource>s and <slices> as a
 * project writes them, then one type="asset" cell per zone of a Multisample. Every value is written, CYBERBOX's
 * defaults too (fragxml.c). The pad's FX 3 and FX 4 sends, which a project keeps in the two FX cells (fx34.c), are
 * attributes of the pad's <cell>: fx3send, fx4send (none: 0). A WAV is only referred to, by its whole path (stock's FUN_08091614: a recording of project
 * Boot, ".\RC1.wav" in its preset.xml, is "Presets\Boot\RC1.wav" here), so the clip finds it from any project. A MOD
 * SEQ source and a ducker's pad stay numbers: they follow the project the clip is loaded in.
 *
 * WHERE IT WAITS: in stock's own load block (*(disk object + 0x2bc): a project's cells, used by project load, Pack and
 * Clean only), as stock's own loader fills it. saveload.c starts no save or load while one of those three waits or
 * runs; the other way round, cf_cancel keeps the disk task from starting one until the clip is out of the block.
 *
 * READ (disk task, the Wavetable's hold on; saveload.c has looked at the room), the streams served between two passes:
 * the XML, what kind of file it is (one pad and its zones, nothing else: a preset.xml is refused) and the names; then a
 * WAV looked for a pass (its folder is read through for each: 128 in one pass kept the card for 0.8 s); all there: the
 * XML once more, with the settings and the LIVE REC takes, which take lanes. With one WAV at most, all of it in one pass.
 * The pad is untouched until all of it is good.
 *
 * THE REPLACEMENT (GUI task, one step a frame, cf_frame):
 *   FADE   the pad's own mute (engine parameter 100, the Mixer's): its ramp takes 8 ms, also where a turn of Level jumps
 *          (Saturation) or does not reach silence (an LFO on Level). A sequence that hits the pad stays silent too.
 *          128 ms where the pad rings on after its mute, and emptied before that would click (steps of 0.05 to 0.09
 *          measured): Saturation (od.c's DC blocker, 10 Hz), a Resonance above 50 %
 *   CLOSE  note off, the old clip's takes let go of (or claim(), liverec_eng.c, would skip a new take on the same knob),
 *          the pad emptied as stock's PASTE does it. Then the disk task closes the old file: until it has, the source
 *          number the new WAV gets would still play the old one
 *   READ   the new cell, its WAV (or zones), its settings and MOD slots, as stock's PASTE posts them, the takes claimed
 *          (lr_state.loads, as after a project load). Then the disk task reads the WAV's start
 *   and the mute as it was, then the restart, if the old pad was sounding: Clip mode by a pad tap (stock's Launch Quant;
 *   transport stopped: armed); any other pad by a note at the next bar's own sample, from the audio task (cf_tick), or
 *   at once with the transport stopped. None for a Gate pad (nobody would let the note go), for a pad a playing
 *   sequence plays (its next note does it), and for a pad that does not wait for PLAY in the place of one that did.
 * "The disk task has done it": its queue of WAV work (engine + 0x7c48 read, + 0x7c4c written; it counts a command read
 * before it runs it) has passed the place it was written up to, and then one more pass of its loop has begun (SL_PASS).
 */
#include <stdint.h>
#include "saveload.h"
#include "liverec.h"
#include "stepmod.h"

#define FN(addr) ((addr) | 1u)
#define APP  ((uint8_t *)0x24020088u)
#define ENG  ((uint8_t *)0x2400a9c0u)
#define DISK ((uint8_t *)0x2401f508u)
#define KEY_TAG 0x080cfba4u
#define fw_memcpy ((void (*)(void *, const void *, uint32_t))FN(0x080c8d0c))
#define fw_get ((int (*)(const void *, int))FN(0x08093e9c))
#define fw_set ((void (*)(void *, int, int))FN(0x08093ecc))
#define fw_f_stat ((int (*)(const char *, void *))FN(0x0808724a))
#define fw_wdg ((void (*)(void *))FN(0x080469c4))              /* the disk task's watchdog stamp */
#define fw_mod_get ((int (*)(const void *, uint32_t, void *))FN(0x08094a30))
#define fw_slice_get ((int (*)(const void *, uint32_t, void *))FN(0x08093c9e))
#define fw_slices_copy ((void (*)(void *, const void *))FN(0x08093e16))
#define fw_slices_clear ((void (*)(void *))FN(0x08093c98))
#define fw_slice_add ((void (*)(void *, uint32_t))FN(0x08093cca))
#define fw_type_defaults ((void (*)(void *, const uint8_t *))FN(0x08093f20))
#define fw_cell_reset ((void (*)(void *, const uint8_t *))FN(0x08094a1c))
#define fw_cstr ((const char *(*)(const void *))FN(0x080460ba))
#define fw_empty ((int (*)(const void *))FN(0x08046070))
#define fw_str_set ((void (*)(void *, const char *))FN(0x0804607c))
#define fw_str_copy ((void (*)(void *, const void *))FN(0x0804609e))
#define fw_str_clear ((void (*)(void *))FN(0x08046034))
#define fw_abs ((void (*)(char *, void *, const char *))FN(0x08091614))   /* a name of this project -> its whole path */
#define fw_rel ((void (*)(char *, void *, const char *))FN(0x0809170c))   /* the reverse */
#define fw_doc ((void (*)(void *, int, int))FN(0x0804ac6c))    /* tinyxml2's document, 0x16c bytes */
#define fw_doc_end ((void (*)(void *))FN(0x080499d0))
#define fw_doc_read ((int (*)(const char *, void *, uint32_t, void *))FN(0x080971cc))
#define fw_child ((void *(*)(void *, const char *))FN(0x08049ea4))        /* the first child element (name 0: any) */
#define fw_next ((void *(*)(void *, const char *))FN(0x08049f10))
#define fw_attr ((void *(*)(void *, const char *))FN(0x0804a4c4))
#define fw_attr_int ((int (*)(void *, int *))FN(0x0804a03c))
#define fw_attr_str ((const char *(*)(void *, const char *, int))FN(0x0804a66c))
#define fw_cell_params ((void (*)(void *, void *))FN(0x08095910))
#define fw_pad_reset ((void (*)(uint8_t *, const void *))FN(0x0809dfa0))
#define fw_pad_cell ((uint8_t *(*)(uint8_t *, const void *))FN(0x08098d0c))
#define fw_pad_status ((uint8_t *(*)(uint8_t *, const void *))FN(0x0809a778))
#define fw_src_load ((void (*)(void *, uint32_t, const char *, int, int, void *))FN(0x0804c310))
#define fw_asset_load ((void (*)(uint8_t *, uint8_t *))FN(0x0809b044))
#define fw_pad_post ((void (*)(uint8_t *, int, int))FN(0x08099200))
#define fw_mods_post ((void (*)(uint8_t *, const void *))FN(0x0809a538))
#define fw_app_msg ((void (*)(uint8_t *, const void *))FN(0x080a1718))
#define fw_param ((void (*)(void *, uint32_t, int, int, int, int))FN(0x0804c59c))
#define fw_pad_clear ((void (*)(void *, uint32_t, int))FN(0x0804c664))   /* message 0x40: its voices stop, every parameter
                                                                            of it (the mute too) as at the start */
#define fw_note_on ((void (*)(void *, uint32_t, int, int, int))FN(0x0804c61c))
#define fw_note_off ((void (*)(void *, uint32_t, int, int, int))FN(0x0804c5d4))
#define fw_event ((int (*)(const void *, uint32_t, void *))FN(0x08063d08))              /* a sequence's note i */
#define fw_tick_sample ((void (*)(int64_t *, const void *, const int64_t *))FN(0x0804d798))   /* a tick's sample */
#define fw_post ((void (*)(const uint8_t *, const void *))FN(0x080518dc))               /* onto the block's messages */

#define WDG ((void *)0x2400a584u)
#define AUDIO_BLOCKS (*(volatile uint32_t *)0x2400a58cu)
#define RCC_AHB4ENR (*(volatile uint32_t *)0x580244e0u)
#define BKPRAMEN (1u << 28)
#define DMB() __asm__ volatile("dmb" ::: "memory")

/* the disk object: the load block, the read buffer, its command queue (seq index, 16 slots of 0x10, the kind at + 4) */
#define LOAD_BLOCK (*(uint8_t *const *)(DISK + 0x2bc))
#define READ_BUF (*(void *const *)(DISK + 0x2b0))
#define READ_SIZE (*(const uint32_t *)(DISK + 0x2b4))
#define CMD_RD (*(const volatile uint32_t *)(DISK + 0x120))
#define CMD_WR (*(const volatile uint32_t *)(DISK + 0x124))
#define CMD_KIND(i) (*(const volatile uint8_t *)(DISK + 0x24 + ((i) & 15u) * 0x10u))
#define CMD_LOAD 0x22u
/* the streamer's queue of WAV work (the same object as ENG) */
#define WORK_RD (*(const volatile uint32_t *)(ENG + 0x7c48))
#define WORK_WR (*(const volatile uint32_t *)(ENG + 0x7c4c))

/* names in stock's flash (savexml.inc) */
#define STR(a) ((const char *)(a))
#define S_DOCUMENT STR(0x080ceb50)
#define S_SESSION STR(0x080cf1b4)
#define S_CELL STR(0x080cf204)
#define S_ROW STR(0x080cf11c)
#define S_COLUMN STR(0x080cf120)
#define S_LAYER STR(0x080cf128)
#define S_FILENAME STR(0x080cf1cc)
#define S_SLICES STR(0x080cf1f4)
#define S_SLICE STR(0x080cb1cc)
#define S_POS STR(0x080cbde0)
#define S_TYPE STR(0x080cc1b0)

/* a pad's cell: the settings store {entries + 4, type + 8, count + 0xa, cap + 0xc}, the MOD slots {+ 0x10, count + 0x14,
   12 bytes each}, the WAV's name + 0x18, its frames, the slices + 0x28. A zone: the store, the name + 0x10, 12 bytes */
#define T_SAMPLE 3u
#define T_EMPTY 0x4cu       /* "samtempl": an empty pad, an Oscillator, a Wavetable */
#define T_ASSET 1u
#define CELL_NAME 0x18
#define CELL_SLICES 0x28
#define N_ASSETS 0x240
#define ASSET_NAME 0x10
#define BLOCK_ASSET(d, i) ((d) + 0x1838 + (i) * 0x28)
#define APP_ASSET(i) (APP + 0x3078 + (i) * 0x28)
#define APP_CHANGED 0x8cc4  /* app: the project has changes */
#define P_RES 0x11          /* Resonance, 0..1000 */
#define P_SATUR 0xdb        /* Saturation */
#define P_OUT 0x95          /* Output: Out1..3, then their L and R alone */
#define OUT_LAST 8u
#define P_LAUNCH 0x93       /* Launch Mode: 0 Trigger, 1 Gate, 2 Toggle */
#define GATE 1
#define P_CELLMODE 0x8b     /* 0 Sample, 1 Clip, 2 Slicer, 3 Granular */
#define P_LOOPS 0x8e        /* a Slicer's Loop */
#define P_MULTI 0xea
#define P_OSC 0x13d
#define P_WT 0x18b
#define P_ZROW 0xe8         /* a zone's pad */
#define P_ZCOL 0xe9
#define APP_FX34(k) (APP + 0x2fc0 + (3u + (k)) * 0x18u)     /* the FX cells of FX 3 and FX 4: every pad's send to them */
#define SEND_MAX 1000
#define ENG_MUTE 100        /* the engine's mute of a pad (the app's message 0x44 sets it) */

#define CF_FADE 7u          /* audio blocks: the mute's own ramp takes 3 (8 ms), a time-stretched Clip's last grain 6 */
#define CF_FADE_RING 48u    /* ... and what rings behind the mute: Saturation's DC blocker -70 dB, a filter at full Resonance -45 dB */
#define PATH_MAX 256

enum { P_IDLE, P_BEGIN, P_FADE, P_CLOSE, P_READ };
struct cf {                                     /* in the SL_CLIP part of the state (zeroed when it is taken) */
    volatile uint8_t phase;
    volatile uint8_t full;                      /* the load block holds a clip (cf_snap's or cf_read's) */
    uint8_t id;                                 /* row << 4 | col */
    uint8_t play, muted, gate;                  /* the old pad's: it sounded, it was muted, Gate */
    uint8_t armed;                              /* ... launched while the transport stands: silent until PLAY */
    uint8_t passed;
    uint32_t t0;                                /* AUDIO_BLOCKS at the fade's end */
    uint32_t upto, pass;                        /* the wait for the disk task: WORK_WR, then SL_PASS, as they were */
    uint32_t zones;                             /* the clip's zones */
    volatile uint32_t bars;                     /* SL_BARS: bit row * 4 + col: a note is due at the next bar */
    uint32_t src[16];                           /* ... if the pad still holds this source */
    int32_t send[2];                            /* the clip's FX 3 / FX 4 sends, with the load block (full) */
};
_Static_assert(__builtin_offsetof(struct cf, bars) == SL_BARS - SL_CLIP, "saveload.h: SL_BARS");
_Static_assert(sizeof(struct cf) <= SL_PASS - SL_CLIP, "struct cf outgrew its place (saveload.h)");
struct key {
    uint32_t tag;
    uint16_t pad, _r;
};
struct mod {
    int32_t amount;
    uint16_t src, dest;
    int16_t slot;
    uint16_t _p;
};

int eqx_cell_b2(void *cell, uint8_t *store);   /* eqx.c: the loader's MOD slots and slice Directions of a <cell> */
uint8_t *j3_block_b2(void);
unsigned fx34_send_id(unsigned q);             /* fx34.c */
void fx34_send_set(unsigned q, unsigned fx4, int v);
static const char send_name[2][8] = {"fx3send", "fx4send"};

static struct cf *cf_of(int take)
{
    uint8_t *s = sl_state(take);
    return s ? (struct cf *)(s + SL_CLIP) : 0;
}
static uint32_t eng_id(unsigned id) { return (id >> 4) << 8 | (id & 15u); }
static unsigned bit_of(unsigned id) { return (id >> 4 & 3u) * 4u + (id & 3u); }
static int send34(unsigned id, unsigned k) { return fw_get(APP_FX34(k), (int)fx34_send_id(bit_of(id))); }
static int multi(const uint8_t *cell) { return fw_get(cell, P_CELLMODE) == 0 && fw_get(cell, P_MULTI) != 0; }
/* nothing on it: no WAV, no Oscillator, no Wavetable (the record page's modes too) */
static int empty_pad(const uint8_t *cell)
{
    return cell[8] == T_SAMPLE ? 0 : cell[8] != T_EMPTY || (!fw_get(cell, P_OSC) && !fw_get(cell, P_WT));
}

/* the lanes a read took: claimed by the cell slots that name them, the others freed (liverec_eng.c claim(), next frame). The
   count is the disk task's, at a project load's end: both would claim */
static void lanes_settle(void)
{
    struct lr_state *lr = lr_state();
    if (lr)
        __atomic_fetch_add(&lr->loads, 1u, __ATOMIC_SEQ_CST);
}
static const uint8_t *clock_of(void) { return *(const uint8_t *const *)(ENG + 0x9a74); }
static int playing(void) { return clock_of()[0x38]; }
/* a tap launches it on the transport's grid: a Clip, a looping Slicer */
static int launched(const uint8_t *cell)
{
    int mode = fw_get(cell, P_CELLMODE);
    return mode == 1 || (mode == 2 && fw_get(cell, P_LOOPS));
}

/* ---- the load block's pad 1 and zones */
static void block_reset(uint8_t *d)
{
    const uint8_t none = T_EMPTY, asset = T_ASSET;
    fw_str_clear(d + CELL_NAME);
    *(uint32_t *)(d + 0x20) = *(uint32_t *)(d + 0x24) = 0;
    fw_slices_clear(d + CELL_SLICES);
    fw_cell_reset(d, &none);
    for (int i = 0; i < N_ASSETS; i++) {
        uint8_t *a = BLOCK_ASSET(d, i);
        if (fw_empty(a + ASSET_NAME))
            continue;
        fw_type_defaults(a, &asset);
        fw_str_clear(a + ASSET_NAME);
        *(uint32_t *)(a + 0x18) = *(uint32_t *)(a + 0x1c) = 0;
        *(uint32_t *)(a + 0x20) = 0xffff;
    }
}
static void store_copy(uint8_t *to, const uint8_t *from)
{
    uint32_t n = *(const uint16_t *)(from + 0xa), cap = *(const uint16_t *)(to + 0xc);
    n = n > cap ? cap : n;
    fw_memcpy(*(void **)(to + 4), *(void *const *)(from + 4), n * 8u);
    to[8] = from[8];
    *(uint16_t *)(to + 0xa) = (uint16_t)n;
}
static void cell_copy(uint8_t *to, const uint8_t *from)       /* as stock's PASTE, field by field */
{
    store_copy(to, from);
    *(uint16_t *)(to + 0x14) = 0;
    if (*(void **)(to + 0x10) && *(void *const *)(from + 0x10)) {
        uint16_t n = *(const uint16_t *)(from + 0x14);
        fw_memcpy(*(void **)(to + 0x10), *(void *const *)(from + 0x10), n * 12u);
        *(uint16_t *)(to + 0x14) = n;
    }
    fw_str_copy(to + CELL_NAME, from + CELL_NAME);
    *(uint32_t *)(to + 0x20) = *(const uint32_t *)(from + 0x20);
    *(uint32_t *)(to + 0x24) = *(const uint32_t *)(from + 0x24);
    fw_slices_copy(to + CELL_SLICES, from + CELL_SLICES);
}
static void asset_copy(uint8_t *to, const uint8_t *from, int row, int col)
{
    store_copy(to, from);
    fw_str_copy(to + ASSET_NAME, from + ASSET_NAME);
    *(uint32_t *)(to + 0x18) = *(const uint32_t *)(from + 0x18);
    *(uint32_t *)(to + 0x1c) = *(const uint32_t *)(from + 0x1c);
    *(uint32_t *)(to + 0x20) = *(const uint32_t *)(from + 0x20);
    fw_set(to, P_ZROW, row);
    fw_set(to, P_ZCOL, col);
}
static void path_fix(uint8_t *str, void (*fix)(char *, void *, const char *))
{
    char p[PATH_MAX];
    if (fw_empty(str))
        return;
    fix(p, DISK, fw_cstr(str));
    fw_str_set(str, p);
}

/* a zone slot of the project: none, or a zone of pad (row, col) */
static int slot_free(const uint8_t *a) { return fw_empty(a + ASSET_NAME); }
static int slot_of(const uint8_t *a, int row, int col)
{
    return !slot_free(a) && fw_get(a, P_ZROW) == row && fw_get(a, P_ZCOL) == col;
}

/* ---- SAVE */
int cf_snap(unsigned id)
{
    struct cf *c = cf_of(1);
    uint8_t *d = LOAD_BLOCK;
    if (!c || !d)
        return SL_E_ROOM;
    if (id & ~0x33u)
        return SL_E_BAD;
    if (c->phase != P_IDLE)
        return SL_E_BUSY;
    struct key key = {KEY_TAG, (uint16_t)id, 0};
    const uint8_t *cell = fw_pad_cell(APP, &key);
    if (empty_pad(cell))
        return SL_E_BAD;
    c->full = 1;
    block_reset(d);
    cell_copy(d, cell);
    path_fix(d + CELL_NAME, fw_abs);
    for (unsigned k = 0; k < 2u; k++)
        c->send[k] = send34(id, k);
    unsigned n = 0;
    if (multi(cell))
        for (int i = 0; i < N_ASSETS; i++)
            if (slot_of(APP_ASSET(i), (int)(id >> 4), (int)(id & 15u))) {
                uint8_t *a = BLOCK_ASSET(d, n);
                asset_copy(a, APP_ASSET(i), 0, 0);
                path_fix(a + ASSET_NAME, fw_abs);
                n++;
            }
    c->zones = n;
    return SL_OK;
}

void cf_write(void *prn)
{
    struct cf *c = cf_of(0);
    uint8_t *d = LOAD_BLOCK;
    if (!c || !d || !c->full)
        return;
    fx_open(prn, S_CELL);
    fx_int(prn, S_ROW, 0);
    fx_int(prn, S_COLUMN, 0);
    fx_int(prn, S_LAYER, 0);
    fx_str(prn, S_FILENAME, fw_cstr(d + CELL_NAME));
    for (unsigned k = 0; k < 2u; k++)
        fx_int(prn, send_name[k], c->send[k]);
    fx_params(prn, d);
    fx_mods(prn, d);
    fx_open(prn, S_SLICES);
    uint32_t pos;
    for (uint32_t i = 0; fw_slice_get(d + CELL_SLICES, i, &pos); i++) {
        fx_open(prn, S_SLICE);
        fx_int(prn, S_POS, (int32_t)pos);
        fx_close(prn);
    }
    fx_close(prn);
    fx_close(prn);
    for (unsigned i = 0; i < c->zones; i++) {
        uint8_t *a = BLOCK_ASSET(d, i);
        fx_open(prn, S_CELL);
        fx_int(prn, S_ROW, (int32_t)i);
        fx_str(prn, S_FILENAME, fw_cstr(a + ASSET_NAME));
        fx_params(prn, a);
        fx_close(prn);
    }
    c->full = 0;
}

/* ---- LOAD, the disk task's part */
static int str_is(const char *s, const char *t)
{
    while (*s && *s == *t)
        s++, t++;
    return *s == *t;
}
/* is WAV n there? The first that is not: its name; all of them counted in r->more */
static int look(const char *n, struct sl_res *r)
{
    fw_wdg(WDG);
    int f = fw_f_stat(n, 0);
    if (!f)
        return SL_OK;
    if (f < 4 || f > 6)                         /* not "no file", "no path", "bad name": the card itself */
        return SL_E_CARD;
    if (!r->more++) {
        unsigned i = 0;
        for (; n[i] && i < sizeof r->name - 1; i++)
            r->name[i] = n[i];
        r->name[i] = 0;
    }
    return SL_OK;
}
/* all: the WAVs are there, the whole of it; else what the file is, and the names */
static int read_doc(void *doc, uint8_t *d, struct cf *c, int all)
{
    void *s = fw_child(doc, S_DOCUMENT), *pad, *e;
    s = s ? fw_child(s, S_SESSION) : 0;
    pad = s ? fw_child(s, 0) : 0;
    if (!pad)
        return SL_E_BAD;
    unsigned n = 0, i = 0;
    for (e = pad; e; e = fw_next(e, 0)) {       /* one pad, then only zones: anything else is another kind of file */
        const char *t = fw_attr_str(e, S_TYPE, 0);
        if (e != fw_child(s, S_CELL) && e == pad)
            return SL_E_BAD;
        if (!t || (e == pad ? !str_is(t, "sample") && !str_is(t, "samtempl") : !str_is(t, "asset")))
            return SL_E_BAD;
        if (e != pad && n++ >= N_ASSETS)
            return SL_E_BAD;
    }
    void *layer = fw_attr(pad, S_LAYER);
    int v = -1;
    if (!layer || fw_attr_int(layer, &v) == 1 || v)
        return SL_E_BAD;
    fw_cell_params(pad, d);
    if ((unsigned)fw_get(d, P_OUT) > OUT_LAST)
        return SL_E_BAD;                        /* stock looks it up in a table of 9 on the audio task */
    const char *name = fw_attr_str(pad, S_FILENAME, 0);
    fw_str_set(d + CELL_NAME, name ? name : "");
    int zoned = multi(d);
    if (empty_pad(d) || (d[8] == T_SAMPLE && fw_empty(d + CELL_NAME) && !(zoned && n)))
        return SL_E_BAD;
    if (!zoned)
        n = 0;                                  /* zones a pad out of Multisample mode does not have */
    for (e = fw_next(pad, 0); e && i < n; e = fw_next(e, 0), i++) {
        uint8_t *a = BLOCK_ASSET(d, i);
        if (!(name = fw_attr_str(e, S_FILENAME, 0)) || !name[0])
            return SL_E_BAD;
        fw_wdg(WDG);
        if (all)
            fw_cell_params(e, a);
        fw_str_set(a + ASSET_NAME, name);
    }
    c->zones = n;
    if (!all)
        return SL_OK;
    for (unsigned k = 0; k < 2u; k++) {
        void *a = fw_attr(pad, send_name[k]);
        if (!a || fw_attr_int(a, &v) == 1 || v < 0)
            v = 0;
        c->send[k] = v > SEND_MAX ? SEND_MAX : v;
    }
    e = fw_child(pad, S_SLICES);
    for (e = e ? fw_child(e, S_SLICE) : 0; e; e = fw_next(e, S_SLICE)) {
        void *a = fw_attr(e, S_POS);
        if (a && fw_attr_int(a, &v) != 1)
            fw_slice_add(d + CELL_SLICES, (uint32_t)v);
    }
    eqx_cell_b2(pad, d);                        /* last: a LIVE REC take takes a lane here */
    return SL_OK;
}
/* pass 0: the file and its names; 1 .. n: a WAV each; then the whole file */
int cf_read(const char *path, struct sl_res *r, uint16_t *pass)
{
    struct cf *c = cf_of(0);
    uint8_t *d = LOAD_BLOCK;
    if (!c || !d || c->phase != P_IDLE)
        return SL_E_BUSY;
    for (;;) {
        unsigned k = *pass, n = !k ? 0 : c->zones ? c->zones : !fw_empty(d + CELL_NAME);
        int st;
        if (k && k <= n)
            st = look(fw_cstr(c->zones ? BLOCK_ASSET(d, k - 1u) + ASSET_NAME : d + CELL_NAME), r);
        else if (r->more) {
            r->more--;                          /* how many others */
            st = SL_E_WAV;
        } else {
            uint32_t doc[0x16c / 4 + 1];
            c->full = 1;
            block_reset(d);
            fw_doc(doc, 1, 0);
            st = fw_doc_read(path, READ_BUF, READ_SIZE, doc) ? read_doc(doc, d, c, k != 0) : k ? SL_E_CARD : SL_E_BAD;
            fw_doc_end(doc);
        }
        if (st != SL_OK || k > n) {
            if (st != SL_OK)
                c->full = 0;
            if (st != SL_E_WAV)
                r->more = 0;
            return st;
        }
        *pass = (uint16_t)(k + 1u);
        if (c->zones > 1u)
            return SL_WAIT;
    }
}

/* ---- LOAD, the GUI task's part */
/* a playing sequence plays the pad: PADS notes on it, or KEYS notes with the pad as its Play Pad, in the pattern it
   plays or has queued. The clock slots as liverec_eng.c clk_seq reads them (backup SRAM: their pointer is followed only
   while what it points at says it is that cell's sequence) */
#define CLK_MAGIC (*(const volatile uint32_t *)0x38800700u)
#define CLK_SEQ(i) (*(uint8_t *const volatile *)(0x38800708u + (i) * 16u))
#define SEQ_PAD 0xcac       /* the pad KEYS notes play, 0..15 (stock's note sender FUN_0805cef4; + 0x1c is its own cell) */
static int seq_plays(unsigned id)
{
    uint8_t *j = j3_block_b2();
    if (!(RCC_AHB4ENR & BKPRAMEN) || CLK_MAGIC != 0x53514332u || !j)
        return 0;
    uint32_t mods = ((const struct stepmod *)(j + J3_STEPMOD))->mask;
    for (unsigned i = 0; i < 16u; i++) {
        const uint8_t *q = CLK_SEQ(i);
        if (!q || *(const uint32_t *)(q + 0x18) != (0x10000u | (i >> 2) << 8 | (i & 3u)) || !(q[0x58] && q[0x30] && !q[0x60]) ||
            (mods >> i & 1u))
            continue;
        for (unsigned w = 0xc20; w <= 0xc24; w += 4) {
            const uint8_t *pat = *(const uint8_t *const *)(q + w);
            uint32_t sub = pat ? (uint32_t)(pat - (q + 0x320)) / 0x48u : 4u;
            if (sub > 3u)
                continue;
            /* the app's own pattern: the engine's list is the audio task's */
            const uint8_t *cell = APP + 0x1c00 + (i >> 2) * 0x370u + (i & 3u) * 0xb0u + sub * 0x2cu;
            uint32_t ev[6];
            int mode = fw_get(APP + 0x1c00 + (i >> 2) * 0x370u + (i & 3u) * 0xb0u, 0xb7);
            for (uint32_t k = 0; fw_event(cell + 0x18, k, ev); k++) {
                if (mode == 1 && *(const uint32_t *)(q + SEQ_PAD) == bit_of(id))
                    return 1;
                if (mode == 0 && (ev[0] >> 16 & 0x1f0u) == 0x100u && (ev[0] >> 16 & 15u) == bit_of(id))
                    return 1;
            }
        }
    }
    return 0;
}

static void wait_disk(struct cf *c)
{
    c->upto = WORK_WR;
    c->passed = 0;
}
static int disk_done(struct cf *c)
{
    if ((int32_t)(WORK_RD - c->upto) < 0)
        return 0;
    uint32_t pass = *(const volatile uint32_t *)((const uint8_t *)c - SL_CLIP + SL_PASS);
    if (!c->passed) {
        c->passed = 1;
        c->pass = pass;
        return 0;
    }
    return pass != c->pass;
}
static void mute_send(unsigned id, int on)          /* the app's own: the engine's parameter and the pad's flag */
{
    struct { uint16_t kind, _a; uint32_t tag; uint16_t pad, _b; uint32_t v, w, x; } m = {0x44, 0, KEY_TAG, (uint16_t)id, 0, !on, 0, 0};
    fw_app_msg(APP, &m);
}
static int project_waits(void)
{
    for (uint32_t r = CMD_RD, w = CMD_WR; r != w && w - r <= 16u; r++)
        if (CMD_KIND(r) == CMD_LOAD)
            return 1;
    return 0;
}
static int drop(struct cf *c, int how)
{
    c->full = 0;
    DMB();
    c->phase = P_IDLE;
    lanes_settle();
    return how;
}

int cf_begin(unsigned id)
{
    struct cf *c = cf_of(0);
    uint8_t *d = LOAD_BLOCK;
    if (!c || !d || c->phase != P_IDLE)
        return SL_E_BUSY;
    c->phase = P_BEGIN;                         /* first, then the look (cf_cancel does the reverse) */
    DMB();
    if (!c->full)
        return drop(c, SL_E_BUSY);              /* a project load took the block meanwhile */
    if ((id & ~0x33u) || project_waits())
        return drop(c, (id & ~0x33u) ? SL_E_BAD : SL_E_BUSY);
    int row = (int)(id >> 4), col = (int)(id & 15u);
    if (c->zones) {
        unsigned n = 0;
        for (int i = 0; i < N_ASSETS && n < c->zones; i++)
            n += slot_free(APP_ASSET(i)) || slot_of(APP_ASSET(i), row, col);
        if (n < c->zones)
            return drop(c, SL_E_ZONES);
    }
    struct key key = {KEY_TAG, (uint16_t)id, 0};
    const uint8_t *cell = fw_pad_cell(APP, &key), *st = fw_pad_status(APP, &key);
    c->id = (uint8_t)id;
    c->play = st[8];
    c->muted = st[0xd];
    c->gate = fw_get(cell, P_LAUNCH) == GATE;
    c->armed = !playing() && launched(cell);
    __atomic_fetch_and(&c->bars, ~(1u << bit_of(id)), __ATOMIC_SEQ_CST);
    c->t0 = AUDIO_BLOCKS;
    if (!empty_pad(cell)) {
        struct mod m;
        int ring = fw_get(cell, P_SATUR) || fw_get(cell, P_RES) > 500;
        for (uint32_t i = 0; fw_mod_get(cell, i, &m); i++)
            ring |= m.dest == P_SATUR || m.dest == P_RES;
        c->t0 += ring ? CF_FADE_RING : CF_FADE;
        fw_param(ENG, eng_id(id), ENG_MUTE, 1, 0, 0);
    }
    c->phase = P_FADE;
    return SL_WAIT;
}

static void take_out(struct cf *c, const struct key *key)
{
    unsigned id = c->id;
    const uint8_t *cell = fw_pad_cell(APP, key);
    fw_note_off(ENG, eng_id(id), 0, 0, 0);
    /* the voices stop in the block after this message and would sound in it: it lifts the mute. So the mute again, right
       behind it, and behind the pad reset's own (no voice is left then) */
    fw_pad_clear(ENG, eng_id(id), 0);
    fw_param(ENG, eng_id(id), ENG_MUTE, 1, 0, 0);
    struct mod m;
    for (uint32_t i = 0; fw_mod_get(cell, i, &m); i++)
        if ((LR_IS_SRC(m.src) || LR_IS_PEND(m.src)) && (unsigned)m.slot < 3u)
            lr_unsoft(LR_OWN_PAD(bit_of(id)), m.dest, (unsigned)m.slot);
    fw_pad_reset(APP, key);
    fw_param(ENG, eng_id(id), ENG_MUTE, 1, 0, 0);
}
static void put_in(struct cf *c, const struct key *key, uint8_t *d)
{
    unsigned id = c->id;
    int row = (int)(id >> 4), col = (int)(id & 15u);
    uint8_t *cell = fw_pad_cell(APP, key), *st = fw_pad_status(APP, key);
    cell_copy(cell, d);
    path_fix(cell + CELL_NAME, fw_rel);
    if (multi(cell)) {
        unsigned k = 0;
        for (unsigned i = 0; i < c->zones; i++) {
            while (k < N_ASSETS && !slot_free(APP_ASSET(k)))
                k++;
            if (k == N_ASSETS)
                break;                          /* (cf_begin counted them) */
            uint8_t *a = APP_ASSET(k);
            asset_copy(a, BLOCK_ASSET(d, i), row, col);
            path_fix(a + ASSET_NAME, fw_rel);
            fw_asset_load(APP, a);
        }
    } else if (!fw_empty(cell + CELL_NAME))
        fw_src_load(ENG, eng_id(id), fw_cstr(d + CELL_NAME), 1, 1, st);
    for (unsigned k = 0; k < 2u; k++)
        if (send34(id, k) != c->send[k])
            fx34_send_set(bit_of(id), k, c->send[k]);
    lanes_settle();
    c->full = 0;                                /* out of the load block */
    fw_pad_post(APP, row, col);
    fw_mods_post(APP, key);
    APP[APP_CHANGED] = 1;
}
static void restart(struct cf *c, const struct key *key)
{
    unsigned id = c->id;
    const uint8_t *cell = fw_pad_cell(APP, key), *st = fw_pad_status(APP, key);
    if (!c->play || c->gate || st[8] || fw_get(cell, P_LAUNCH) == GATE || seq_plays(id))
        return;
    if (c->armed && !launched(cell))
        return;                                 /* the old one was waiting for PLAY: no sound before it either */
    if (fw_get(cell, P_CELLMODE) == 1 || !playing()) {
        fw_note_on(ENG, eng_id(id), 0, 0, 0);   /* a pad tap */
        return;
    }
    c->src[bit_of(id)] = *(const uint32_t *)st;
    DMB();
    __atomic_fetch_or(&c->bars, 1u << bit_of(id), __ATOMIC_SEQ_CST);
}

int cf_frame(void)
{
    struct cf *c = cf_of(0);
    if (!c || c->phase == P_IDLE)
        return SL_OK;
    struct key key = {KEY_TAG, c->id, 0};
    if (project_waits()) {                      /* every pad goes (stock has emptied them already) */
        fw_param(ENG, eng_id(c->id), ENG_MUTE, 0, 0, 0);
        return drop(c, SL_E_BUSY);
    }
    if (c->phase == P_FADE) {
        if ((int32_t)(AUDIO_BLOCKS - c->t0) < 0)
            return SL_WAIT;
        take_out(c, &key);
        wait_disk(c);
        c->phase = P_CLOSE;
        return SL_WAIT;
    }
    if (!disk_done(c))
        return SL_WAIT;
    if (c->phase == P_CLOSE) {
        if (!empty_pad(fw_pad_cell(APP, &key))) {
            mute_send(c->id, c->muted);
            return drop(c, SL_E_BUSY);          /* something else was put on it meanwhile */
        }
        put_in(c, &key, LOAD_BLOCK);
        wait_disk(c);
        c->phase = P_READ;
        return SL_WAIT;
    }
    mute_send(c->id, c->muted);                 /* only now: the old pad's voices are gone */
    restart(c, &key);
    c->phase = P_IDLE;
    return SL_OK;
}

int cf_waiting(unsigned id)
{
    struct cf *c = cf_of(0);
    return c && !(id & ~0x33u) && ((c->phase != P_IDLE && c->id == id) || (c->bars >> bit_of(id) & 1u));
}

/* disk task. A project load takes the pads and the bars that wait; Pack and Clean wait until the clip is out of the load
   block (a clip read but not begun goes: cf_begin then refuses) */
int cf_cancel(void)
{
    struct cf *c = cf_of(0);
    if (!c)
        return 0;
    if (project_waits())
        c->bars = 0;
    if (c->phase == P_IDLE) {
        unsigned was = c->full;
        c->full = 0;
        DMB();
        if (c->phase == P_IDLE) {
            if (was)
                lanes_settle();
            return 0;
        }
    }
    return project_waits() || c->full;
}

/* audio task, once a block while a bar is waited for (seqsrc.c seqsrc_tick, before the engine's control tick): the note
   goes onto this block's messages at the bar's own sample */
void cf_tick(const uint8_t *engine, uint8_t *sl)
{
    struct cf *c = (struct cf *)(sl + SL_CLIP);
    uint32_t due = c->bars;
    if (!engine[0x38]) {                        /* stopped: what waited for a bar goes with it */
        __atomic_fetch_and(&c->bars, ~due, __ATOMIC_SEQ_CST);
        return;
    }
    int64_t now = *(const int64_t *)(engine + 0x30), at;
    /* the first bar from this block's start on (`now`, to the nearest tick) */
    int64_t bar = now < 0 ? 0 : (int64_t)(((uint32_t)now + LR_BAR_TICKS - 1u) / LR_BAR_TICKS * LR_BAR_TICKS);
    fw_tick_sample(&at, engine + 8, &bar);
    at -= *(const int64_t *)engine;
    if (at < 0 || at >= 128)
        return;
    for (uint32_t m = due; m; m &= m - 1u) {
        unsigned p = (unsigned)__builtin_ctz(m), id = (p >> 2) << 4 | (p & 3u);
        const uint8_t *st = APP + 0x8a88 + (p >> 2) * 0x78u + (p & 3u) * 0x18u;
        if (*(const uint32_t *)st != c->src[p] || st[8])
            continue;                           /* something else on the pad, or a finger was first */
        struct { uint8_t kind, _r[3]; uint32_t at, id, note, vel; uint16_t one, z; } n = {0x42, {0, 0, 0}, (uint32_t)at, eng_id(id), 0, 0, 1, 0};
        fw_post(engine, &n);
    }
    __atomic_fetch_and(&c->bars, ~due, __ATOMIC_SEQ_CST);
}
