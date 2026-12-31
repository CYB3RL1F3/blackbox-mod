/*
 * CYBER2.11: an FX's settings as a file, .fx1 .. .fx4 by the FX (saveload.h). Flash bank 2: stock at fixed addresses, no memset /
 * memcpy.
 *
 * What is in a file: the FX cell's <params> (all of them, but the sixteen pads' sends that FX 3 / FX 4's cells hold) and its
 * MOD slots. It waits in the load block's own FX rows (clipfile.h), which no .clip / .clipgrp touches.
 */
#include "clips/clipfile.h"
#include "scripts/scr.h"
#include "fx/fxfile.h"

#define ROWS(b) ((b) + 0x1780u)                      /* the load block's FX cells */
#define APP_ROW(r) (APP + 0x2fc0u + (r) * 0x18u)
#define DISK_ROW(r) (ROWS(LOAD_BLOCK) + (r) * 0x18u)
#define FX_REF(r) (0x300u | (r) << 4)
#define ENG_REF(r) (0x30000u | (r) << 8)
#define fw_mod_post ((void (*)(void *, uint32_t, int, int, int, int, int))FN(0x0804c6d4))
#define fw_gui_msg ((void (*)(uint8_t *, const void *))FN(0x080b5758))
#define REG (**(const uint8_t *const *const *)0x0808e364u)  /* the parameter table: 0x1c bytes each */
static const uint8_t row_of[4] = {0, 1, 3, 4};
static const char *const type_xml[4] = {"delay", "reverb", "null", "null"};

struct fxf *fxf_of(int take)
{
    uint8_t *s = sl_state(take);
    return s ? (struct fxf *)(s + SL_FX) : 0;
}
static int is_send(unsigned id) { return id - 0x150u < 12u || id - 0x177u < 4u; }

static unsigned entry(const uint8_t *st, unsigned i, int32_t *v)
{
    const uint8_t *e = *(const uint8_t *const *)(st + 4) + 8u * i;
    *v = *(const int32_t *)(e + 4);
    return i < *(const uint16_t *)(st + 0xa) ? *(const uint16_t *)e : 0xffffu;
}

/* ---- SAVE: the cell's copy waits in the load block, for the disk task */
int fx_snap(unsigned id)
{
    struct fxf *f = fxf_of(1);
    if (!f || !LOAD_BLOCK)
        return SL_E_ROOM;
    const unsigned r = row_of[f->slot = id & 3u];
    const uint8_t *from = APP_ROW(r);
    uint8_t *to = DISK_ROW(r);
    uint32_t *e = *(uint32_t **)(to + 4);
    unsigned n = 0, cap = *(const uint16_t *)(to + 0xc), k;
    int32_t v;
    for (unsigned i = 0; (k = entry(from, i, &v)) != 0xffffu && n < cap; i++)
        if (!is_send(k)) {
            e[2 * n] = k;
            e[2 * n + 1] = (uint32_t)v;
            n++;
        }
    to[8] = from[8];
    *(uint16_t *)(to + 0xa) = (uint16_t)n;
    n = *(const uint16_t *)(from + 0x14);
    *(uint16_t *)(to + 0x14) = 0;
    if (*(void **)(to + 0x10) && *(void *const *)(from + 0x10)) {
        fw_memcpy(*(void **)(to + 0x10), *(void *const *)(from + 0x10), n * 12u);
        *(uint16_t *)(to + 0x14) = (uint16_t)n;
    }
    return SL_OK;
}

void fx_write(void *prn)
{
    const unsigned r = row_of[fxf_of(0)->slot];
    fx_open(prn, S_CELL);
    fx_int(prn, S_ROW, (int)r);
    fx_int(prn, S_LAYER, 3);
    fx_params(prn, DISK_ROW(r));
    fx_mods(prn, DISK_ROW(r));
    fx_close(prn);
}

/* ---- LOAD, disk task */
static int fits(const uint8_t *st)                   /* every value inside its knob's range */
{
    int32_t v;
    unsigned k;
    for (unsigned i = 0; (k = entry(st, i, &v)) != 0xffffu; i++) {
        const uint8_t *p = REG + k * 0x1cu;
        if (k >= 500u || !*(const uint16_t *)p)
            continue;
        int32_t n = *(const int32_t *)(p + 0xc);
        if (*(const uint32_t *)(p + 8) ? v < 0 || v >= n : v < *(const int32_t *)(p + 0x10) || v > *(const int32_t *)(p + 0x14))
            return 0;
    }
    return 1;
}

static int read_doc(void *doc, unsigned slot)
{
    void *s = fw_child(doc, S_DOCUMENT), *e;
    s = s ? fw_child(s, S_SESSION) : 0;
    e = s ? fw_child(s, 0) : 0;
    void *row = e ? fw_attr(e, S_ROW) : 0, *layer = e ? fw_attr(e, S_LAYER) : 0;
    const char *t = e ? fw_attr_str(e, S_TYPE, 0) : 0;
    int r = -1, l = -1;
    if (!row || !layer || !t || fw_attr_int(row, &r) == 1 || fw_attr_int(layer, &l) == 1 || l != 3 || r != row_of[slot] ||
        !clip_is(t, type_xml[slot]))
        return SL_E_BAD;
    uint8_t *cell = DISK_ROW(r);
    const uint8_t type = cell[8];
    fw_cell_reset(cell, &type);
    fw_cell_params(e, cell);
    eqx_cell_b2(e, cell);
    return fits(cell) ? SL_OK : SL_E_BAD;
}

