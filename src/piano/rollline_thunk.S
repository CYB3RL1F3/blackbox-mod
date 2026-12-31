/*
 * The piano roll's grid lines through rename_thunk.S's shared dispatcher (rn_hook): the roll draw FUN_080bc974 calls
 * roll_line where it called stock's line FUN_0808ea7e (bl @0x080bcb12, 0x080bcbb8, 0x080bcdf4: patches/master.py).
 * With bank 2 live it goes to stepmod.c roll_line_b2 (a straight line as a span, the same pixels), without it to
 * stock's line, with every argument register and lr as the draw left them. Its own file, so rename_thunk.S's numbered
 * rn_pairs (test_rename.py, test_imagesize.py) stay as they are.
 */
    .syntax unified
    .thumb
    .text

    .global roll_line
    .thumb_func
    .type roll_line, %function
roll_line:
    adr.w   r12, .Lroll_line
    b.w     rn_hook

    .balign 4
.Lroll_line:
    .word   0x0808ea7f, roll_line_b2  /* stock's line; bank 2 writes a straight one as a span (stepmod.c) */
