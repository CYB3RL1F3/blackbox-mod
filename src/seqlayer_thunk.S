/*
 * A sequence's Color belongs to the sequence, not to one of its four patterns. Original 1010music Blackbox, 3.1.9.
 *
 * Stock keeps a sequence's own settings (Quant Size, Duty Cycle, MIDI Out, Step Mode, DispMode, Play Pad, PlayMode, the
 * current pattern 0xc0) in layer 0, and picks layer 0 for them by a hard-coded list in both the get (FUN_08099504) and
 * the set (FUN_0809fa50); every other id goes to the CURRENT pattern (layer = setting 0xc0 of layer 0). Color is not on
 * that list, so a colour chosen with pattern B current went to layer B, where nothing that draws looks. These replace
 * the `bl FUN_08093e9c` that reads 0xc0 in each (patches/padcolour.py):
 *   @0x08099654 (get): r0 = layer 0's store, r1 = 0xc0, the id asked for in r8
 *   @0x0809fe48 (set): r0 = layer 0's store, r1 = 0xc0, the id being set in r5
 * For Color (0x181) the "current pattern" is 0, i.e. layer 0, where the grid, the step dots, the name strip and the Seq
 * tab's page builder read it. Every other id: stock's read, unchanged. (Names are never on a page: rename.c reads and
 * writes layer 0 itself.) Linked into DEAD2 (build.sh), 20 bytes.
 */
    .syntax unified
    .thumb
    .text
    .equ    fw_setting, 0x08093e9c          @ FUN_08093e9c: a store's setting (store, id)

    .global seq_layer_get, seq_layer_set
    .thumb_func
    .type   seq_layer_get, %function
seq_layer_get:
    mov     r2, r8
    b       1f
    .thumb_func
    .type   seq_layer_set, %function
seq_layer_set:
    mov     r2, r5
1:  movw    r3, #0x181                      @ P_COLOR: a per-sequence setting, like 0x46 / 0x49 / 0x6b / ... / 0xc0
    cmp     r2, r3
    bne.w   fw_setting                      @ anything else: stock's read of the current pattern, as it was
    movs    r0, #0                          @ Color: layer 0
    bx      lr
