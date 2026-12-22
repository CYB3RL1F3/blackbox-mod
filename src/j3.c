/*
 * CYBERBOX's SDRAM block. Original 1010music Blackbox, firmware 3.1.9.
 *
 * Taken once per boot from the firmware's permanent SDRAM allocator (FUN_0804436c, never freed), right after
 * stretch.c's own block, from master.c's boot hook. Its address is kept in master.c's block in the word after
 * stretch.c's (STR_PTR_OFFSET + 4: that 16-byte slot only ever held stretch's word), and checked on every read.
 */
#include <stdint.h>
#include "j3.h"

#define FN(addr) ((addr) | 1u)
typedef uint32_t (*perm_alloc_fn)(uint32_t bytes, int one);
#define fw_perm_alloc ((perm_alloc_fn)FN(0x0804436c))

uint8_t *master_block(void); /* master.c */

void j3_alloc(uint8_t *master)
{
    if (!master)
        return;
    uint32_t mem = fw_perm_alloc(J3_BYTES, 1);
    if (mem)
        for (uint32_t i = 0; i < J3_BYTES; i += 4)
            *(volatile uint32_t *)(mem + i) = 0; /* every state starts clean; the tables are drawn on demand */
    *(volatile uint32_t *)(master + J3_PTR_OFFSET) = mem;
}

uint8_t *j3_block(void)
{
    uint8_t *m = master_block();
    if (!m)
        return 0;
    uint32_t a = *(volatile uint32_t *)(m + J3_PTR_OFFSET);
    return a >= 0xc0000000u && a <= 0xc4000000u - J3_BYTES ? (uint8_t *)a : 0;
}
