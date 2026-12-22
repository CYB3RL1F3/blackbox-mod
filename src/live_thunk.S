/*
 * Live Mode's hook on the MIDI parser's bus post (bl @0x0804cbf0, patches/live.py): what live.c says, in the fewest
 * bank-1 bytes. r0 = the engine, r1 = the parser's event (struct live_event, live.h: type +0, channel +8).
 *
 * The quick look, before any bank 2 check or backup SRAM switch-on (so the events Live Mode never takes cost about 20
 * instructions and stock's own read of the MIDI Seq setting over stock's direct call; poly pressure 4 instructions):
 *   - poly pressure (type 0xc): to the bus at once;
 *   - a note on / note off on the MIDI Seq channel (setting 0x79: 0 None, 1-16 Ch 1-16, so the channel + 1): to bank 2;
 *   - another note while a note Live Mode started is held (the table's channel byte is not 0, read only with the backup
 *     SRAM clock on): to bank 2, which releases it on its own channel whatever MIDI Seq and Live Mode are now;
 *   - any other note: to the bus at once.
 * "To bank 2" is live_post_b2 (live_b2.c; it switches backup SRAM on itself) with bank 2 live, the bus as stock had it
 * otherwise. The parser posts only these three types here. Stock's functions are absolute Thumb symbols (bottom), so a
 * call is one `bl` / `b.w` with no literal; live.c uses them too.
 */
    .syntax unified
    .thumb
    .text

    .equ    RCC_AHB4ENR, 0x580244e0
    .equ    LIVE_STATE, 0x38800aa0          @ live.h: the tag's low byte = the held notes' channel + 1, 0 = none
    .equ    SETTINGS, 0x24020088 + 0x8c90   @ the app's global settings store
    .equ    PARAM_MIDI_SEQ, 0x79

    .global live_post
    .thumb_func
    .type   live_post, %function
live_post:
    ldrb    r2, [r1]
    subs    r2, #5                          @ 5 note on, 6 note off
    cmp     r2, #1
    bhi.w   live_fw_post                    @ poly pressure: stock's
    push    {r0, r1, r4, lr}
    ldr     r4, [r1, #8]
    adds    r4, #1                          @ the channel + 1, as the MIDI Seq setting counts
    ldr     r0, =SETTINGS
    movs    r1, #PARAM_MIDI_SEQ
    bl      live_fw_setting
    cmp     r0, r4
    beq     2f                              @ the MIDI Seq channel
    ldr     r3, =RCC_AHB4ENR
    ldr     r3, [r3]
    lsls    r3, r3, #3                      @ BKPRAMEN (bit 28) into N
    bpl     3f                              @ backup SRAM clock off (never after boot): nothing can be held
    ldr     r3, =LIVE_STATE
    ldrb    r3, [r3]
    cbz     r3, 3f                          @ no Live Mode note held: another channel's note is stock's
2:  bl      b2_live
    cbz     r0, 3f
    pop     {r0, r1, r4, lr}
    b.w     live_post_b2
3:  pop     {r0, r1, r4, lr}
    b.w     live_fw_post
    .ltorg

/* stock (Thumb): the bus post FUN_080518dc, a store's setting FUN_08093e9c (store, id; 0 when absent), the list
   registration FUN_0808c0d8 and a store's add FUN_08093ef6 */
    .global live_fw_post, live_fw_setting, live_fw_register, live_fw_store_add
    .type   live_fw_post, %function
    .set    live_fw_post, 0x080518dd
    .type   live_fw_setting, %function
    .set    live_fw_setting, 0x08093e9d
    .type   live_fw_register, %function
    .set    live_fw_register, 0x0808c0d9
    .type   live_fw_store_add, %function
    .set    live_fw_store_add, 0x08093ef7
