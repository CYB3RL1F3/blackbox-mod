/*
 * Stock's rectangle outline, line and doubled-glyph draws through rename_thunk.S's shared dispatcher (rn_hook): every
 * call of FUN_0808e994 / FUN_0808ea7e / FUN_0808ed4c in the image comes here instead (patches/pixels.py). With bank 2
 * live it goes to pixels.c, which writes the same bytes without a set-pixel call per pixel; without it to stock's own
 * function, with every argument register, the stack (the glyph's colour and surface are on it) and lr as the caller
 * left them. Its own file, so rename_thunk.S's numbered rn_pairs stay as they are. 44 bytes of bank 1.
 */
    .syntax unified
    .thumb
    .text

    .global px_rect, px_line, px_text
    .thumb_func
    .type px_rect, %function
px_rect:
    adr.w   r12, .Lpx_rect
    b       1f
    .thumb_func
    .type px_line, %function
px_line:
    adr.w   r12, .Lpx_line
    b       1f
    .thumb_func
    .type px_text, %function
px_text:
    adr.w   r12, .Lpx_text
1:  b.w     rn_hook

    .balign 4
    .global px_pairs                /* (for test_pixels.py) */
px_pairs:
.Lpx_rect:  .word 0x0808e995, px_rect_b2    /* outline (rect, colour, surface) */
.Lpx_line:  .word 0x0808ea7f, px_line_b2    /* line (&p0, &p1, colour, surface) */
.Lpx_text:  .word 0x0808ed4d, px_text_b2    /* a glyph at twice its size (x, y, font, char, [sp] colour, [sp + 4] surface) */
