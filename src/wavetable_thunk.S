/*
 * The permanent SDRAM allocator's crash branch (FUN_0804436c @0x08044390, patches/padcolour.py). It moves the bottom up
 * BEFORE testing it against the heap's lowest block, and crossing it was a hang (`b .` at 0x0808a37c, then the
 * watchdog). The Wavetable's tables are the only heap blocks outside a file command (wt_voice.c), so they go back first
 * (wavetable.c perm_rescue); if the allocation fits then, it returns as the function would have, else the hang, as before.
 * Here: r0 = the block (the old bottom), r3 = the new bottom (stored), the stack as the function's `push {r3, lr}` left it.
 */
    .syntax unified
    .thumb
    .text

    .global perm_rescue_thunk
    .thumb_func
    .type   perm_rescue_thunk, %function
perm_rescue_thunk:
    push    {r0, r1}
    bl      perm_rescue                     @ 1: it fits now
    mov     r2, r0
    pop     {r0, r1}
    cbz     r2, 1f
    pop     {r3, pc}                        @ FUN_0804436c's own return, with the block
1:  b.w     perm_fw_hang                    @ the crash branch's `bl 0x0808a37c` (its message print is an empty
                                            @ stub): the hang, as before
    .type   perm_fw_hang, %function
    .set    perm_fw_hang, 0x08044397        @ (Thumb)
