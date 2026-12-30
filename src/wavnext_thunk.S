/*
 * The WAV reader's step to the next chunk ends on every file. Original 1010music Blackbox, firmware 3.1.9.
 *
 * Stock's walk (FUN_08076af4, two loops: 0x08076ba6 and 0x08076eae) seeks to r5 + the chunk's length r7, padded to even,
 * in 32 bits. A damaged length near 4 GB wraps round and lands on a header it has already read: 0xfffffff7 / 8 reads
 * the same one again for ever, and the disk task never comes back (stock's supervisor resets the unit after 10 s). The
 * length 0xffffffff (a recorder that never knew it) counts as 0, and the walk reads the whole sound as headers, 8
 * bytes at a time. Here both set the carry, and the caller (patches/fault.py) leaves the walk as it does at the end of
 * the file, with the chunks found so far. Every other length: stock's r5 and r7, carry clear.
 * It fills DEAD1's last 12 bytes (build.sh), so the image does not grow.
 */
    .syntax unified
    .thumb
    .text

    .global wav_next
    .thumb_func
    .type wav_next, %function
wav_next:
    adds    r7, #1
    bcs     1f
    bic     r7, r7, #1
    adds    r5, r5, r7
1:  bx      lr
