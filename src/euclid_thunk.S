/*
 * EUCLID (2.5): setting 0x195 is never sent to the engine. Original 1010music Blackbox, firmware 3.1.9.
 *
 * Stock's send of a sequence's layer-0 settings (FUN_080985a0) posts every entry of the store to the engine
 * (bl FUN_0804c59c @0x080985f8, r2 = the id, r3 = the value). 0x195 is the mod's own (euclid.c), and the engine has
 * nothing to do with it: one more post per send would put one more message in the bus queue (FUN_08051738 waits while
 * 32 are pending), and a project load would end later than 2.5's. Here it is left out, so the engine gets exactly the
 * messages 2.5 sends; every other entry goes to stock's post with its registers and stack untouched (ip and the flags
 * are scratch there: the caller reads neither after the bl). Bank 1, bank 2 or not (patches/seqfix.py).
 */
    .syntax unified
    .thumb
    .text
    .equ    fw_post, 0x0804c59c             @ FUN_0804c59c: (bus, cell, id, value, [sp] a, [sp + 4] b)

    .global eu_post
    .thumb_func
    .type   eu_post, %function
eu_post:
    movw    ip, #0x195
    cmp     r2, ip
    bne.w   fw_post                         @ any other setting: stock's post, as it was
    bx      lr                              @ 0x195: nothing
