/*
 * stretch_read (filter.c read_any's first question, every clip read): with bank 2 live, bank 2's str_read_b2
 * (stretch_dsp.c: the pad's Stretch model, or a Slicer slice's Direction), else -1 (stock reads it). Through the
 * shared dispatcher rn_hook (rename_thunk.S): every argument register, the stack (frac, out, result) and lr reach
 * either half as the caller left them; b2_live and the dispatcher touch no VFP register, so the rate in s0 does too.
 * The stock half is a "return -1" in stock's own code (0x0808443a: mov.w r0, #-1; bx lr), as stretch.c's old C
 * stretch_read returned without bank 2. Bank 1: 16 bytes here instead of its 94.
 */
    .syntax unified
    .thumb
    .text

    .global stretch_read
    .thumb_func
    .type stretch_read, %function
stretch_read:
    adr.w   r12, .Lstretch_read
    b.w     rn_hook

    .balign 4
.Lstretch_read:
    .word   0x0808443b, str_read_b2
