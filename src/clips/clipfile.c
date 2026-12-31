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
#include "clips/clipfile.h"
#include "stepmod/stepmod.h"

const char clip_send_name[2][8] = {"fx3send", "fx4send"};

struct cf *cf_of(int take)
{
    uint8_t *s = sl_state(take);
    return s ? (struct cf *)(s + SL_CLIP) : 0;
}
int clip_send(unsigned id, unsigned k) { return fw_get(APP_FX34(k), (int)fx34_send_id(bit_of(id))); }
int clip_multi(const uint8_t *cell) { return fw_get(cell, P_CELLMODE) == 0 && fw_get(cell, P_MULTI) != 0; }
/* nothing on it: no WAV, no Oscillator, no Wavetable (the record page's modes too) */
int clip_empty(const uint8_t *cell)
{
    return cell[8] == T_SAMPLE ? 0 : cell[8] != T_EMPTY || (!fw_get(cell, P_OSC) && !fw_get(cell, P_WT));
}

/* the lanes a read took: claimed by the cell slots that name them, the others freed (liverec_eng.c claim(), next frame). The
   count is the disk task's, at a project load's end: both would claim */
void clip_lanes(void)
{
    struct lr_state *lr = lr_state();
    if (lr)
        __atomic_fetch_add(&lr->loads, 1u, __ATOMIC_SEQ_CST);
}
static const uint8_t *clock_of(void) { return *(const uint8_t *const *)(ENG + 0x9a74); }
int clip_playing(void) { return clock_of()[0x38]; }
/* a tap launches it on the transport's grid: a Clip, a looping Slicer */
int clip_launched(const uint8_t *cell)
{
    int mode = fw_get(cell, P_CELLMODE);
    return mode == 1 || (mode == 2 && fw_get(cell, P_LOOPS));
}

