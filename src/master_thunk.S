/*
 * INFO on the knob screen (FUN_080a2e60, case 0x23 @0x080a3064): stock loads the FX cell id from app+0x28 and only acts
 * on pad cells. The two instructions there (ldrh r3, [r0, #0x28]; ubfx r2, r3, #4, #4) are replaced by a bl here:
 * master_info_knob handles a master page and returns the id for the stock test (the global cell 0x40 = "do nothing").
 */
    .syntax unified
    .thumb
    .text

    .global master_info_thunk
    .thumb_func
    .type master_info_thunk, %function
master_info_thunk:
    push    {r0, lr}
    bl      master_info_knob
    mov     r3, r0
    pop     {r0, lr}
    ubfx    r2, r3, #4, #4
    bx      lr

/* master.c: master_block's answer in patch RAM (MB_CACHE), and the two stock allocators master_alloc calls with a direct
   BL (Thumb): the line allocator FUN_0806aa80 and the SDRAM pool's bump allocator FUN_0804436c */
    .global ma_cache, ma_line_alloc, ma_perm_alloc
    .set    ma_cache, 0x2405ff54
    .type   ma_line_alloc, %function
    .set    ma_line_alloc, 0x0806aa81
    .type   ma_perm_alloc, %function
    .set    ma_perm_alloc, 0x0804436d
