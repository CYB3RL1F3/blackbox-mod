/*
 * The Sequence Grid's empty-step dots (bl FUN_0808ea22 @0x080c196e, patches/padcolour.py). The overlay draw FUN_080c18f2
 * keeps the overlay in r4 for its whole run (mov r4, r0 at entry, never written again); its dot fill there is
 * fill(rect r0, colour r1, canvas r2) and leaves r3 free. A tail call: lr still returns to the overlay draw.
 * ONE LOOK-UP PER OVERLAY DRAW, NOT ONE PER DOT. A full Sequence Grid redraw fills some 2,300 empty-step dots; a colour
 * look-up for each (b2_live, the sequence's store, its Color) made the whole redraw 2.1x JOEBOX 2's. FUN_080c18f2's full
 * pass visits the 16 x 9 steps in order, p = col * 9 + row, with r6 = ov + 2p (the note bytes are at ov + 0x38 + 2p,
 * 0x12 a column) and r0 = sb = its sp + 8 (the rect), and calls this fill only for an EMPTY step (note byte 0). Its
 * frame (push {r4-fp, lr}; sub sp, #0x1c) has a word it never touches, [sp, #0x18] (it uses #4 .. #0x14), and at this
 * call sp is that frame's. So:
 *  - the call's first empty step (step 0, or one whose steps before it are all set) works the colour out - b2_live, then
 *    padcol_dot_b2 - and keeps it in that word: written before anything of the call reads it, so nothing carries over
 *    from one call to the next;
 *  - any other empty step whose step before it is empty (the usual case) reads it there: 10 instructions a dot, 13
 *    with a colour (test_padcost.py: a whole Auto overlay of 144 empty steps, 11.4 a dot over stock's with its look-up);
 *  - one whose step before it is set goes the slow way, and padcol_dot_b2 looks further back for an empty one;
 *  - a call that is not the overlay draw's (r0 not its sp + 8: a test calling this directly) gets the whole look-up and
 *    keeps nothing.
 * 0 = stock's colour (Auto, no bank 2, not a grid overlay); otherwise the shade, for every dot but those past Step Count
 * (stock's colour 1, which stays).
 */
    .syntax unified
    .thumb
    .text

    .global padcol_dot_thunk
    .thumb_func
    .type padcol_dot_thunk, %function
padcol_dot_thunk:
    add     r3, sp, #8
    cmp     r3, r0
    bne     3f                              @ not the overlay draw's own frame
    cmp     r6, r4
    beq     2f                              @ step 0: the call's first empty step
    ldrb    r3, [r6, #0x36]                 @ the step before this one
    cbnz    r3, 2f                          @ set: padcol_dot_b2 looks further back
    ldr     r3, [sp, #0x18]                 @ this call's dot colour, from its first empty step
1:  cbz     r3, 4f
    cmp     r1, #1                          @ past Step Count: stock's colour 1 stays
    it      ne
    movne   r1, r3
4:  b.w     fw_fill
3:  movs    r3, #0                          @ no slot
    b       5f
2:  add     r3, sp, #0x18                   @ the slot
5:  push    {r0, r1, r2, r3, r4, lr}        @ (r4 for 8-byte alignment)
    bl      b2_live                         @ cpu.c
    cbz     r0, 6f                          @ no bank 2: stock's colour
    mov     r0, r4
    mov     r1, r6
    ldr     r2, [sp, #12]
    bl      padcol_dot_b2                   @ padcol_draw.c: (ov, this step's note bytes, the slot)
6:  ldr     r3, [sp, #12]
    cbz     r3, 7f
    str     r0, [r3]                        @ into the slot (the same value when it was there already)
7:  str     r0, [sp, #12]                   @ and back in r3 as the arguments come back
    pop     {r0, r1, r2, r3, r4, lr}
    b       1b
    .size padcol_dot_thunk, . - padcol_dot_thunk

    .type   fw_fill, %function
    .set    fw_fill, 0x0808ea23             @ FUN_0808ea22: fill(rect, colour, canvas) (Thumb)