/* ---- the load block's pads and zones */
void clip_reset(uint8_t *cell)
{
    const uint8_t none = T_EMPTY;
    fw_str_clear(cell + CELL_NAME);
    *(uint32_t *)(cell + 0x20) = *(uint32_t *)(cell + 0x24) = 0;
    fw_slices_clear(cell + CELL_SLICES);
    fw_cell_reset(cell, &none);
}
void clip_zones_reset(uint8_t *d)
{
    const uint8_t asset = T_ASSET;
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
void clip_cell_copy(uint8_t *to, const uint8_t *from)       /* as stock's PASTE, field by field */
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
void clip_zone_copy(uint8_t *to, const uint8_t *from, int row, int col)
{
    store_copy(to, from);
    fw_str_copy(to + ASSET_NAME, from + ASSET_NAME);
    *(uint32_t *)(to + 0x18) = *(const uint32_t *)(from + 0x18);
    *(uint32_t *)(to + 0x1c) = *(const uint32_t *)(from + 0x1c);
    *(uint32_t *)(to + 0x20) = *(const uint32_t *)(from + 0x20);
    fw_set(to, P_ZROW, row);
    fw_set(to, P_ZCOL, col);
}
void clip_path(uint8_t *str, void (*fix)(char *, void *, const char *))
{
    char p[PATH_MAX];
    if (fw_empty(str))
        return;
    fix(p, DISK, fw_cstr(str));
    fw_str_set(str, p);
}

/* a zone slot of the project: none, or a zone of pad (row, col) */
int clip_slot_free(const uint8_t *a) { return fw_empty(a + ASSET_NAME); }
int clip_slot_of(const uint8_t *a, int row, int col)
{
    return !clip_slot_free(a) && fw_get(a, P_ZROW) == row && fw_get(a, P_ZCOL) == col;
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
    if (c->phase != P_IDLE || cg_in_block())
        return SL_E_BUSY;
    struct key key = {KEY_TAG, (uint16_t)id, 0};
    const uint8_t *cell = fw_pad_cell(APP, &key);
    if (clip_empty(cell))
        return SL_E_BAD;
    c->full = 1;
    clip_reset(d);
    clip_zones_reset(d);
    clip_cell_copy(d, cell);
    clip_path(d + CELL_NAME, fw_abs);
    for (unsigned k = 0; k < 2u; k++)
        c->send[k] = clip_send(id, k);
    unsigned n = 0;
    if (clip_multi(cell))
        for (int i = 0; i < N_ASSETS; i++)
            if (clip_slot_of(APP_ASSET(i), (int)(id >> 4), (int)(id & 15u))) {
                uint8_t *a = BLOCK_ASSET(d, n);
                clip_zone_copy(a, APP_ASSET(i), 0, 0);
                clip_path(a + ASSET_NAME, fw_abs);
                n++;
            }
    c->zones = n;
    return SL_OK;
}

static __attribute__((noinline)) void write_name(void *prn, const uint8_t *str)    /* a live cell's: its whole path */
{
    char p[PATH_MAX];
    p[0] = 0;
    if (!fw_empty(str))
        fw_abs(p, DISK, fw_cstr(str));
    fx_str(prn, S_FILENAME, p);
}
void clip_write_pad(void *prn, uint8_t *cell, int row, int col, const int32_t send[2])
{
    fx_open(prn, S_CELL);
    fx_int(prn, S_ROW, row);
    fx_int(prn, S_COLUMN, col);
    fx_int(prn, S_LAYER, 0);
    write_name(prn, cell + CELL_NAME);
    for (unsigned k = 0; k < 2u; k++)
        fx_int(prn, clip_send_name[k], send[k]);
    fx_params(prn, cell);
    fx_mods(prn, cell);
    fx_open(prn, S_SLICES);
    uint32_t pos;
    for (uint32_t i = 0; fw_slice_get(cell + CELL_SLICES, i, &pos); i++) {
        fx_open(prn, S_SLICE);
        fx_int(prn, S_POS, (int32_t)pos);
        fx_close(prn);
    }
    fx_close(prn);
    fx_close(prn);
}
void clip_write_zone(void *prn, uint8_t *a, int row)
{
    fx_open(prn, S_CELL);
    fx_int(prn, S_ROW, row);
    write_name(prn, a + ASSET_NAME);
    fx_params(prn, a);
    fx_close(prn);
}
void cf_write(void *prn)
{
    struct cf *c = cf_of(0);
    uint8_t *d = LOAD_BLOCK;
    if (!c || !d || !c->full)
        return;
    clip_write_pad(prn, d, 0, 0, c->send);
    for (unsigned i = 0; i < c->zones; i++)
        clip_write_zone(prn, BLOCK_ASSET(d, i), (int)i);
    c->full = 0;
}

/* ---- LOAD, the disk task's part */
int clip_is(const char *s, const char *t)
{
    while (*s && *s == *t)
        s++, t++;
    return *s == *t;
}
/* is WAV n there? The first that is not: its name; all of them counted in r->more */
int clip_wav(const char *n, struct sl_res *r)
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
/* the last of a pad's <cell>, its settings read already */
void clip_read_rest(void *el, uint8_t *cell, int32_t send[2])
{
    int v = 0;
    for (unsigned k = 0; k < 2u; k++) {
        void *a = fw_attr(el, clip_send_name[k]);
        if (!a || fw_attr_int(a, &v) == 1 || v < 0)
            v = 0;
        send[k] = v > SEND_MAX ? SEND_MAX : v;
    }
    void *e = fw_child(el, S_SLICES);
    for (e = e ? fw_child(e, S_SLICE) : 0; e; e = fw_next(e, S_SLICE)) {
        void *a = fw_attr(e, S_POS);
        if (a && fw_attr_int(a, &v) != 1)
            fw_slice_add(cell + CELL_SLICES, (uint32_t)v);
    }
    eqx_cell_b2(el, cell);                      /* last: a LIVE REC take takes a lane here */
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
        if (!t || (e == pad ? !clip_is(t, "sample") && !clip_is(t, "samtempl") : !clip_is(t, "asset")))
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
    int zoned = clip_multi(d);
    if (clip_empty(d) || (d[8] == T_SAMPLE && fw_empty(d + CELL_NAME) && !(zoned && n)))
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
    c->lanes = 1;
    clip_read_rest(pad, d, c->send);
    return SL_OK;
}
/* pass 0: the file and its names; 1 .. n: a WAV each; then the whole file */
int cf_read(const char *path, struct sl_res *r, uint16_t *pass)
{
    struct cf *c = cf_of(0);
    uint8_t *d = LOAD_BLOCK;
    if (!c || !d || c->phase != P_IDLE || cg_in_block())
        return SL_E_BUSY;
    for (;;) {
        unsigned k = *pass, n = !k ? 0 : c->zones ? c->zones : !fw_empty(d + CELL_NAME);
        int st;
        if (k && k <= n)
            st = clip_wav(fw_cstr(c->zones ? BLOCK_ASSET(d, k - 1u) + ASSET_NAME : d + CELL_NAME), r);
        else if (r->more) {
            r->more--;                          /* how many others */
            st = SL_E_WAV;
        } else {
            uint32_t doc[0x16c / 4 + 1];
            c->full = 1;
            clip_reset(d);
            clip_zones_reset(d);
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
/* the pads a playing sequence plays (bit row * 4 + col): PADS notes on them, or KEYS notes with one as its Play Pad, in the
   pattern it plays or has queued. The clock slots as liverec_eng.c clk_seq reads them (backup SRAM: their pointer is followed only
   while what it points at says it is that cell's sequence) */
#define CLK_MAGIC (*(const volatile uint32_t *)0x38800700u)
#define CLK_SEQ(i) (*(uint8_t *const volatile *)(0x38800708u + (i) * 16u))
#define SEQ_PAD 0xcac       /* the pad KEYS notes play, 0..15 (stock's note sender FUN_0805cef4; + 0x1c is its own cell) */
unsigned clip_seq_pads(void)
{
    uint8_t *j = j3_block_b2();
    if (!(RCC_AHB4ENR & BKPRAMEN) || CLK_MAGIC != 0x53514332u || !j)
        return 0;
    uint32_t mods = ((const struct stepmod *)(j + J3_STEPMOD))->mask;
    unsigned pads = 0;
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
                if (mode == 1 && *(const uint32_t *)(q + SEQ_PAD) < 16u)
                    pads |= 1u << *(const uint32_t *)(q + SEQ_PAD);
                if (mode == 0 && (ev[0] >> 16 & 0x1f0u) == 0x100u)
                    pads |= 1u << (ev[0] >> 16 & 15u);
            }
        }
    }
    return pads;
}

void clip_wait_disk(uint32_t wait[2], uint8_t *passed)
{
    wait[0] = WORK_WR;
    *passed = 0;
}
int clip_disk_done(uint32_t wait[2], uint8_t *passed)
{
    if ((int32_t)(WORK_RD - wait[0]) < 0)
        return 0;
    uint32_t pass = *(const volatile uint32_t *)(sl_state(0) + SL_PASS);
    if (!*passed) {
        *passed = 1;
        wait[1] = pass;
        return 0;
    }
    return pass != wait[1];
}
void clip_mute(unsigned id, int on)                 /* the app's own: the engine's parameter and the pad's flag */
{
    struct { uint16_t kind, _a; uint32_t tag; uint16_t pad, _b; uint32_t v, w, x; } m = {0x44, 0, KEY_TAG, (uint16_t)id, 0, !on, 0, 0};
    fw_app_msg(APP, &m);
}
int clip_project_waits(void)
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
    clip_lanes();
    return how;
}
/* it sounds on behind its mute: what makes the longer fade */
int clip_rings(const uint8_t *cell)
{
    struct mod m;
    int ring = fw_get(cell, P_SATUR) || fw_get(cell, P_RES) > 500;
    for (uint32_t i = 0; fw_mod_get(cell, i, &m); i++)
        ring |= m.dest == P_SATUR || m.dest == P_RES;
    return ring;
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
    if ((id & ~0x33u) || clip_project_waits())
        return drop(c, (id & ~0x33u) ? SL_E_BAD : SL_E_BUSY);
    int row = (int)(id >> 4), col = (int)(id & 15u);
    if (c->zones) {
        unsigned n = 0;
        for (int i = 0; i < N_ASSETS && n < c->zones; i++)
            n += clip_slot_free(APP_ASSET(i)) || clip_slot_of(APP_ASSET(i), row, col);
        if (n < c->zones)
            return drop(c, SL_E_ZONES);
    }
    struct key key = {KEY_TAG, (uint16_t)id, 0};
    const uint8_t *cell = fw_pad_cell(APP, &key), *st = fw_pad_status(APP, &key);
    c->id = (uint8_t)id;
    c->play = st[8];
    c->muted = st[0xd];
    c->gate = fw_get(cell, P_LAUNCH) == GATE;
    c->armed = !clip_playing() && clip_launched(cell);
    if (clip_waits(c, 1u << bit_of(id)))
        c->play = 1;                            /* the clip loaded before this one has not started yet: this one takes over */
    c->t0 = AUDIO_BLOCKS;
    if (!clip_empty(cell)) {
        c->t0 += clip_rings(cell) ? CF_FADE_RING : CF_FADE;
        fw_param(ENG, eng_id(id), ENG_MUTE, 1, 0, 0);
    }
    c->phase = P_FADE;
    return SL_WAIT;
}

