/*
 * Names for pads and sequences. Original 1010music Blackbox, firmware 3.1.9.
 *
 * A name is up to 12 characters, kept as three settings of four ASCII characters each (little-endian, 0 = none) in the
 * cell's own settings store, so the project saves and loads them with everything else (savexml.c and stock's loader:
 * a registered id with an xml name, added by the cell's defaults). They are on no page, so nothing shows them as rows.
 * One set of ids for pads and sequences: the registry is keyed by id, and each cell type has its own store.
 * The registration and the defaults are here, in bank 1, whether bank 2 is there or not (the stores hold the words, so
 * a project keeps its names); reading and writing a name (name_get / name_set) is rename.c's, in bank 2.
 */
#include <stdint.h>
#include "name.h"

#define FN(addr) ((addr) | 1u)
typedef void (*register_num_fn)(void *table, int param, int type, const char *label, int min, int max, const char *xml);
typedef void (*store_add_fn)(void *store, int param, int value);
#define fw_register_num  ((register_num_fn)FN(0x0808c12c))
#define fw_store_add     ((store_add_fn)FN(0x08093ef6))

static const uint16_t name_id[NAME_WORDS + 1] = {0x185, 0x187, 0x18a, 0x195};   /* registered by no one else, in
                                                                        stock or in the mod (test_param_ids.py); rename.c
                                                                        has the same three. 0x185 / 0x187 are NOT free in
                                                                        the engine: padcolour.c P_COLOR says where they
                                                                        act. The 4th: a sequence's EUCLID setting (2.5,
                                                                        euclid.c: 0 / 1 / 2, added by padcolour.c
                                                                        seq_defaults), registered here, with the names'
                                                                        range (on no page: the loader does not clamp), so
                                                                        it saves and loads; never sent to the engine
                                                                        (euclid_thunk.S) */

void name_register(void *table)
{
    static const char *const xml[NAME_WORDS + 1] = {"name1", "name2", "name3", "euclid"};
    for (int k = 0; k < NAME_WORDS + 1; k++)
        fw_register_num(table, name_id[k], 1, "Name:", 0, 0x7fffffff, xml[k]);
}

void name_defaults(void *store)
{
    for (int k = 0; k < NAME_WORDS; k++)
        fw_store_add(store, name_id[k], 0);
}
