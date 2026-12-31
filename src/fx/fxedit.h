/* 2.6: what the FX edit steps keep between audio blocks in bank 2 (no click, gap or jump when an FX setting changes
   while it sounds): j3.h J3_FXEDIT, in the J3 block (zeroed at boot). Audio task only, but for rvf_boot (2.7), which
   the boot writes before the scheduler starts. */
#ifndef FXEDIT_H
#define FXEDIT_H
#include <stdint.h>

#include "core/j3.h"

struct fxedit {
    uint8_t dly_type, dly_fade;      /* the delay's Type: the one played on (fx34.c dly_type_b2), its fade-out step */
    uint8_t comp_ran, comp_last;     /* the compressor model run this block / the block before (compm.c) */
    float room_len[8];               /* Room: where each line read at the end of the last block (fx2_room.c) */
    uint8_t rvf_boot, rvf_core;      /* 2.7, the reverb's lines in fast RAM (fx2_room.c): the boot's targets ready or
                                        not; the first core call of the boot seen, and whether it moved the lines */
};
_Static_assert(sizeof(struct fxedit) <= J3_FXEDIT_BYTES, "struct fxedit fits j3.h's J3_FXEDIT_BYTES");

/* the J3 block as padshape.c j3_block_b2 finds it (master.c's block, then its word for the J3 block), inline: this is
   asked once a block on the delay's, the reverb's and the compressor's paths. 0 without the block */
static inline struct fxedit *fxedit_b2(void)
{
    if (!(*(volatile uint32_t *)0x580244e0u & (1u << 28)))              /* RCC_AHB4ENR: backup SRAM's clock */
        return 0;
    uint32_t m = *(volatile uint32_t *)0x38800f70u;                     /* master.c PRISM_MEM, PRISM_CHECK */
    if (m < 0xc0000000u || m >= 0xc4000000u - (0x56800u + 0x3e110u) || (m ^ 0x5052534du) != *(volatile uint32_t *)0x38800f74u)
        return 0;
    uint32_t a = *(const volatile uint32_t *)(m + J3_PTR_OFFSET);
    return a >= 0xc0000000u && a <= 0xc4000000u - J3_BYTES ? (struct fxedit *)(a + J3_FXEDIT) : 0;
}

#endif