void clip_take_out(unsigned id)
{
    struct key key = {KEY_TAG, (uint16_t)id, 0};
    const uint8_t *cell = fw_pad_cell(APP, &key);
    fw_note_off(ENG, eng_id(id), 0, 0, 0);
    /* the voices stop in the block after this message and would sound in it: it lifts the mute. So the mute again, right
       behind it, and behind the pad reset's own (no voice is left then) */
    fw_pad_clear(ENG, eng_id(id), 0);
    fw_param(ENG, eng_id(id), ENG_MUTE, 1, 0, 0);
    struct mod m;
    for (uint32_t i = 0; fw_mod_get(cell, i, &m); i++)
        if ((LR_IS_SRC(m.src) || LR_IS_PEND(m.src)) && (unsigned)m.slot < 3u)
            lr_unsoft(LR_OWN_PAD(bit_of(id)), m.dest, (unsigned)m.slot);
    fw_pad_reset(APP, &key);
    fw_param(ENG, eng_id(id), ENG_MUTE, 1, 0, 0);
}
void clip_put_cell(unsigned id, const uint8_t *from, const int32_t send[2])
{
    struct key key = {KEY_TAG, (uint16_t)id, 0};
    uint8_t *cell = fw_pad_cell(APP, &key), *st = fw_pad_status(APP, &key);
    clip_cell_copy(cell, from);
    clip_path(cell + CELL_NAME, fw_rel);
    if (!clip_multi(cell) && !fw_empty(cell + CELL_NAME))
        fw_src_load(ENG, eng_id(id), fw_cstr(from + CELL_NAME), 1, 1, st);
    for (unsigned k = 0; k < 2u; k++)
        if (clip_send(id, k) != send[k])
            fx34_send_set(bit_of(id), k, send[k]);
}
void clip_put_zone(uint8_t *to, const uint8_t *from, int row, int col)
{
    clip_zone_copy(to, from, row, col);
    clip_path(to + ASSET_NAME, fw_rel);
    fw_asset_load(APP, to);
}
void clip_put_post(unsigned id)
{
    struct key key = {KEY_TAG, (uint16_t)id, 0};
    fw_pad_post(APP, (int)(id >> 4), (int)(id & 15u));
    fw_mods_post(APP, &key);
    APP[APP_CHANGED] = 1;
}
static void put_in(struct cf *c, uint8_t *d)
{
    unsigned k = 0;
    clip_put_cell(c->id, d, c->send);
    for (unsigned i = 0; i < c->zones; i++) {   /* (none for a pad out of Multisample mode: read_doc) */
        while (k < N_ASSETS && !clip_slot_free(APP_ASSET(k)))
            k++;
        if (k == N_ASSETS)
            break;                              /* (cf_begin counted them) */
        clip_put_zone(APP_ASSET(k), BLOCK_ASSET(d, i), c->id >> 4, c->id & 15);
    }
    clip_lanes();
    c->full = 0;                                /* out of the load block */
    clip_put_post(c->id);
}
int clip_goes_on(unsigned id, int play, int gate, int armed)
{
    struct key key = {KEY_TAG, (uint16_t)id, 0};
    const uint8_t *cell = fw_pad_cell(APP, &key), *st = fw_pad_status(APP, &key);
    if (!play || gate || st[8] || fw_get(cell, P_LAUNCH) == GATE)
        return 0;
    return !armed || clip_launched(cell);       /* the old one was waiting for PLAY: no sound before it either */
}
/* GUI, each frame while c->taps (saveload.c sl_frame): a Clip that sounds, or is another one, waits no more */
void clip_taps(void)
{
    struct cf *c = cf_of(0);
    int all = clip_project_waits() || !clip_playing() || AUDIO_BLOCKS - c->t_tap > TAP_WAIT;
    for (uint32_t m = c->taps; m; m &= m - 1u) {
        unsigned p = (unsigned)__builtin_ctz(m);
        struct key key = {KEY_TAG, (uint16_t)((p >> 2) << 4 | (p & 3u)), 0};
        const uint8_t *st = fw_pad_status(APP, &key);
        if (all || st[8] || *(const uint32_t *)st != c->src[p])
            c->taps &= ~(1u << p);
    }
}
unsigned clip_waits(struct cf *c, unsigned pads)
{
    if (c->taps)
        clip_taps();
    unsigned w = (__atomic_fetch_and(&c->bars, ~pads, __ATOMIC_SEQ_CST) | c->taps) & pads;
    c->taps &= ~pads;
    return w;
}
void clip_start(struct cf *c, unsigned id)
{
    struct key key = {KEY_TAG, (uint16_t)id, 0};
    if (fw_get(fw_pad_cell(APP, &key), P_CELLMODE) == 1 || !clip_playing()) {
        fw_note_on(ENG, eng_id(id), 0, 0, 0);   /* a pad tap */
        if (clip_playing()) {
            c->src[bit_of(id)] = *(const uint32_t *)fw_pad_status(APP, &key);
            c->taps |= 1u << bit_of(id);
            c->t_tap = AUDIO_BLOCKS;
        }
        return;
    }
    c->src[bit_of(id)] = *(const uint32_t *)fw_pad_status(APP, &key);
    DMB();
    __atomic_fetch_or(&c->bars, 1u << bit_of(id), __ATOMIC_SEQ_CST);
}

