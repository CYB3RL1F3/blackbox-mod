/*
 * Replaces the app's `bl FUN_08098254` (back the cell up into the UNDO buffer) in the sequence-mode switch,
 * @0x0809fef6: r0 = app, r1 = the cell ref, and the caller holds the new mode in r11 (it stores it with
 * `mov r2, fp` two calls later). Pass it on as the third argument (src/seqs/seqmode.c).
 */
    .syntax unified
    .thumb
    .text

    .global seqmode_cross_thunk
    .thumb_func
    .type seqmode_cross_thunk, %function
seqmode_cross_thunk:
    mov     r2, r11
    b.w     seqmode_cross

/* stock (Thumb), for seqfix.c's plain bl: the event list's sorted insert / update FUN_08063b38 and delete
   FUN_08063c08, the player FUN_0805d1d8 */
    .global sf_list_set, sf_list_del, sf_player
    .type   sf_list_set, %function
    .set    sf_list_set, 0x08063b39
    .type   sf_list_del, %function
    .set    sf_list_del, 0x08063c09
    .type   sf_player, %function
    .set    sf_player, 0x0805d1d9
