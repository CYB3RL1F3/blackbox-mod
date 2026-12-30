/*
 * EQ points 5-60 (eqx.c, bank 2): the bank 1 half of clearing them. Original 1010music Blackbox, firmware 3.1.9.
 *
 * The EQ record's defaults (FUN_08093f20, case 0x36; case 0x16 falls through into it) start with store_add(store, 0x12e,
 * 0) at 0x080946d8: New, every project load (FUN_08096ad8 resets the five FX records first), the record's creation at
 * boot. For the EQ record this clears the first word of eqx.h's DTCM block, so the next use starts it empty: the loaded
 * project's own points (eqx.c eqx_cell_b2) or none. The record's type is the byte r5 points at: FUN_08093f20 keeps
 * its second argument (the type's address) in r5 from 0x08093f24 to its end, and switches on it (0x08093f2c); the
 * store's own type field (+ 8) is still cleared at this point (FUN_08093e44), so it cannot tell 0x36 from 0x16. A plain store, with or without bank 2
 * (nothing reads the block without it), and before the scheduler too (boot). r2 is the 0 stock passes as the value.
 * Then stock's store_add, as the call was.
 */
    .syntax unified
    .thumb
    .text

    .global eqx_defaults
    .thumb_func
    .type eqx_defaults, %function
eqx_defaults:
    ldrb    r3, [r5]
    cmp     r3, #0x36
    itt     eq
    ldreq   r3, .Lblock
    streq   r2, [r3]
    b.w     eqx_fw_store_add
    .balign 4
.Lblock:     .word 0x2001D800          /* eqx.h EQX_BASE: struct eqx's magic */
    .type   eqx_fw_store_add, %function
    .set    eqx_fw_store_add, 0x08093ef7   /* FUN_08093ef6, store_add (Thumb) */