int cf_frame(void)
{
    struct cf *c = cf_of(0);
    if (!c || c->phase == P_IDLE)
        return SL_OK;
    struct key key = {KEY_TAG, c->id, 0};
    if (clip_project_waits()) {                      /* every pad goes (stock has emptied them already) */
        fw_param(ENG, eng_id(c->id), ENG_MUTE, 0, 0, 0);
        return drop(c, SL_E_BUSY);
    }
    if (c->phase == P_FADE) {
        if ((int32_t)(AUDIO_BLOCKS - c->t0) < 0)
            return SL_WAIT;
        clip_take_out(c->id);
        clip_wait_disk(c->wait, &c->passed);
        c->phase = P_CLOSE;
        return SL_WAIT;
    }
    if (!clip_disk_done(c->wait, &c->passed))
        return SL_WAIT;
    if (c->phase == P_CLOSE) {
        if (!clip_empty(fw_pad_cell(APP, &key))) {
            clip_mute(c->id, c->muted);
            return drop(c, SL_E_BUSY);          /* something else was put on it meanwhile */
        }
        put_in(c, LOAD_BLOCK);
        clip_wait_disk(c->wait, &c->passed);
        c->phase = P_READ;
        return SL_WAIT;
    }
    clip_mute(c->id, c->muted);                 /* only now: the old pad's voices are gone */
    if (clip_goes_on(c->id, c->play, c->gate, c->armed) && !(clip_seq_pads() >> bit_of(c->id) & 1u))
        clip_start(c, c->id);
    c->lanes = 0;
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
    if (clip_project_waits())
        __atomic_fetch_and(&c->bars, ~0xffffu, __ATOMIC_SEQ_CST);
    if (c->phase == P_IDLE) {
        unsigned was = c->full;
        c->full = 0;
        DMB();
        if (c->phase == P_IDLE) {
            if (c->lanes && CMD_RD != CMD_WR && CMD_KIND(CMD_RD) == CMD_LOAD)
                return (int)(c->lanes = (uint32_t)lr_unload());         /* the project's own takes come next */
            if (was)
                clip_lanes();
            return 0;
        }
        c->full = (uint8_t)was;                 /* it began in between */
    }
    return clip_project_waits() || c->full;
}

/* audio task, once a block while a bar is waited for (seqsrc.c seqsrc_tick, before the engine's control tick): the note
   goes onto this block's messages at the bar's own sample */
void cf_tick(const uint8_t *engine, uint8_t *sl)
{
    struct cf *c = (struct cf *)(sl + SL_CLIP);
    uint32_t due = c->bars & 0xffffu;           /* (its top bit is seqgrp.c's) */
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
