/*
 * Fast code (bank 2). The audio functions src/itcm.list names run from the core's ITCM (0x00000000, 64 KB): zero wait
 * states and no I-cache line to miss, so the flash code beside them keeps more of the I-cache. build.sh links them for
 * 0x00000400.. (the generated out/cave.ld's .itcm; the first KB is left alone: stock reads 0x00000008 at boot) and
 * stores them in bank 2 right after its header, inside the payload that b2_ok sums and b2_paired's ECC scan reads.
 *
 * b2_paired (cpu.c, bank 1) calls itcm_load once that scan has passed, inside its B2_MARK window, and says "paired"
 * only if it returns 1: so no ITCM function runs before its code is there (every one is reached only from bank 2
 * code, which runs only once b2_live() says paired), and a fault during the copy leaves the next boot unpaired, as a
 * fault in the scan does. b2_rescan (after the card loader's rewrite) goes through b2_paired too, so the new payload's
 * code is copied before it is called. Without bank 2 nothing is copied and nothing calls into ITCM.
 *
 * The image is a whole number of 16-byte pieces, both ends 16-aligned (build.sh). Each piece: one LDM of bank 2, then
 * two STRD - the ITCM is only ever written in whole 64-bit ECC words. Then DSB + ISB (TCM is not cached; the other
 * tasks enter the code after an exception return), then the whole copy is read back against bank 2 and any
 * difference refuses the pairing. No memcpy (test_bank2.py), no literal pool (MOVW / MOVT: b2_live's first call reads
 * nothing of bank 2 but the check's words and this image, test_b2scan.py), calls nothing and pushes 12 bytes, as
 * b2_step does, so b2_paired's deepest point is where it was (test_itcm.py). Once a boot: 11 instructions per 8 bytes.
 */
__attribute__((naked)) int itcm_load(void)
{
    __asm__ volatile("push   {r4, r5, r6}\n\t"
                     "movw   r0, #:lower16:__itcm_vma\n\t"
                     "movt   r0, #:upper16:__itcm_vma\n\t"
                     "movw   r1, #:lower16:__itcm_lma\n\t"
                     "movt   r1, #:upper16:__itcm_lma\n\t"
                     "movw   r12, #:lower16:__itcm_end\n\t"
                     "movt   r12, #:upper16:__itcm_end\n\t"
                     "movs   r6, #0\n\t"
                     "cmp    r0, r12\n\t"
                     "bcs    3f\n"                       /* an empty list: nothing to copy, 1 */
                     "1:\n\t"
                     "ldmia  r1!, {r2, r3, r4, r5}\n\t"
                     "strd   r2, r3, [r0]\n\t"
                     "strd   r4, r5, [r0, #8]\n\t"
                     "adds   r0, #16\n\t"
                     "cmp    r0, r12\n\t"
                     "bcc    1b\n\t"
                     "dsb\n\t"
                     "isb\n\t"
                     "movw   r0, #:lower16:__itcm_vma\n\t"
                     "movt   r0, #:upper16:__itcm_vma\n\t"
                     "movw   r1, #:lower16:__itcm_lma\n\t"
                     "movt   r1, #:upper16:__itcm_lma\n"
                     "2:\n\t"
                     "ldmia  r0!, {r2, r3}\n\t"          /* the ITCM ... */
                     "ldmia  r1!, {r4, r5}\n\t"          /* ... against bank 2 */
                     "eors   r2, r4\n\t"
                     "eors   r3, r5\n\t"
                     "orrs   r6, r2\n\t"
                     "orrs   r6, r3\n\t"
                     "cmp    r0, r12\n\t"
                     "bcc    2b\n"
                     "3:\n\t"
                     "clz    r0, r6\n\t"
                     "lsrs   r0, r0, #5\n\t"             /* 1 if every word matched, else 0 */
                     "pop    {r4, r5, r6}\n\t"
                     "bx     lr");
}
