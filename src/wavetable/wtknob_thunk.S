/*
 * The Waveform view's message handler (its vtable + 0x34, word 0x080f0038, patches/slice.py): wtknob.c wtk_msg with
 * bank 2 live, stock's FUN_080a6d28 otherwise (BBEXTRA.BIN missing, old or damaged: the screen exactly as stock's).
 * r0 = the view, r1 = the message; the answer in r0 either way. 22 bytes of bank 1.
 */
    .syntax unified
    .thumb
    .text

    .global wtk_view_msg
    .thumb_func
    .type   wtk_view_msg, %function
wtk_view_msg:
    push    {r0, r1, r2, lr}
    bl      b2_live
    mov     r3, r0
    pop     {r0, r1, r2, lr}
    cbz     r3, 1f
    b.w     wtk_msg                         @ bank 2
1:  b.w     wtk_fw_msg
    .size   wtk_view_msg, . - wtk_view_msg

    .global wtk_fw_msg
    .type   wtk_fw_msg, %function
    .set    wtk_fw_msg, 0x080a6d29          @ stock: the view's message handler (Thumb)
