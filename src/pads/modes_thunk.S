/*
 * The Mode popups' fill (patches/slice.py: bl FUN_080bd398 @0x080b8a9a, the pad view, and @0x080a5a52, the Waveform
 * screen; r0 = the popup, r1 = the names, r2 = the count, r3 free at both). With Oscillator and Wavetable the list has 9
 * entries: at the views' 4 buttons a column that is three columns, and stock's layout puts the first one off the
 * screen's left edge (x -112..28: Sample, Clip, Slicer, ChopShop). 5 a column is two columns of 140 x 31 in the same
 * 320 x 182 as before (research 12-21, emulated on both views; test_chopmode.py). The popup's per-column count is
 * popup + 0x1308, which the layout reads in the fill; set every fill, then stock's fill as it was.
 */
    .syntax unified
    .thumb
    .text

    .global chop_modes_fill
    .thumb_func
    .type   chop_modes_fill, %function
chop_modes_fill:
    add.w   ip, r0, #0x1000
    movs    r3, #5
    str.w   r3, [ip, #0x308]
    b.w     fw_menu_fill

    .type   fw_menu_fill, %function
    .set    fw_menu_fill, 0x080bd399                @ FUN_080bd398, the menu's fill (Thumb)
