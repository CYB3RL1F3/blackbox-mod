/*
 * Clip Speed and Texture's knobs on the screens (clipspd.h). Flash bank 2, GUI task.
 *
 * Three settings that are in a pad's list only while they are not at rest, as a Clip's Reverse (padfx.c `mine`): saved by name, copied
 * with the pad, in .clip and UNDO with no more ado. So their rows are added here, with the value at rest when the list has none.
 */
#include <stdint.h>
#include "padfx/padfx.h"
#include "stretch/stretch.h"
#include "clips/clipspd.h"

#pragma GCC optimize("Os", "no-tree-loop-distribute-patterns")
#define FN(a) ((a) | 1u)
#define fw_register_list ((void (*)(void *, int, const char *, const char *const *, int, const char *))FN(0x0808c0d8))
#define fw_register_num ((void (*)(void *, int, int, const char *, int, int, const char *))FN(0x0808c12c))
#define fw_row_add ((void (*)(void *, int, int))FN(0x080a5038))
#define fw_store_set ((void (*)(void *, int, int))FN(0x08093ecc))
#define fw_setting ((int (*)(const void *, int))FN(0x08093e9c))
#define APP_PADS (0x24020088u + 0x1840u)      /* the app's pad stores: + row * 0xf0 + col * 0x30 */
#define P_STRETCH 0x14c
#define TYPE_INT 1
#define TYPE_PCT 8

void row_up(uint32_t *l, uint32_t n, uint32_t at);          /* chopmode_b2.c */
void row_dots(void *list, const void *cell, int id, unsigned dest);

static const char *const speeds[SPD_STEPS] = {"x1/4", "x1/3", "x1/2", "x2/3", "x3/4", "x1", "x3/2", "x2", "x3", "x4"};
void spd_register(void *table)
{
    fw_register_list(table, P_CSPEED, "Speed:", speeds, SPD_STEPS, "clipspeed");
    fw_register_num(table, P_TXSIZE, TYPE_INT, "Grain Size:", TX_SIZE_MIN, TX_SIZE_MAX, "clipsize");
    fw_register_num(table, P_TXSCAT, TYPE_PCT, "Scatter:", 0, TX_SCAT_MAX, "clipscat");
}

int32_t spd_setting(const uint8_t *cell, unsigned id)
{
    const uint8_t *e = *(const uint8_t *const *)(cell + 4);
    for (unsigned n = *(const uint16_t *)(cell + 10); n; n--, e += 8)
        if (*(const uint16_t *)e == id)
            return *(const int32_t *)(e + 4);
    return spd_def(id);
}
/* chopmode_b2.c chop_rows_page, the POS page of a Clip (clip) or a Slicer: Speed right after Stretch, then Texture's two while Stretch
   says so. Stock's add puts a row last: from there it goes up */
void spd_rows(void *list, const void *cell, int clip)
{
    static const uint16_t row[3] = {P_CSPEED, P_TXSIZE, P_TXSCAT};
    uint32_t *l = (uint32_t *)list, at = 0;
    while (at < l[0] && *(const uint16_t *)(l + 1 + 3 * at) != P_STRETCH)
        at++;
    if (at++ >= l[0])
        return;
    const unsigned last = fw_setting(cell, P_STRETCH) == STR_TEXTURE ? 3u : 1u;
    for (unsigned k = clip ? 0u : 1u; k < last; k++) {
        const uint32_t n = l[0];
        fw_row_add(list, row[k], spd_setting((const uint8_t *)cell, row[k]));
        if (l[0] != n + 1)
            return;                                          /* the list was full */
        if (k)
            row_dots(list, cell, row[k], row[k]);
        row_up(l, n, at++);
    }
}

/* insedit.c, after stock's post of an edit, whose set has found no such setting: one of the three, or Stretch. Heard from the next
   audio block */
void spd_edit(uint32_t cell, unsigned id, int32_t value)
{
    if (cell & ~0x303u)
        return;
    uint8_t *st = (uint8_t *)APP_PADS + (cell >> 8) * 0xf0u + (cell & 3u) * 0x30u;
    if (id != P_STRETCH) {
        pf_ensure(st, id);
        fw_store_set(st, (int)id, value);
    } else if (value == STR_TEXTURE)
        pf_touch(st);
    pf_now((cell >> 8) * 4u + (cell & 3u));
}