int fx_read(const char *path, struct sl_res *r)
{
    uint32_t need, doc[0x16c / 4 + 1];
    int st = sl_look(path, &need);
    if (st != SL_OK)
        return st;
    fw_doc(doc, 1, 0);
    st = fw_doc_read(path, READ_BUF, READ_SIZE, doc) ? read_doc(doc, r->id & 3u) : SL_E_BAD;
    fw_doc_end(doc);
    return st;
}

/* ---- the settings in, GUI task: as a hand turning every knob that differs, the Type last (its new values are there when it
   starts) */
static int late(unsigned id) { return id == 0x197u || id == 0x198u; }
static void put(unsigned row, unsigned id, int32_t v)
{
    uint8_t *st = APP_ROW(row);
    if (is_send(id) || fw_get(st, (int)id) == v)
        return;
    fw_set(st, (int)id, v);
    fw_param(ENG, ENG_REF(row), (int)id, v, 0, 0);
}
static void mods_in(unsigned row, const struct mod *m, unsigned n)
{
    uint8_t *st = APP_ROW(row);
    struct mod *now = *(struct mod **)(st + 0x10);
    if (!now)
        return;
    for (unsigned i = 0; i < *(const uint16_t *)(st + 0x14); i++) {
        unsigned k = 0;
        while (k < n && !(m[k].dest == now[i].dest && m[k].slot == now[i].slot))
            k++;
        if (k == n) {                /* gone; then its knob's setting once more: stock's delay leaves Cutoff where the slot had it */
            fw_mod_post(ENG, ENG_REF(row), now[i].dest, now[i].slot, 0, 0, 0);
            fw_param(ENG, ENG_REF(row), now[i].dest, fw_get(st, now[i].dest), 0, 0);
        }
    }
    fw_memcpy(now, m, n * 12u);
    *(uint16_t *)(st + 0x14) = (uint16_t)n;
    struct key key = {KEY_TAG, (uint16_t)FX_REF(row), 0};
    fw_mods_post(APP, &key);
}
static void keep(struct fxkept *u, unsigned row)
{
    const uint8_t *st = APP_ROW(row);
    unsigned n = *(const uint16_t *)(st + 0xa), m = *(void *const *)(st + 0x10) ? *(const uint16_t *)(st + 0x14) : 0;
    u->n = (uint16_t)(n < FX_KNOBS ? n : FX_KNOBS);
    u->mods = (uint16_t)(m < FX_SLOTS ? m : FX_SLOTS);
    fw_memcpy(u->e, *(void *const *)(st + 4), u->n * 8u);
    fw_memcpy(u->m, *(void *const *)(st + 0x10), u->mods * 12u);
}
static void changed(unsigned row)
{
    /* (its last word: munchi.cpp's page clears itself as well when it is built, in the same frame: a widget the new Type hides is
       skipped, not erased) */
    struct { uint16_t type, _a; uint32_t tag; uint16_t cell, _b; uint32_t v, w, x; } m = {0x66, 0, KEY_TAG, (uint16_t)FX_REF(row), 0, 0, 0,
                                                                                          FXF_CLEAR};
    fw_gui_msg(APP + 0x30, &m);
    APP[APP_CHANGED] = 1;
}

/* e[2 i], e[2 i + 1]: n settings (what is beside an id is noise), the Type last */
static void all_in(unsigned row, const uint32_t *e, unsigned n, const void *m, unsigned mods)
{
    for (int pass = 0; pass < 2; pass++)
        for (unsigned i = 0; i < n; i++)
            if (late((uint16_t)e[2 * i]) == pass)
                put(row, (uint16_t)e[2 * i], (int32_t)e[2 * i + 1]);
    mods_in(row, m, mods);
    changed(row);
}

int fx_begin(unsigned id)
{
    struct fxf *f = fxf_of(0);
    const unsigned s = id & 3u, r = row_of[s];
    if (!f)
        return SL_E_BUSY;
    const uint8_t *from = DISK_ROW(r);
    keep(&f->kept[s], r);
    f->undo |= (uint8_t)(1u << s);
    all_in(r, *(const uint32_t *const *)(from + 4), *(const uint16_t *)(from + 0xa), *(void *const *)(from + 0x10),
           *(const uint16_t *)(from + 0x14));
    return SL_OK;
}

/* once, no redo: as the pads' and the grid's */
int fx_undo(unsigned slot)
{
    struct fxf *f = fxf_of(0);
    slot &= 3u;
    if (!f || !(f->undo >> slot & 1u))
        return 0;
    f->undo &= (uint8_t)~(1u << slot);
    const struct fxkept *u = &f->kept[slot];
    all_in(row_of[slot], u->e, u->n, u->m, u->mods);
    return 1;
}
/* 2.13, GUI or disk task: this script's number goes to another file (scr_load.c) */
void fx_drop_source(unsigned code)
{
    struct fxf *f = fxf_of(0);
    for (unsigned slot = 0; f && slot < 4u; slot++)
        f->kept[slot].mods = (uint16_t)scr_drop_slots(f->kept[slot].m, f->kept[slot].mods, code);
}

int fx_can_undo(unsigned slot)
{
    const struct fxf *f = fxf_of(0);
    return f && (f->undo >> (slot & 3u) & 1u);
}
void fx_forget(void)
{
    struct fxf *f = fxf_of(0);
    if (f)
        f->undo = 0;
}

const char *fx_kind(unsigned slot)
{
    slot &= 3u;
    if (slot > 1u)
        return slot == 2u ? "Crusher" : "Flanger";
    const unsigned id = slot ? 0x198u : 0x197u;
    const uint8_t *p = REG + id * 0x1cu;
    int v = fw_get(APP_ROW(slot), (int)id);
    return v >= 0 && v < *(const int32_t *)(p + 0xc) ? (*(const char *const *const *)(p + 8))[v] : "FX";
}
